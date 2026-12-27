"""Async Modbus TCP client for IDM Navigator heat pumps."""

from __future__ import annotations

import asyncio
import logging
import math
import re
import struct
import time
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, ClassVar, TypeVar

from .const import (
    DEFAULT_TIMEOUT,
    FEATURE_CASCADE,
    FEATURE_HEATING_CIRCUITS,
    FEATURE_ISC,
    FEATURE_PV,
    FEATURE_SOLAR,
    FEATURE_ZONE_MODULES,
    HEATING_CIRCUIT_LETTERS,
    MAX_HEATING_CIRCUITS,
    MAX_RETRIES,
    MAX_ZONE_MODULES,
    MODEL_DETECTION_MAX_RETRIES,
    MODEL_DETECTION_TIMEOUT,
    MODEL_NAVIGATOR_10,
    MODEL_NAVIGATOR_17,
    MODEL_NAVIGATOR_20,
    MODEL_NAVIGATOR_PRO,
    MODEL_UNKNOWN,
    RETRY_BACKOFF_BASE,
)
from .exceptions import (
    IdmConnectionError,
    IdmDeviceError,
    IdmModbusError,
    IdmTransportError,
    IllegalAddressError,
)
from .transport import (
    IdmCoilTransportExtension,
    IdmModbusTransport,
    create_pymodbus_transport,
)

_LOGGER = logging.getLogger(__name__)

_T = TypeVar("_T")


async def _await_with_optional_timeout(awaitable: Awaitable[_T], timeout: float | None) -> _T:
    """Await ``awaitable`` directly, or bound it with ``asyncio.timeout``.

    Model detection uses short per-request timeouts while normal polling
    relies on the transport's own socket timeout; this helper keeps the two
    paths identical except for the optional wrapper.
    """
    if timeout is not None:
        async with asyncio.timeout(timeout):
            return await awaitable
    return await awaitable


# IDM firmware variants have returned shifted or otherwise inconsistent values
# when a single Modbus request spans addresses that are not part of the
# requested register map. Some officially documented data points also overlap
# at range boundaries, so batches must be contiguous *and* non-overlapping.
_MAX_GROUP_SIZE = 40
_PERMANENT_FAILURE_THRESHOLD = 3
# Modbus exception codes that answer for the whole endpoint, never for the
# register that was asked for: Acknowledge (5) and Server Device Busy (6) say
# "ask again later", and the gateway codes 10 and 11 say no device answered.
_TRANSIENT_EXCEPTION_CODES = frozenset({5, 6, 10, 11})
_EXCEPTION_CODE_MARKER = re.compile(r"exception_code=(\d+)")
DEFAULT_EEPROM_WRITE_INTERVAL = 60.0
DEFAULT_CYCLIC_WRITE_TTL = 300.0

# Pymodbus internal retries are disabled by default. The library already
# implements its own retry loop with exponential backoff in
# ``_read_registers`` / ``_write_registers``. Stacking pymodbus's internal
# retries on top multiplies the effective attempt count (e.g. 3 library
# retries x 3 pymodbus retries = up to 9 attempts per register) which makes
# recovery from connection drops slow and produces noisy
# "No response received after N retries" log lines on every failure.
_PMODBUS_RETRIES_DEFAULT = 0
_TRANSPORT_ERRORS = (IdmConnectionError, IdmTransportError, OSError, TimeoutError)

_DETECT_HC_FLOW_BASE = 1350
_DETECT_HC_STEP = 2
_DETECT_HC_FLOW_UNAVAILABLE = -1.0
# Active operating-mode register per heating circuit (UCHAR, step 1).
# A configured/installed circuit answers with a value whose low byte is not
# the UCHAR "not configured" sentinel 255 (raw word 0xFFFF), per const.py
# ACTIVE_HC_MODE_OPTIONS. Used as a second presence signal alongside the
# flow-temperature probe, because an installed circuit can report -1.0 on
# its flow-temperature register (e.g. pump off, no flow sensor) while still
# being configured. See docs/Register-Map-Invariants.md (active mode A=1498).
_DETECT_HC_ACTIVE_MODE_BASE = 1498
_DETECT_HC_ACTIVE_MODE_UNAVAILABLE = 255  # UCHAR sentinel, raw word 0xFFFF
# booster_fault (4001, UCHAR): "not configured" sentinel 255 (raw word 0xFFFF).
# A non-sentinel answer proves the booster block exists (Navigator 10); a
# sentinel answer is family-neutral because some Navigator 2.0 firmwares answer
# Navigator-10-only registers with a sentinel instead of rejecting them.
_DETECT_BOOSTER_FAULT_UNAVAILABLE = 255  # UCHAR sentinel, raw word 0xFFFF
_DETECT_ZONE_MODULE_BASE = 2000
_DETECT_ZONE_MODULE_STEP = 65
_DETECT_EMPTY_SLOT_STOP_THRESHOLD = 2
# Navigator 1.0/1.7 (separate protocol family) detection. The 1.x firmware
# answers the low FC04 input block from address 1000 while rejecting the
# shared 2.0/10/Pro family addresses with Modbus Illegal Data Address.
_DETECT_NAV17_CORE = 1000
_DETECT_NAV17_POWER_METER = 4122
# Addresses whose Illegal-Data-Address rejection, together with a responding
# core block, confirms the 1.x family after the 1350 gate fired. Updated 1.x
# firmware can answer the post-2016 PV supplement (74/76/78/82) and even the
# Navigator-10-only power registers, so those must not be in this set.
_DETECT_NAV17_REJECTED: tuple[int, ...] = (
    1350,  # heating-circuit A flow temperature (gate)
    1498,  # active heating-circuit mode A
    2000,  # zone-module block base
)
DEFAULT_REGISTER_SOURCE = "official_idm_modbus"
DEFAULT_REGISTER_SOURCE_VERSION = (
    "MODBUS TCP NAVIGATOR 10 2025-06-18 plus Navigator 2.0/Pro legacy docs"
)


def _is_illegal_address_exception(err: BaseException) -> bool:
    """Return whether ``err`` represents a Modbus ``Illegal Data Address``.

    Detects both our own :class:`IllegalAddressError` marker and raw pymodbus
    exception-code-2 responses (``ExceptionResponse(exception_code=2)``),
    which is how the device signals an unsupported address before we wrap it.
    """
    if isinstance(err, IllegalAddressError):
        return True
    message = str(err).casefold()
    return "exception_code=2" in message or "illegal data address" in message


def _is_transient_device_error(err: BaseException) -> bool:
    """Return whether ``err`` is a Modbus answer that is not about one register.

    Acknowledge, Server Device Busy and the two gateway exceptions concern the
    endpoint as a whole. The code is read from ``IdmDeviceError.exception_code``
    along the error chain, or from the rendered ``exception_code=<N>`` marker
    that transports without the attribute leave in the message.
    """
    current: BaseException | None = err
    seen: set[int] = set()
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        code = getattr(current, "exception_code", None)
        if isinstance(code, int):
            return code in _TRANSIENT_EXCEPTION_CODES
        current = current.__cause__ or current.__context__
    match = _EXCEPTION_CODE_MARKER.search(str(err))
    return match is not None and int(match.group(1)) in _TRANSIENT_EXCEPTION_CODES


class DataType(Enum):
    FLOAT = "FLOAT"
    UCHAR = "UCHAR"
    INT8 = "INT8"
    INT16 = "INT16"
    UINT16 = "UINT16"
    BOOL = "BOOL"
    BITFLAG = "BITFLAG"


# Declared "unused / not configured" sentinels per datatype. These are the
# device-documented marker values a register returns when the corresponding
# hardware/function is absent, grouped by the register's decoded datatype.
# A register can override ``sentinel_values`` explicitly (including a different
# set); ``RegisterDef.effective_sentinel_values`` falls back to this mapping when
# the register does not declare its own. BOOL/BITFLAG/INT8 have no numeric
# sentinel. (Phase 6 / SENT-01: makes the integration's former -1/255/65535
# heuristic data-driven and device-specific.)
DATATYPE_SENTINEL_DEFAULTS: dict[DataType, tuple[int | float, ...]] = {
    DataType.FLOAT: (-1.0,),
    DataType.UCHAR: (255,),
    DataType.UINT16: (65535,),
    DataType.INT16: (-1, -32768),
}


class RegisterType(Enum):
    INPUT = "input"
    HOLDING = "holding"
    COIL = "coil"


class WriteClass(Enum):
    FORBIDDEN = "forbidden"
    VOLATILE = "volatile"
    CYCLIC = "cyclic"
    EEPROM = "eeprom"
    WRITE_ONLY = "write_only"


@dataclass(frozen=True)
class WriteSafetyResult:
    """Validated write plan before any Modbus packet is sent."""

    register: RegisterDef
    requested_value: Any
    encoded_registers: tuple[int, ...]
    dry_run: bool = False


@dataclass(frozen=True)
class IdmClientDiagnostics:
    """Sanitized diagnostics for the Modbus backend."""

    navigator_type: str
    modbus_connected: bool
    firmware: str | None = None
    last_error: str | None = None
    permanently_failed_registers: tuple[str, ...] = ()
    connection_suspect: bool = False
    batch_unsafe_registers: tuple[str, ...] = ()


@dataclass(frozen=True)
class FeatureFlags:
    """Opt-in feature switches for safer rollout of new API surfaces."""

    enable_nav2_web: bool = True
    enable_nav10_ws: bool = True
    enable_experimental_features: bool = False
    enable_write_support: bool = True
    enable_debug_endpoints: bool = False


class AdaptiveBackoff:
    """Small reusable exponential backoff helper for network retry loops."""

    def __init__(
        self,
        *,
        initial: float = 5.0,
        multiplier: float = 3.0,
        maximum: float = 300.0,
    ) -> None:
        if initial <= 0:
            raise ValueError("initial backoff must be positive")
        if multiplier < 1:
            raise ValueError("backoff multiplier must be >= 1")
        if maximum < initial:
            raise ValueError("maximum backoff must be >= initial")
        self._initial = float(initial)
        self._multiplier = float(multiplier)
        self._maximum = float(maximum)
        self._current = self._initial

    def next_delay(self) -> float:
        delay = self._current
        self._current = min(self._current * self._multiplier, self._maximum)
        return delay

    def reset(self) -> None:
        self._current = self._initial


class PollRateLimiter:
    """Simple monotonic rate limiter for Modbus/web/diagnostic polling loops."""

    def __init__(self, interval: float, *, clock: Callable[[], float] = time.monotonic) -> None:
        if interval < 0:
            raise ValueError("poll interval must be >= 0")
        self._interval = float(interval)
        self._clock = clock
        self._next_allowed = 0.0

    @property
    def interval(self) -> float:
        return self._interval

    def remaining(self) -> float:
        return max(0.0, self._next_allowed - self._clock())

    def allow(self) -> bool:
        return self.remaining() <= 0

    def mark(self) -> None:
        self._next_allowed = self._clock() + self._interval


_INTEGER_DATATYPES = frozenset(
    {
        DataType.UCHAR,
        DataType.INT8,
        DataType.INT16,
        DataType.UINT16,
        DataType.BITFLAG,
    }
)


class ModbusCodec:
    """Centralized Modbus register encoder/decoder."""

    _STRUCT_HH: struct.Struct = struct.Struct("<HH")
    _STRUCT_F: struct.Struct = struct.Struct("<f")

    @staticmethod
    def decode_float32(registers: list[int], *, swapped: bool = False) -> float:
        if len(registers) < 2:
            raise ValueError("FLOAT32 decoding requires two registers")
        words = (registers[1], registers[0]) if swapped else (registers[0], registers[1])
        return float(
            ModbusCodec._STRUCT_F.unpack(ModbusCodec._STRUCT_HH.pack(words[0], words[1]))[0]
        )

    @staticmethod
    def encode_float32(value: float, *, swapped: bool = False) -> list[int]:
        raw = ModbusCodec._STRUCT_F.pack(value)
        low, high = ModbusCodec._STRUCT_HH.unpack(raw)
        return [high, low] if swapped else [low, high]

    @staticmethod
    def decode_int16(register: int) -> int:
        value = register & 0xFFFF
        return value - 65536 if value >= 32768 else value

    @staticmethod
    def encode_int16(value: int) -> int:
        if not (-32768 <= value <= 32767):
            raise ValueError(f"Value {value} out of INT16 range")
        return value + 65536 if value < 0 else value

    @staticmethod
    def decode_int8(register: int) -> int:
        value = register & 0xFF
        return value - 256 if value >= 128 else value

    @staticmethod
    def encode_int8(value: int) -> int:
        if not (-128 <= value <= 127):
            raise ValueError(f"Value {value} out of INT8 range")
        return value + 256 if value < 0 else value


@dataclass
class IdmModelInfo:
    model_name: str
    active_heating_circuits: list[str]
    zone_modules: int
    has_solar: bool
    has_isc: bool
    has_pv: bool
    has_cascade: bool
    features: set[str] = field(default_factory=set)
    firmware_version: float | None = None
    # Navigator 1.x only: how the power measurement at 4122 answers, or None.
    power_meter_register_type: RegisterType | None = None

    @property
    def is_pro(self) -> bool:
        return self.zone_modules > 0


@dataclass(frozen=True)
class ModbusErrorContext:
    operation: str
    address: int
    count: int
    register_type: str
    error_type: str
    message: str
    attempt: int


@dataclass(frozen=True)
class _EepromWriteReservation:
    """An EEPROM-sensitive write that passed validation and has not finished.

    One object per write, so the write that holds the register's throttle
    slot can be told from a newer one started after a ``reset_write_throttle``.
    """

    register_name: str


@dataclass
class RegisterDef:
    address: int
    datatype: DataType
    name: str
    unit: str | None = None
    writable: bool = False
    min_val: float | None = None
    max_val: float | None = None
    enum_options: dict[int, str] | None = None
    multiplier: float = 1.0
    register_type: RegisterType = RegisterType.INPUT
    eeprom_sensitive: bool = False
    cyclic_required: bool = False
    cyclic_write_ttl: float | None = None
    binary: bool = False
    enabled_by_default: bool = True
    state_class: str | None = None
    icon: str | None = None
    write_only: bool = False
    exclude_from_write: set[int] | None = None
    source: str = DEFAULT_REGISTER_SOURCE
    source_version: str = DEFAULT_REGISTER_SOURCE_VERSION
    supported_models: tuple[str, ...] = field(
        default_factory=lambda: (MODEL_NAVIGATOR_10, MODEL_NAVIGATOR_20, MODEL_NAVIGATOR_PRO)
    )
    sentinel_values: tuple[int | float | str, ...] = ()
    last_verified: str | None = None
    step: float | None = None
    size: int = field(init=False)

    def matches_request_shape(self, other: RegisterDef) -> bool:
        """Return whether ``other`` addresses the same data point on the wire.

        Two definitions describe the same request when name, register type,
        address and datatype agree: the data point is then read or written
        with the same function code, start address, count and decoding.
        Metadata such as writability, range or step is deliberately not part
        of the comparison; the request shape is.
        """
        return (
            self.name == other.name
            and self.register_type is other.register_type
            and self.address == other.address
            and self.datatype is other.datatype
        )

    def __post_init__(self) -> None:
        if not isinstance(self.datatype, DataType):
            raise ValueError(f"Invalid datatype: {self.datatype}")
        if not isinstance(self.register_type, RegisterType):
            raise ValueError(f"Invalid register type: {self.register_type}")
        if self.register_type is RegisterType.COIL and self.datatype is not DataType.BOOL:
            # A coil is one bit; any wider datatype cannot be transported by
            # FC01/FC05 and would silently decode garbage from a word read.
            raise ValueError(f"Coil register {self.name} must use DataType.BOOL")
        if self.address < 0:
            raise ValueError(f"Register address must be non-negative, got {self.address}")
        if not self.source:
            raise ValueError(f"Register source must not be empty for {self.name}")
        if not self.source_version:
            raise ValueError(f"Register source version must not be empty for {self.name}")
        if not self.supported_models:
            raise ValueError(f"Register {self.name} must declare at least one supported model")
        if not math.isfinite(self.multiplier) or self.multiplier == 0:
            raise ValueError(f"Multiplier must be finite and non-zero, got {self.multiplier}")
        if self.step is not None and (not math.isfinite(self.step) or self.step <= 0):
            raise ValueError(f"Step must be finite and positive, got {self.step}")
        if self.min_val is not None and not math.isfinite(self.min_val):
            raise ValueError(f"Minimum value must be finite, got {self.min_val}")
        if self.max_val is not None and not math.isfinite(self.max_val):
            raise ValueError(f"Maximum value must be finite, got {self.max_val}")
        if self.min_val is not None and self.max_val is not None and self.min_val > self.max_val:
            raise ValueError(f"Minimum value {self.min_val} exceeds maximum {self.max_val}")
        if not self.writable and (
            self.eeprom_sensitive
            or self.cyclic_required
            or self.write_only
            or self.exclude_from_write
        ):
            raise ValueError(f"Write metadata requires writable=True for register {self.name}")
        if self.eeprom_sensitive and self.cyclic_required:
            raise ValueError(f"Register {self.name} cannot be both EEPROM-sensitive and cyclic")
        if self.cyclic_write_ttl is not None:
            if not self.cyclic_required:
                raise ValueError(f"Cyclic write TTL requires cyclic_required=True for {self.name}")
            if not math.isfinite(self.cyclic_write_ttl) or self.cyclic_write_ttl <= 0:
                raise ValueError(f"Cyclic write TTL must be finite and positive for {self.name}")
        self.size = 2 if self.datatype == DataType.FLOAT else 1

    @property
    def write_class(self) -> WriteClass:
        if not self.writable:
            return WriteClass.FORBIDDEN
        if self.write_only:
            return WriteClass.WRITE_ONLY
        if self.cyclic_required:
            return WriteClass.CYCLIC
        if self.eeprom_sensitive:
            return WriteClass.EEPROM
        return WriteClass.VOLATILE

    @property
    def effective_sentinel_values(self) -> tuple[int | float | str, ...]:
        """Sentinel values that mean 'unused / not configured' for this register.

        If the register declares ``sentinel_values`` explicitly, that set is
        authoritative (this allows opt-outs and overrides, e.g. pump-status
        registers where ``-1`` is a valid 'off' reading). Otherwise the
        datatype-specific default from ``DATATYPE_SENTINEL_DEFAULTS`` applies.
        Consumers should treat a non-empty result as the single authority for the
        unused classification and not also apply a numeric heuristic.
        """
        if self.sentinel_values:
            return self.sentinel_values
        return DATATYPE_SENTINEL_DEFAULTS.get(self.datatype, ())


class IdmModbusClient:
    """Async Modbus TCP client for IDM Navigator heat pumps.

    Features:
      - Automatic reconnection on connection loss
      - Configurable retries with exponential backoff
      - Batch reads with automatic grouping and fallback to individual reads
      - Permanently failed register tracking to avoid repeated failures
      - Model detection with capability probing
      - Support for both input and holding registers
    """

    def __init__(
        self,
        host: str,
        port: int = 502,
        slave_id: int = 1,
        timeout: float = DEFAULT_TIMEOUT,
        max_retries: int = MAX_RETRIES,
        *,
        pymodbus_retries: int = _PMODBUS_RETRIES_DEFAULT,
        max_group_size: int = _MAX_GROUP_SIZE,
        transport: IdmModbusTransport | None = None,
    ) -> None:
        if not host:
            raise ValueError("Host must not be empty")
        if not (1 <= port <= 65535):
            raise ValueError(f"Port must be between 1 and 65535, got {port}")
        if not (1 <= slave_id <= 247):
            raise ValueError(f"Slave ID must be between 1 and 247, got {slave_id}")
        if max_retries < 1:
            raise ValueError(f"max_retries must be >= 1, got {max_retries}")
        if pymodbus_retries < 0:
            raise ValueError(f"pymodbus_retries must be >= 0, got {pymodbus_retries}")
        if max_group_size < 1:
            raise ValueError(f"max_group_size must be >= 1, got {max_group_size}")
        timeout_float = float(timeout)
        if not math.isfinite(timeout_float) or timeout_float <= 0:
            raise ValueError(f"timeout must be a finite positive number, got {timeout}")

        self._host = host
        self._port = int(port)
        self._slave_id = int(slave_id)
        self._timeout = timeout_float
        self._max_retries = int(max_retries)
        self._pymodbus_retries = int(pymodbus_retries)
        self._max_group_size = int(max_group_size)
        if transport is None:
            # Built-in path: direct Modbus TCP via pymodbus. Since 2.0.0 that
            # is an optional extra, so the transport is constructed lazily and
            # raises an actionable ImportError when it is not installed (#85).
            transport = create_pymodbus_transport(
                host=self._host,
                port=self._port,
                timeout=self._timeout,
                retries=self._pymodbus_retries,
                slave_id=self._slave_id,
            )
        elif not isinstance(transport, IdmModbusTransport):
            raise TypeError("transport must satisfy the IdmModbusTransport protocol")
        self._transport: IdmModbusTransport = transport
        self._lock = asyncio.Lock()
        self._register_failures: dict[str, int] = {}
        self._permanently_failed_registers: set[str] = set()
        self._unsupported_registers: set[str] = set()
        self._batch_unsafe_registers: set[str] = set()
        # Per-register record of the last read outcome (value, raw words,
        # rejection reason) so consumers can expose what the controller
        # actually returned — including values discarded as out of range
        # (idm-heatpump-hass issue #364: garbage words that hide a float).
        self._register_outcomes: dict[str, dict[str, Any]] = {}
        # Registers whose invalid read (out-of-range value or undecodable
        # data) has already produced a WARNING. A persistently invalid
        # register is re-read on every poll by design — the value can come
        # back into range at any time, e.g. after a controller menu change —
        # so it must not be isolated like an Illegal Data Address register.
        # But the warning is logged only once per episode; repeats go to
        # DEBUG (idm-heatpump-hass issue #460: one WARNING per 12 s poll
        # produced 6600+ log entries per day). Cleared when the register
        # reads valid again or via reset_failed_registers().
        self._invalid_value_warned: set[str] = set()
        self._model_info: IdmModelInfo | None = None
        self._last_eeprom_writes: dict[str, float] = {}
        # EEPROM-sensitive writes that are validated and still on the wire,
        # keyed by register name. The throttle check and the write itself are
        # separated by awaits, so without this record two concurrent writes to
        # the same EEPROM register would both pass the check and both reach
        # the device (see _send_write).
        self._eeprom_writes_in_flight: dict[str, _EepromWriteReservation] = {}
        self._cyclic_write_deadlines: dict[str, float] = {}
        self._last_error_context: ModbusErrorContext | None = None
        # Per-address record of whether the last probe_register() call was
        # rejected by the device with Illegal Data Address. Model detection
        # reads it to tell "register not implemented" apart from "no answer".
        self._probe_illegal_rejections: dict[int, bool] = {}
        # Set by probe_register() when a probe failed for transport reasons
        # (timeout, reset, no answer). A failed probe reads as "register not
        # implemented", so detect_model() refuses to publish a result that was
        # built while the link was failing at any point of the run.
        self._probe_transport_failed: bool = False
        self._eeprom_write_interval = DEFAULT_EEPROM_WRITE_INTERVAL
        self._time = time.monotonic
        # Set to True after any connection/transport failure
        # (IdmConnectionError, IdmTransportError, OSError, or TimeoutError). The
        # next _ensure_connected() then closes the (possibly half-open) socket
        # and reconnects hard, instead of trusting pymodbus's .connected flag
        # which stays True after the remote end silently drops the TCP link.
        # This avoids the first failed send that would otherwise log
        # "Cancel send, because not connected!" at ERROR level inside pymodbus.
        self._connection_suspect: bool = False
        # Cache the register map built from the detected model info. The map is
        # deterministic and is consulted on every write for model availability,
        # so rebuilding it repeatedly is wasteful.
        self._cached_register_map: dict[str, RegisterDef] | None = None

    @property
    def _client(self) -> IdmModbusTransport | None:
        """Backward-compatible alias for ``self._transport``.

        Pre-1.0 tests and consumers assign a fake transport via
        ``client._client = fake``; the property preserves that seam so the
        legacy test suite keeps working without touching private attribute
        names. Reads return the active transport (or ``None`` before
        assignment, mirroring the old ``AsyncModbusTcpClient | None`` shape).
        """
        return self._transport

    @_client.setter
    def _client(self, value: IdmModbusTransport | None) -> None:
        self._transport = value  # type: ignore[assignment]

    def __repr__(self) -> str:
        connected = self._transport is not None and bool(self._transport.connected)
        return f"IdmModbusClient(host={self._host!r}, port={self._port}, slave_id={self._slave_id}, connected={connected})"

    @property
    def host(self) -> str:
        return self._host

    @property
    def port(self) -> int:
        return self._port

    @property
    def is_connected(self) -> bool:
        return self._client is not None and self._client.connected

    @property
    def eeprom_write_interval(self) -> float:
        """Minimum seconds between two writes to the same EEPROM register.

        EEPROM registers have a limited number of write cycles. The default
        (``DEFAULT_EEPROM_WRITE_INTERVAL`` = 60 s) protects the hardware by
        refusing a second write to the same EEPROM register within the interval.
        Consumers may lower it for power-user/debug setups, explicitly accepting
        faster EEPROM wear.
        """
        return self._eeprom_write_interval

    @eeprom_write_interval.setter
    def eeprom_write_interval(self, value: float) -> None:
        if not math.isfinite(value) or value <= 0:
            raise ValueError(f"eeprom_write_interval must be finite and positive, got {value}")
        self._eeprom_write_interval = float(value)

    @property
    def model_info(self) -> IdmModelInfo | None:
        return self._model_info

    @property
    def model_name(self) -> str:
        """Return the detected model name, falling back to the default model.

        Falls back to MODEL_NAVIGATOR_20 if detect_model() has not been
        called yet, or if detection was inconclusive (MODEL_UNKNOWN).
        """
        if self._model_info is None or self._model_info.model_name == MODEL_UNKNOWN:
            return MODEL_NAVIGATOR_20
        return self._model_info.model_name

    def set_model_info(self, model_info: IdmModelInfo) -> None:
        """Set or override the detected model info explicitly."""
        self._model_info = model_info
        self._cached_register_map = None

    async def connect(self) -> None:
        """Establish a connection to the Modbus device."""
        async with self._lock:
            await self._connect_internal()

    async def _connect_internal(self) -> None:
        """Internal connect that must be called while holding self._lock.

        Skips the transport ``connect()`` when it already reports connected,
        so the no-op-when-connected behaviour is consistent across the default
        Pymodbus adapter and any injected transport.
        """
        if self._transport is None:
            raise IdmConnectionError(f"No transport configured for {self._host}:{self._port}")
        if self._transport.connected:
            return
        await self._transport.connect()

    async def disconnect(self) -> None:
        """Close the connection and release resources."""
        async with self._lock:
            if self._transport is not None:
                await self._transport.close()

    async def _ensure_connected(self) -> IdmModbusTransport:
        """Return a connected transport, reconnecting if necessary.

        If ``_connection_suspect`` is set (a prior IO failed) the current
        transport is closed even when ``.connected`` is still True,
        because pymodbus only detects a remotely-dropped TCP link on the
        next send. Closing proactively avoids the noisy
        ``Log.error("Cancel send, because not connected!")`` record that
        pymodbus otherwise emits before our retry loop can reconnect.
        """
        if (
            self._transport is not None
            and self._transport.connected
            and not self._connection_suspect
        ):
            return self._transport
        async with self._lock:
            if self._connection_suspect and self._transport is not None:
                _LOGGER.debug(
                    "Closing suspect transport connection to %s:%s before reconnect",
                    self._host,
                    self._port,
                )
                await self._transport.close()
                self._connection_suspect = False
            await self._connect_internal()
            return self._transport

    async def force_reconnect(self) -> None:
        """Hard-close the current TCP connection and open a fresh one.

        Public hook for consumers (e.g. the Home Assistant integration)
        to trigger an immediate reconnect after repeated failures without
        waiting for the next poll cycle. Safe to call when no connection
        exists yet. Always clears ``_connection_suspect``.
        """
        async with self._lock:
            if self._transport is not None:
                await self._transport.close()
            self._connection_suspect = False
            await self._connect_internal()

    def _require_client(self) -> IdmModbusTransport:
        """Return the transport or raise if not connected (call while holding lock).

        Transports that declare ``connects_lazily`` (shared links, since
        2.15.0) establish the wire on the first request, so a False
        ``connected`` right after ``connect()`` is not an error for them;
        every other transport still has to report an open socket before a
        request may go out.
        """
        if self._transport is None or (
            not self._transport.connected and not getattr(self._transport, "connects_lazily", False)
        ):
            raise IdmConnectionError(f"Not connected to {self._host}:{self._port}")
        return self._transport

    def _require_coil_transport(self) -> IdmCoilTransportExtension:
        """Return the transport as a coil-capable one, or raise clearly.

        Coil access (FC01/FC05) is an optional transport extension so that
        transports written against the original 1.0 boundary keep working for
        word registers. When a coil register is read or written through such a
        transport, fail with an actionable error instead of an AttributeError.
        """
        transport = self._require_client()
        if isinstance(transport, IdmCoilTransportExtension):
            return transport
        raise IdmTransportError(
            "The injected transport does not implement coil access (FC01/FC05);"
            " add read_coils/write_coil (IdmCoilTransportExtension) to it"
        )

    async def _retry_command(
        self,
        operation: str,
        address: int,
        count: int,
        reg_type: RegisterType,
        command: Callable[[], Awaitable[_T]],
        *,
        max_retries: int | None = None,
    ) -> _T:
        """Execute an async Modbus command with retries and exponential backoff.

        The lock is held for the duration of the retry loop so that connection
        state cannot change underneath us between attempts.
        """
        retries = self._max_retries if max_retries is None else max(1, int(max_retries))
        async with self._lock:
            for attempt in range(retries):
                try:
                    result = await command()
                    self._connection_suspect = False
                    return result
                except _TRANSPORT_ERRORS as err:
                    # A connection or no-response transport failure means the
                    # TCP session may be stale just like a socket reset, so it
                    # must use the hard-reconnect path rather than retrying on
                    # the same connection.
                    self._connection_suspect = True
                    self._record_error_context(
                        operation,
                        address,
                        count,
                        reg_type,
                        err,
                        attempt + 1,
                    )
                    if attempt == retries - 1:
                        _LOGGER.warning(
                            "Modbus %s at address %d failed after %d attempts: %s",
                            operation,
                            address,
                            retries,
                            err,
                        )
                        raise
                    _LOGGER.debug(
                        "Modbus %s at address %d failed (attempt %d/%d): %s; retrying",
                        operation,
                        address,
                        attempt + 1,
                        retries,
                        err,
                    )
                    await self._try_reconnect()
                    await asyncio.sleep(RETRY_BACKOFF_BASE * (2**attempt))
                except IllegalAddressError as err:
                    # Illegal Data Address is permanent for the given address
                    # (the register is not implemented on this device). Retrying
                    # would only produce repeated warnings that flood the log
                    # when optional register blocks are read against a device
                    # that does not support them. Re-raise immediately at debug
                    # level so callers can react and isolate the address.
                    self._record_error_context(
                        operation,
                        address,
                        count,
                        reg_type,
                        err,
                        attempt + 1,
                    )
                    _LOGGER.debug(
                        "Modbus %s at address %d reports Illegal Data Address; "
                        "not retrying (register not implemented on this device)",
                        operation,
                        address,
                    )
                    raise
                except IdmDeviceError as err:
                    self._record_error_context(
                        operation,
                        address,
                        count,
                        reg_type,
                        err,
                        attempt + 1,
                    )
                    if attempt == retries - 1:
                        _LOGGER.warning(
                            "Modbus %s at address %d failed after %d attempts: %s",
                            operation,
                            address,
                            retries,
                            err,
                        )
                        raise
                    _LOGGER.debug(
                        "Modbus %s at address %d failed (attempt %d/%d): %s; retrying",
                        operation,
                        address,
                        attempt + 1,
                        retries,
                        err,
                    )
                    await asyncio.sleep(RETRY_BACKOFF_BASE * (2**attempt))
        raise RuntimeError("Unreachable: max_retries validated to be >= 1")

    async def _read_registers(
        self,
        address: int,
        count: int,
        reg_type: RegisterType = RegisterType.INPUT,
        *,
        max_retries: int | None = None,
        request_timeout: float | None = None,
    ) -> list[int]:
        """Read registers (or coils, as 0/1 words) with retries and backoff.

        Coil reads (``reg_type=COIL``) go through the transport's optional
        FC01 extension and are normalised to ``list[int]`` of 0/1 so the
        shared batch/decode machinery treats them like one-bit words.
        """
        if reg_type is RegisterType.COIL and not isinstance(
            self._transport, IdmCoilTransportExtension
        ):
            # Capability check outside the retry loop: a transport without
            # FC01/FC05 support will never succeed, so retrying (and
            # reconnecting) would only add noise before the same failure.
            raise IdmTransportError(
                "The injected transport does not implement coil access (FC01/FC05);"
                " add read_coils/write_coil (IdmCoilTransportExtension) to it"
            )

        async def _command() -> list[int]:
            if reg_type is RegisterType.COIL:
                coil_transport = self._require_coil_transport()
                bits = await _await_with_optional_timeout(
                    coil_transport.read_coils(address=address, count=count),
                    request_timeout,
                )
                # Same normalisation as every other transport: raw booleans
                # become 0/1 words so decode_value() handles them uniformly.
                result: list[int] = [1 if bit else 0 for bit in bits]
            elif reg_type == RegisterType.HOLDING:
                transport = self._require_client()
                result = list(
                    await _await_with_optional_timeout(
                        transport.read_holding_registers(address=address, count=count),
                        request_timeout,
                    )
                )
            else:
                transport = self._require_client()
                result = list(
                    await _await_with_optional_timeout(
                        transport.read_input_registers(address=address, count=count),
                        request_timeout,
                    )
                )
            # The transport contract guarantees raw register words, but the
            # requested count is a client-side invariant that every transport
            # (default and injected) must satisfy. Validate centrally so a
            # short or shifted response is classified as a transient Modbus
            # failure rather than silently decoding the wrong data.
            if len(result) != count:
                # Deliberately IdmDeviceError, not IdmTransportError: this
                # count mismatch is answered by the batch reader falling back
                # to individual reads, which isolates the offending register.
                # Classifying it as a transport failure would instead re-raise
                # and reconnect, silently removing that per-register isolation
                # - a resilience change this release does not intend to make.
                raise IdmDeviceError(
                    f"Incomplete Modbus response at address {address}: "
                    f"got {len(result)} registers, expected {count}"
                )
            return result

        return await self._retry_command(
            "read",
            address,
            count,
            reg_type,
            _command,
            max_retries=max_retries,
        )

    async def _try_reconnect(self) -> None:
        """Attempt a single reconnect (must be called while holding self._lock)."""
        _LOGGER.debug("Attempting reconnect to %s:%s", self._host, self._port)
        try:
            if self._transport is not None:
                await self._transport.close()
            await self._connect_internal()
        except _TRANSPORT_ERRORS as err:
            # Leave _connection_suspect set so the next _ensure_connected()
            # outside the retry loop will try a fresh connect rather than
            # trusting a stale .connected flag.
            _LOGGER.debug("Reconnect attempt failed: %s", err)
            return
        # Successful TCP handshake. The link may still be unproven for
        # Modbus traffic, so we keep _connection_suspect=True until a real
        # IO round-trip succeeds (the read/write loops clear it on success).

    async def _write_registers(self, address: int, values: list[int]) -> None:
        """Write holding registers with retries and exponential backoff."""

        async def _command() -> None:
            transport = self._require_client()
            await transport.write_registers(address=address, values=[int(v) for v in values])

        await self._retry_command(
            "write",
            address,
            len(values),
            RegisterType.HOLDING,
            _command,
        )

    async def _write_coil(self, address: int, value: bool) -> None:
        """Write a single coil (FC05) with retries and exponential backoff."""
        if not isinstance(self._transport, IdmCoilTransportExtension):
            raise IdmTransportError(
                "The injected transport does not implement coil access (FC01/FC05);"
                " add read_coils/write_coil (IdmCoilTransportExtension) to it"
            )

        async def _command() -> None:
            coil_transport = self._require_coil_transport()
            await coil_transport.write_coil(address=address, value=bool(value))

        await self._retry_command(
            "write",
            address,
            1,
            RegisterType.COIL,
            _command,
        )

    def _record_error_context(
        self,
        operation: str,
        address: int,
        count: int,
        reg_type: RegisterType,
        err: Exception,
        attempt: int,
    ) -> None:
        self._last_error_context = ModbusErrorContext(
            operation=operation,
            address=address,
            count=count,
            register_type=reg_type.value,
            error_type=type(err).__name__,
            message=str(err),
            attempt=attempt,
        )

    def get_last_error_context(self) -> ModbusErrorContext | None:
        return self._last_error_context

    def clear_last_error_context(self) -> None:
        self._last_error_context = None

    async def probe_register(
        self,
        address: int,
        count: int = 1,
        *,
        max_retries: int | None = None,
        timeout: float | None = None,
        register_type: RegisterType = RegisterType.INPUT,
    ) -> list[int] | None:
        """Try to read a register without affecting failure tracking.

        Returns the register values or None if the read fails. Each probe also
        records in ``_probe_illegal_rejections`` whether the device explicitly
        rejected the address with Illegal Data Address, so model detection can
        distinguish "register not implemented" from "no answer at all". A
        failure caused by the transport (timeout, reset, no answer) or by an
        answer for the whole endpoint (Acknowledge, Server Device Busy, a
        gateway exception) is remembered in ``_probe_transport_failed`` for
        the same reason: that probe did not learn anything about the register.

        ``register_type`` selects the read function, an input register (FC04)
        or a holding register (FC03). Probing one address with both codes
        leaves the rejection record of the last probe.
        """
        try:
            await self._ensure_connected()
            regs = await self._read_registers(
                address,
                count,
                register_type,
                max_retries=max_retries,
                request_timeout=timeout,
            )
        except (IdmModbusError, OSError) as err:
            self._probe_illegal_rejections[address] = _is_illegal_address_exception(err)
            if isinstance(err, _TRANSPORT_ERRORS) or _is_transient_device_error(err):
                self._probe_transport_failed = True
            return None
        self._probe_illegal_rejections[address] = False
        return regs

    async def _probe_model_register(self, address: int, count: int = 1) -> list[int] | None:
        """Probe model/capability registers with short, single-attempt reads."""
        return await self.probe_register(
            address,
            count,
            max_retries=MODEL_DETECTION_MAX_RETRIES,
            timeout=MODEL_DETECTION_TIMEOUT,
        )

    def _probe_rejected_illegal_address(self, address: int) -> bool | None:
        """Return whether a probed address was rejected, or None if never probed."""
        return self._probe_illegal_rejections.get(address)

    async def _matches_navigator_17_signature(self) -> bool:
        """Detect the Navigator 1.0/1.7 protocol family by its response shape.

        The 1.x family responds on the low FC04 input block (from address
        1000) while rejecting the shared 2.0/10/Pro family's heating-circuit
        and zone-module blocks with Modbus exception code 2. A device that
        answers nothing (offline) or that responds on the heating-circuit
        block must not classify as Navigator 1.7. Updated 1.x firmware can
        answer the post-2016 PV supplement and the power registers, so those
        addresses are deliberately not part of the signature.

        Only probes already made during this detection run decide the
        rejection set; the single new probe is the core-block response check,
        which goes through the same :meth:`probe_register` seam.
        """
        core = await self._probe_model_register(_DETECT_NAV17_CORE, 2)
        if core is None or len(core) != 2:
            return False
        for address in _DETECT_NAV17_REJECTED:
            if self._probe_rejected_illegal_address(address) is not True:
                return False
        return True

    async def _detect_navigator_17_power_meter(self, *, has_pv: bool) -> RegisterType | None:
        """Return how a Navigator 1.x serves the power measurement at 4122.

        Some 1.x firmware answers 4122 without the PV block at 74, and only as
        a holding register (FC03), so neither the PV probe nor an FC04 read
        finds it. A positive reading settles the question. Zero does not: it is
        normal at idle, but a unit could also answer the wrong function code
        with it, so both are asked. When both report zero, a unit with the PV
        block keeps the documented FC04 and one without it uses FC03, the only
        form verified on such a unit. An address the device rejects means "not
        available". An answer for the whole endpoint means nothing of the
        kind, so both reads go through :meth:`probe_register` and such an
        answer fails the detection like every other probe.
        """
        answered_zero: list[RegisterType] = []
        for register_type in (RegisterType.INPUT, RegisterType.HOLDING):
            regs = await self.probe_register(
                _DETECT_NAV17_POWER_METER,
                2,
                max_retries=MODEL_DETECTION_MAX_RETRIES,
                timeout=MODEL_DETECTION_TIMEOUT,
                register_type=register_type,
            )
            if regs is None:
                continue
            value = self._probe_float_value(regs, min_val=0.0, max_val=100.0)
            if value is None:
                continue
            if value > 0.0:
                return register_type
            answered_zero.append(register_type)
        if not answered_zero:
            return None
        return answered_zero[0] if has_pv else answered_zero[-1]

    @staticmethod
    def _probe_float_value(
        regs: list[int] | None,
        *,
        min_val: float | None = None,
        max_val: float | None = None,
    ) -> float | None:
        """Decode and optionally validate a FLOAT32 register pair from probing.

        Returns the decoded float if the response is valid and within bounds.
        Returns None for missing/short responses, NaN/Inf, out-of-range values,
        or struct decode errors.
        """
        if regs is None or len(regs) != 2:
            return None
        try:
            val = ModbusCodec.decode_float32(regs)
        except (struct.error, ValueError):
            return None
        if math.isnan(val) or math.isinf(val):
            return None
        if min_val is not None and val < min_val:
            return None
        if max_val is not None and val > max_val:
            return None
        return val

    async def detect_model(self, *, read_firmware: bool = True) -> IdmModelInfo:
        """Detect the IDM heat pump model and capabilities by probing registers.

        Strategy:
          1. Probe heating circuit flow temperatures (1350-1362) and, as a
             second presence signal, the active operating-mode register
             (1498-1504). All seven slots A-G are probed; detection does not
             early-break on sentinel slots, because installed circuits can be
             non-contiguous (e.g. only A and D configured, with B/C unconfigured).
             A circuit counts as active when its flow temperature is a real
             value (not the -1.0 sentinel) OR its active-mode register is not
             the UCHAR "not configured" sentinel (raw word 0xFFFF). The first
             slot of each signal is probed individually (it gates the family
             signature below); when it answers, the remaining slots are read
             with one adjacent batch per signal, falling back to per-slot
             probes whenever a batch fails or returns a wrong length.
          2. Probe zone module presence (2000, 2065, ...)
          3. Probe solar register (1850)
          4. Probe ISC register (1870)
          5. Probe PV register (74)
          6. Probe cascade register (1147)
          7. Probe Navigator-10-only power-limit register (4108) when needed
          8. A rejection (Illegal Data Address) of the heating-circuit block
             base (1350) gates the Navigator 1.0/1.7 family signature: the
             core input block (1000) responds while the shared family
             addresses are all rejected. This runs before the circuit-based
             classification because the shared active-mode probes (1498+)
             overlap the 1.x status block (1500+) and could fake circuits.

        A probe that gets no answer is indistinguishable from a register the
        device does not implement, so the result is only trustworthy when the
        link carried every probe. If any probe failed for transport reasons
        (timeout, reset, no answer), detection raises
        :class:`IdmConnectionError` instead of returning a model built from
        gaps - even when later probes succeeded again.

        Args:
            read_firmware: Probe Modbus register 4120 for the firmware version.
                Disable this when a consumer prefers the optional local web
                software version or wants to avoid this unreliable register.
        """
        await self._ensure_connected()
        self._probe_illegal_rejections.clear()
        self._probe_transport_failed = False

        # Heating-circuit presence probing. The first slot of each signal is
        # always probed individually: it gates the Navigator 1.7 family
        # signature below, and its Illegal-Data-Address rejection must be
        # recorded from an individual request exactly as before. When the gate
        # answers, the remaining slots are fetched with one adjacent batch per
        # signal (flow temperatures 1350-1363, active modes 1498-1504; strict
        # adjacency without overlap per docs/Register-Map-Invariants.md, whose
        # 2026-07-10 capture verified identical batch/individual words). Any
        # batch failure or wrong-length answer falls back to per-slot probes,
        # so firmware quirks degrade to the previous request shape.
        flow_span = MAX_HEATING_CIRCUITS * _DETECT_HC_STEP
        flow_gate = await self._probe_model_register(_DETECT_HC_FLOW_BASE, 2)
        flow_slots: list[list[int] | None]
        if flow_gate is not None:
            flow_batch = await self._probe_model_register(_DETECT_HC_FLOW_BASE, flow_span)
            if flow_batch is not None and len(flow_batch) == flow_span:
                flow_slots = [
                    flow_batch[i * _DETECT_HC_STEP : (i + 1) * _DETECT_HC_STEP]
                    for i in range(MAX_HEATING_CIRCUITS)
                ]
            else:
                flow_slots = [
                    flow_gate,
                    *[
                        await self._probe_model_register(
                            _DETECT_HC_FLOW_BASE + i * _DETECT_HC_STEP, 2
                        )
                        for i in range(1, MAX_HEATING_CIRCUITS)
                    ],
                ]
        else:
            flow_slots = [
                flow_gate,
                *[
                    await self._probe_model_register(_DETECT_HC_FLOW_BASE + i * _DETECT_HC_STEP, 2)
                    for i in range(1, MAX_HEATING_CIRCUITS)
                ],
            ]

        mode_gate = await self._probe_model_register(_DETECT_HC_ACTIVE_MODE_BASE, 1)
        mode_slots: list[list[int] | None]
        if mode_gate is not None:
            mode_batch = await self._probe_model_register(
                _DETECT_HC_ACTIVE_MODE_BASE, MAX_HEATING_CIRCUITS
            )
            if mode_batch is not None and len(mode_batch) == MAX_HEATING_CIRCUITS:
                mode_slots = [[mode_batch[i]] for i in range(MAX_HEATING_CIRCUITS)]
            else:
                mode_slots = [
                    mode_gate,
                    *[
                        await self._probe_model_register(_DETECT_HC_ACTIVE_MODE_BASE + i, 1)
                        for i in range(1, MAX_HEATING_CIRCUITS)
                    ],
                ]
        else:
            mode_slots = [
                mode_gate,
                *[
                    await self._probe_model_register(_DETECT_HC_ACTIVE_MODE_BASE + i, 1)
                    for i in range(1, MAX_HEATING_CIRCUITS)
                ],
            ]

        active_circuits: list[str] = []
        for i in range(MAX_HEATING_CIRCUITS):
            regs = flow_slots[i]
            # The unbounded decode tells a NaN/Inf or short answer (None) from
            # any finite value; the bounded one is a real flow temperature.
            finite = self._probe_float_value(regs)
            val = self._probe_float_value(regs, min_val=-50.0, max_val=80.0)
            # Navigator controllers return -1.0 for the flow-temperature
            # register of an unconfigured heating-circuit slot. The register
            # still responds, so the -1.0 sentinel alone must not imply an
            # active circuit, but a real (non-sentinel) reading is a strong
            # presence signal.
            flow_unavailable = finite == _DETECT_HC_FLOW_UNAVAILABLE
            flow_real = val is not None and not flow_unavailable

            # Second presence signal: the active operating-mode register. An
            # installed circuit answers with a low byte != 255 (raw 0xFFFF is
            # the UCHAR "not configured" sentinel). This catches circuits that
            # report -1.0 on flow temperature (e.g. pump off, no flow sensor)
            # while still being physically configured.
            mode_regs = mode_slots[i]
            mode_configured = (
                mode_regs is not None
                and len(mode_regs) == 1
                and (mode_regs[0] & 0xFF) != _DETECT_HC_ACTIVE_MODE_UNAVAILABLE
            )

            if flow_real:
                active_circuits.append(HEATING_CIRCUIT_LETTERS[i])
            elif mode_configured:
                # Flow temperature is absent/sentinel but the active-mode
                # register confirms the circuit is configured. Treat as active.
                active_circuits.append(HEATING_CIRCUIT_LETTERS[i])
            elif finite is not None and not flow_unavailable:
                # The registers answered with a finite value outside the
                # plausibility window and the active-mode register did not
                # confirm configuration; keep the legacy conservative
                # behavior of treating a responding, non-sentinel flow
                # register as an active slot. NaN and Inf are not values:
                # such a slot carried no measurement and stays inactive.
                active_circuits.append(HEATING_CIRCUIT_LETTERS[i])
            # All seven slots A-G are probed; do not early-break. Installed
            # circuits can be non-contiguous (e.g. only A and D configured with
            # B/C unconfigured), so stopping after two sentinel slots would
            # miss a real circuit further along the address range.

        zone_modules = 0
        missing_zone_slots = 0
        for zm in range(MAX_ZONE_MODULES):
            addr = _DETECT_ZONE_MODULE_BASE + zm * _DETECT_ZONE_MODULE_STEP
            regs = await self._probe_model_register(addr, 1)
            if regs is not None and len(regs) == 1:
                zone_modules = zm + 1
                missing_zone_slots = 0
            else:
                missing_zone_slots += 1
            if missing_zone_slots >= _DETECT_EMPTY_SLOT_STOP_THRESHOLD:
                break

        # A solar/ISC register that responds at all is treated as present, even
        # if the FLOAT value cannot be decoded (some firmwares return sentinel
        # patterns).
        solar_regs = await self._probe_model_register(1850, 2)
        has_solar = self._probe_float_value(solar_regs) is not None or (
            solar_regs is not None and len(solar_regs) == 2
        )

        isc_regs = await self._probe_model_register(1870, 2)
        has_isc = self._probe_float_value(isc_regs) is not None or (
            isc_regs is not None and len(isc_regs) == 2
        )

        pv_regs = await self._probe_model_register(74, 2)
        has_pv = pv_regs is not None and len(pv_regs) == 2

        has_cascade = False
        cascade_regs = await self._probe_model_register(1147, 1)
        if cascade_regs is not None and len(cascade_regs) == 1:
            # Register 1147 only exists on cascade-capable controllers. A value
            # of 0 can simply mean "cascade present but not active right now".
            # Controllers without cascade support can still answer the probe
            # with the UCHAR unavailable sentinel 255 (raw word 0xFFFF).
            has_cascade = (cascade_regs[0] & 0xFF) != 255

        features: set[str] = set()
        if active_circuits:
            features.add(FEATURE_HEATING_CIRCUITS)
        if zone_modules > 0:
            features.add(FEATURE_ZONE_MODULES)
        if has_solar:
            features.add(FEATURE_SOLAR)
        if has_isc:
            features.add(FEATURE_ISC)
        if has_pv:
            features.add(FEATURE_PV)
        if has_cascade:
            features.add(FEATURE_CASCADE)

        # Determine model name
        # Prefer Navigator 10 when we see strong indicators (newer registers present).
        # Address 1072 (heat_sink_flow_rate) is NOT a reliable Navigator 10 signal:
        # it is also present on some Navigator 2.0 controllers (e.g. IDM Terra SWM
        # with software 20.23-245) and would misclassify them as Navigator 10.
        # Address 4108 (power_limit_hp) is a much safer differentiator because it
        # belongs to the Navigator-10-only power-limitation register block.
        #
        # BUT: some Navigator 2.0 controllers (notably the IDM Terra SWM) respond
        # to address 4108 with a sentinel value (-1.0 / 0xFFFF or 0.0) instead of
        # rejecting it with Modbus exception code 2. A mere "the register
        # answered" check therefore misclassifies them as Navigator 10 and then
        # breaks setup because the Navigator-10-only register block (4001+) is
        # polled next and correctly rejected. To stay robust, treat 4108 as a
        # Navigator 10 indicator only when it returns a plausible, configured
        # power-limit value (positive, finite, within a realistic kW range).
        has_navigator_10_indicators = False
        pl_regs: list[int] | None = None
        try:
            pl_regs = await self._probe_model_register(4108, 2)
        except (IdmModbusError, OSError):
            pl_regs = None

        if pl_regs is not None:
            pl_value = self._probe_float_value(pl_regs, min_val=0.1, max_val=200.0)
            if pl_value is not None:
                has_navigator_10_indicators = True

        if not has_navigator_10_indicators:
            # Address 4108 was missing or returned sentinel/0.0 (-1.0). Probe address 4001
            # (booster_fault) to distinguish real Navigator 10 controllers (which expose the
            # booster block) from Navigator 2.0 controllers (which reject 4001 with Modbus
            # Exception 2). However, a "booster not configured" answer (low byte == 255, the
            # register's declared sentinel) is family-neutral: some Navigator 2.0 firmwares
            # answer Navigator-10-only registers with a sentinel instead of rejecting them
            # (the same Terra SWM behavior seen at 4108). Count only a non-sentinel value as
            # a genuine Navigator 10 indicator, consistent with the 4108 plausibility check.
            try:
                booster_regs = await self._probe_model_register(4001, 1)
                if (
                    booster_regs is not None
                    and len(booster_regs) == 1
                    and (booster_regs[0] & 0xFF) != _DETECT_BOOSTER_FAULT_UNAVAILABLE
                ):
                    has_navigator_10_indicators = True
            except (IdmModbusError, OSError):
                pass

        if not has_navigator_10_indicators:
            # Tertiary signal: the Navigator-10-only power-measurement registers
            # 4122 (power_consumption_hp) and 4126 (thermal_power_flow_sensor).
            # A genuine Navigator 10 exposes both even in standby (they read 0.0)
            # and even when no booster is configured (4001 = 255) and the power
            # limit is inactive (4108 sentinel/~0.0). Navigator 2.0 controllers,
            # including the IDM Terra SWM, reject these addresses with Modbus
            # Exception 2 (they belong to the Navigator-10-only 4001+ block), so
            # BOTH responding is a strong family-specific Navigator 10 signal
            # that cannot be produced by a Navigator 2.0. This closes the
            # real-world gap where a standby Navigator 10 without a booster was
            # misclassified as Navigator 2.0 (#170 live case).
            nav10_block_present = True
            for nav10_addr in (4122, 4126):
                try:
                    nav10_regs = await self._probe_model_register(nav10_addr, 2)
                except (IdmModbusError, OSError):
                    nav10_regs = None
                if nav10_regs is None or len(nav10_regs) != 2:
                    nav10_block_present = False
                    break
            if nav10_block_present:
                has_navigator_10_indicators = True

        is_navigator_17 = False
        power_meter_register_type: RegisterType | None = None
        if self._probe_rejected_illegal_address(_DETECT_HC_FLOW_BASE) is True:
            # Every shared-family controller (2.0/10/Pro) implements the
            # heating-circuit block; an Illegal Data Address rejection at its
            # base means this is the separate 1.x protocol family. Confirm
            # with the full signature before committing, because the shared
            # family's active-mode probes (1498+) can overlap the 1.x status
            # block (1500+) and would otherwise fake heating circuits.
            is_navigator_17 = await self._matches_navigator_17_signature()

        if is_navigator_17:
            model_name = MODEL_NAVIGATOR_17
            # The 1.x family exposes none of the probed shared-family
            # capabilities; anything apparent came from overlapping probe
            # addresses and must not leak into the model info. The PV probe
            # (74) is the exception: a response there means the post-2016 PV
            # supplement is present and its registers join the 1.7 map.
            active_circuits = []
            zone_modules = 0
            has_solar = False
            has_isc = False
            has_cascade = False
            features = {FEATURE_PV} if has_pv else set()
            power_meter_register_type = await self._detect_navigator_17_power_meter(has_pv=has_pv)
        elif has_navigator_10_indicators or zone_modules > 0:
            # Navigator 10 is the current generation; also report Pro-like capabilities
            model_name = MODEL_NAVIGATOR_10 if has_navigator_10_indicators else MODEL_NAVIGATOR_PRO
        elif active_circuits:
            model_name = MODEL_NAVIGATOR_20
        else:
            model_name = MODEL_UNKNOWN

        firmware_version: float | None = None
        if read_firmware:
            fw_regs = await self._probe_model_register(4120, 2)
            val = self._probe_float_value(fw_regs)
            if val is not None:
                firmware_version = round(val, 2)

        if self._connection_suspect or self._probe_transport_failed:
            # Every probe reports a failed read as "register not implemented"
            # (``probe_register`` returns None for transport errors too), so a
            # link that failed anywhere in this run would otherwise yield a
            # confident and wrong result: fewer circuits, missing features,
            # the older model. ``_connection_suspect`` covers a failure that
            # no later read cleared; ``_probe_transport_failed`` also covers
            # a blip that later probes recovered from.
            raise IdmConnectionError(
                "Connection lost during model detection; the result would treat "
                "every unanswered probe as an unsupported register"
            )

        info = IdmModelInfo(
            model_name=model_name,
            active_heating_circuits=active_circuits,
            zone_modules=zone_modules,
            has_solar=has_solar,
            has_isc=has_isc,
            has_pv=has_pv,
            has_cascade=has_cascade,
            features=features,
            firmware_version=firmware_version,
            power_meter_register_type=power_meter_register_type,
        )
        self._model_info = info
        self._cached_register_map = None
        _LOGGER.info(
            "Detected IDM model: %s (circuits=%s, zones=%d, solar=%s, isc=%s, pv=%s, cascade=%s, firmware=%s)",
            model_name,
            active_circuits,
            zone_modules,
            has_solar,
            has_isc,
            has_pv,
            has_cascade,
            firmware_version,
        )
        return info

    @staticmethod
    def _decode_float(registers: list[int], reg: RegisterDef) -> Any:
        value = ModbusCodec.decode_float32(registers)
        if math.isnan(value) or math.isinf(value):
            _LOGGER.debug(
                "Register %s returned NaN/Inf at address %s",
                reg.name,
                reg.address,
            )
            return None
        return round(value * reg.multiplier, 2)

    @staticmethod
    def _decode_uchar(registers: list[int], reg: RegisterDef) -> Any:
        val = registers[0] & 0xFF
        return round(val * reg.multiplier, 2) if reg.multiplier != 1.0 else val

    @staticmethod
    def _decode_int8(registers: list[int], reg: RegisterDef) -> Any:
        val = ModbusCodec.decode_int8(registers[0])
        return round(val * reg.multiplier, 2) if reg.multiplier != 1.0 else val

    @staticmethod
    def _decode_int16(registers: list[int], reg: RegisterDef) -> Any:
        val = ModbusCodec.decode_int16(registers[0])
        return round(val * reg.multiplier, 2) if reg.multiplier != 1.0 else val

    @staticmethod
    def _decode_uint16(registers: list[int], reg: RegisterDef) -> Any:
        val = registers[0]
        return round(val * reg.multiplier, 2) if reg.multiplier != 1.0 else val

    @staticmethod
    def _decode_bool(registers: list[int], reg: RegisterDef) -> Any:
        return bool(registers[0] & 0x01)

    @staticmethod
    def _decode_bitflag(registers: list[int], reg: RegisterDef) -> Any:
        return registers[0] & 0xFF

    @staticmethod
    def _encode_float(value: Any, reg: RegisterDef) -> list[int]:
        float_val = float(value) / reg.multiplier
        if math.isnan(float_val) or math.isinf(float_val):
            raise ValueError(f"Cannot encode NaN/Inf for register {reg.name}")
        return ModbusCodec.encode_float32(float_val)

    @staticmethod
    def _scale_to_int(value: Any, reg: RegisterDef) -> int:
        scaled = float(value) / reg.multiplier
        if not math.isfinite(scaled):
            raise ValueError(f"Cannot encode NaN/Inf for register {reg.name}")
        return round(scaled)

    @staticmethod
    def _encode_uchar(value: Any, reg: RegisterDef) -> list[int]:
        val = IdmModbusClient._scale_to_int(value, reg)
        if not (0 <= val <= 255):
            raise ValueError(f"Value {value} out of UCHAR range for {reg.name}")
        return [val & 0xFF]

    @staticmethod
    def _encode_int8(value: Any, reg: RegisterDef) -> list[int]:
        val = IdmModbusClient._scale_to_int(value, reg)
        return [ModbusCodec.encode_int8(val) & 0xFF]

    @staticmethod
    def _encode_int16(value: Any, reg: RegisterDef) -> list[int]:
        val = IdmModbusClient._scale_to_int(value, reg)
        return [ModbusCodec.encode_int16(val) & 0xFFFF]

    @staticmethod
    def _encode_uint16(value: Any, reg: RegisterDef) -> list[int]:
        val = IdmModbusClient._scale_to_int(value, reg)
        if not (0 <= val <= 65535):
            raise ValueError(f"Value {value} out of UINT16 range for {reg.name}")
        return [val & 0xFFFF]

    @staticmethod
    def _encode_bool(value: Any, reg: RegisterDef) -> list[int]:
        return [1 if value else 0]

    @staticmethod
    def _encode_bitflag(value: Any, reg: RegisterDef) -> list[int]:
        return [int(value) & 0xFF]

    _DECODERS: ClassVar[dict[DataType, Callable[[list[int], RegisterDef], Any]]] = {
        DataType.FLOAT: _decode_float,
        DataType.UCHAR: _decode_uchar,
        DataType.INT8: _decode_int8,
        DataType.INT16: _decode_int16,
        DataType.UINT16: _decode_uint16,
        DataType.BOOL: _decode_bool,
        DataType.BITFLAG: _decode_bitflag,
    }

    _ENCODERS: ClassVar[dict[DataType, Callable[[Any, RegisterDef], list[int]]]] = {
        DataType.FLOAT: _encode_float,
        DataType.UCHAR: _encode_uchar,
        DataType.INT8: _encode_int8,
        DataType.INT16: _encode_int16,
        DataType.UINT16: _encode_uint16,
        DataType.BOOL: _encode_bool,
        DataType.BITFLAG: _encode_bitflag,
    }

    def decode_value(self, registers: list[int], reg: RegisterDef) -> Any:
        """Decode raw Modbus register values into a Python value."""
        if not registers:
            raise ValueError(f"Empty register list for {reg.name} (expected {reg.size})")
        if len(registers) < reg.size:
            raise ValueError(
                f"Not enough registers for {reg.name}: got {len(registers)}, need {reg.size}"
            )
        decoder = self._DECODERS.get(reg.datatype)
        if decoder is None:
            raise ValueError(f"Unsupported datatype for decoding: {reg.datatype}")
        return decoder(registers, reg)

    def encode_value(self, value: Any, reg: RegisterDef) -> list[int]:
        """Encode a Python value into raw Modbus register values."""
        encoder = self._ENCODERS.get(reg.datatype)
        if encoder is None:
            raise ValueError(f"Unsupported datatype for encoding: {reg.datatype}")
        return encoder(value, reg)

    async def read_register(self, reg: RegisterDef) -> Any:
        """Read a single register, auto-connecting if needed.

        Permanently failed registers are skipped immediately to avoid repeated
        futile network requests. Consumers can reset the failure state with
        ``reset_failed_registers()``.
        """
        if reg.write_only:
            raise ValueError(f"Register '{reg.name}' is write-only")
        if reg.name in self._permanently_failed_registers:
            raise ValueError(
                f"Register '{reg.name}' is permanently failed; "
                f"call reset_failed_registers() to retry"
            )
        await self._ensure_connected()
        registers = await self._read_registers(reg.address, reg.size, reg.register_type)
        return self.decode_value(registers, reg)

    async def write_register(
        self,
        reg: RegisterDef,
        value: Any,
        *,
        allow_custom_register: bool = False,
        allow_sentinel: bool = False,
    ) -> None:
        """Write a single register after validation, auto-connecting if needed.

        ``allow_custom_register`` skips only detected-model map membership for
        an explicitly constructed register. Datatype, numeric and write
        metadata validation still apply. Consumers must expose this only behind
        an explicit advanced-user risk acknowledgement.

        ``allow_sentinel`` lets the register's own declared ``sentinel_values``
        pass the min/max range check, and nothing else: the sentinel of a
        writable input is the device's documented "unused / not configured"
        state, which lies outside the range of valid values. Every other
        check still applies. Consumers pass it only for a deliberate return
        of an input to that state; normal value writes must never enable it.
        """
        # dry_run=False labels the internal safety plan honestly: a real write
        # follows below, even though the plan itself is never returned.
        plan = self.simulate_write(
            reg,
            value,
            dry_run=False,
            allow_custom_register=allow_custom_register,
            allow_sentinel=allow_sentinel,
        )
        await self._send_write(reg, plan)

    async def read_value(self, key: str) -> Any:
        """Read one register by registry key/name."""
        reg = self._get_register_by_key(key)
        return await self.read_register(reg)

    async def set_value(self, key: str, value: Any, *, dry_run: bool = False) -> WriteSafetyResult:
        """Safely write one register by key/name, optionally as dry run."""
        reg = self._get_register_by_key(key)
        plan = self.simulate_write(reg, value, dry_run=dry_run)
        if not dry_run:
            await self._send_write(reg, plan)
        return plan

    async def _send_write(self, register: RegisterDef, plan: WriteSafetyResult) -> None:
        """Send a validated write plan and record its success.

        An EEPROM-sensitive register occupies its throttle slot before the
        first await, so a second concurrent write to the same register is
        refused by validation instead of reaching the device as well. The slot
        is given back when the write fails or is cancelled: a write that did
        not happen must not start the cooldown window.
        """
        reservation = self._reserve_eeprom_write(register)
        try:
            await self._ensure_connected()
            if register.register_type is RegisterType.COIL:
                await self._write_coil(register.address, bool(plan.encoded_registers[0]))
            else:
                await self._write_registers(register.address, list(plan.encoded_registers))
        except BaseException:
            self._release_eeprom_write(reservation)
            raise
        self._record_successful_write(register)

    def _reserve_eeprom_write(self, reg: RegisterDef) -> _EepromWriteReservation | None:
        """Occupy ``reg``'s EEPROM throttle slot, or return None for other write classes."""
        if reg.write_class is not WriteClass.EEPROM:
            return None
        reservation = _EepromWriteReservation(register_name=reg.name)
        self._eeprom_writes_in_flight[reg.name] = reservation
        return reservation

    def _release_eeprom_write(self, reservation: _EepromWriteReservation | None) -> None:
        """Give a reserved EEPROM throttle slot back after a failed or cancelled write.

        Only the write that holds the slot may release it: a throttle reset
        and a newer write started in between own the slot by then.
        """
        if reservation is None:
            return
        if self._eeprom_writes_in_flight.get(reservation.register_name) is not reservation:
            return
        del self._eeprom_writes_in_flight[reservation.register_name]

    def simulate_write(
        self,
        reg: RegisterDef | str,
        value: Any,
        *,
        dry_run: bool = True,
        allow_custom_register: bool = False,
        allow_sentinel: bool = False,
    ) -> WriteSafetyResult:
        """Validate and encode a write without necessarily sending it.

        ``allow_custom_register`` and ``allow_sentinel`` mean what
        :meth:`write_register` documents for them.
        """
        register = self._get_register_by_key(reg) if isinstance(reg, str) else reg
        if not register.writable:
            raise ValueError(f"Register '{register.name}' is read-only")
        self._validate_write_allowed(
            register,
            value,
            validate_model=not allow_custom_register,
            allow_sentinel=allow_sentinel,
        )
        encoded = tuple(self.encode_value(value, register))
        return WriteSafetyResult(register, value, encoded, dry_run=dry_run)

    def get_diagnostics(self) -> IdmClientDiagnostics:
        """Return a sanitized Modbus diagnostics snapshot."""
        firmware = None
        if self._model_info and self._model_info.firmware_version is not None:
            firmware = str(self._model_info.firmware_version)
        return IdmClientDiagnostics(
            navigator_type=self.model_name,
            modbus_connected=self.is_connected,
            firmware=firmware,
            last_error=self._last_error_context.message if self._last_error_context else None,
            permanently_failed_registers=tuple(sorted(self._permanently_failed_registers)),
            batch_unsafe_registers=tuple(sorted(self._batch_unsafe_registers)),
            connection_suspect=self._connection_suspect,
        )

    def _get_register_by_key(self, key: str) -> RegisterDef:
        if self._model_info is not None and self._cached_register_map is not None:
            reg = self._cached_register_map.get(key)
            if reg is not None:
                return reg

        from .registers import get_register

        try:
            return get_register(key, model_info=self._model_info)
        except ValueError as exc:
            raise KeyError(f"Unknown IDM register key: {key}") from exc

    def _validate_write_allowed(
        self,
        reg: RegisterDef,
        value: Any,
        *,
        validate_model: bool = True,
        allow_sentinel: bool = False,
    ) -> None:
        if validate_model:
            self._validate_model_availability(reg)

        numeric_value: float | None = None
        if reg.datatype is DataType.BOOL:
            if not isinstance(value, bool) and not (isinstance(value, int) and value in (0, 1)):
                raise ValueError(
                    f"Value {value!r} for '{reg.name}' must be a boolean or integer 0/1"
                )
        else:
            if isinstance(value, bool):
                raise ValueError(f"Boolean value is not valid for numeric register '{reg.name}'")
            try:
                numeric_value = float(value)
            except (TypeError, ValueError, OverflowError) as exc:
                raise ValueError(f"Value {value!r} for '{reg.name}' is not numeric") from exc
            if not math.isfinite(numeric_value):
                raise ValueError(f"Value {value!r} for '{reg.name}' must be finite")

            if (
                reg.datatype in _INTEGER_DATATYPES
                and reg.multiplier == 1.0
                and not numeric_value.is_integer()
            ):
                raise ValueError(f"Value {value!r} for '{reg.name}' must be an integer")

        comparable_value = numeric_value if numeric_value is not None else int(value)
        if reg.exclude_from_write and comparable_value in reg.exclude_from_write:
            raise ValueError(
                f"Value {value} for '{reg.name}' is not writable (excluded values: {reg.exclude_from_write})"
            )

        # Only the register's own declaration counts. The datatype default
        # behind ``effective_sentinel_values`` is a read-side classification
        # and never makes a value writable.
        if allow_sentinel and comparable_value in reg.sentinel_values:
            return self._validate_write_class(reg)

        sentinel_hint = (
            "; it is the register's declared sentinel and passes only with allow_sentinel=True"
            if comparable_value in reg.sentinel_values
            else ""
        )
        if reg.min_val is not None and comparable_value < reg.min_val:
            raise ValueError(
                f"Value {value} for '{reg.name}' is below minimum {reg.min_val}{sentinel_hint}"
            )
        if reg.max_val is not None and comparable_value > reg.max_val:
            raise ValueError(
                f"Value {value} for '{reg.name}' exceeds maximum {reg.max_val}{sentinel_hint}"
            )

        if reg.enum_options is not None:
            enum_value = int(comparable_value)
            if enum_value not in reg.enum_options:
                raise ValueError(
                    f"Value {value!r} for '{reg.name}' is not a supported option "
                    f"({sorted(reg.enum_options)})"
                )

        self._validate_write_class(reg)

    def _validate_write_class(self, reg: RegisterDef) -> None:
        """Apply the EEPROM write pacing that follows the value checks."""
        if reg.write_class is WriteClass.EEPROM:
            if reg.name in self._eeprom_writes_in_flight:
                raise ValueError(
                    f"EEPROM-sensitive register '{reg.name}' already has a write in progress"
                )
            now = self._time()
            last_write = self._last_eeprom_writes.get(reg.name)
            if last_write is not None:
                elapsed = now - last_write
                if elapsed < self._eeprom_write_interval:
                    remaining = self._eeprom_write_interval - elapsed
                    raise ValueError(
                        f"EEPROM-sensitive register '{reg.name}' was written too recently "
                        f"(try again in {remaining:.1f}s)"
                    )

    def _validate_model_availability(self, reg: RegisterDef) -> None:
        if self._model_info is None:
            return

        if self._cached_register_map is None:
            from .registers import build_register_map

            self._cached_register_map = build_register_map(model_info=self._model_info)

        available = self._cached_register_map.get(reg.name)
        if available is None or available.address != reg.address:
            raise ValueError(
                f"Register '{reg.name}' is not available for detected model {self._model_info.model_name}"
            )
        if not available.matches_request_shape(reg):
            # Same name and address, but a different datatype or register
            # type is a different request: another function code or count, or
            # another decoding of the same words. The documented overlap at
            # 1392 (FLOAT humidity) and 1393 (UCHAR heating-circuit mode)
            # shows why that must not pass as the model's data point.
            raise ValueError(
                f"Register '{reg.name}' differs from the detected model's definition: "
                f"{self._model_info.model_name} has {available.datatype.value} at "
                f"{available.register_type.value} address {available.address}, got "
                f"{reg.datatype.value} at {reg.register_type.value} address {reg.address}"
            )

    def _record_successful_write(self, reg: RegisterDef) -> None:
        if reg.write_class is WriteClass.EEPROM:
            self._eeprom_writes_in_flight.pop(reg.name, None)
            self._last_eeprom_writes[reg.name] = self._time()
        if reg.write_class is WriteClass.CYCLIC:
            ttl = reg.cyclic_write_ttl or DEFAULT_CYCLIC_WRITE_TTL
            self._cyclic_write_deadlines[reg.name] = self._time() + ttl

    def reset_write_throttle(self, reg: RegisterDef | None = None) -> None:
        if reg is None:
            self._last_eeprom_writes.clear()
        else:
            self._last_eeprom_writes.pop(reg.name, None)

    def get_active_cyclic_writes(self) -> dict[str, float]:
        now = self._time()
        return {
            name: deadline
            for name, deadline in self._cyclic_write_deadlines.items()
            if deadline > now
        }

    def get_expired_cyclic_writes(self) -> set[str]:
        now = self._time()
        return {name for name, deadline in self._cyclic_write_deadlines.items() if deadline <= now}

    def reset_cyclic_write_state(self, reg: RegisterDef | None = None) -> None:
        if reg is None:
            self._cyclic_write_deadlines.clear()
        else:
            self._cyclic_write_deadlines.pop(reg.name, None)

    async def read_batch(self, register_list: list[RegisterDef]) -> dict[str, Any]:
        """Read multiple registers efficiently using grouped batch reads."""
        if not register_list:
            return {}

        batch_regs: list[RegisterDef] = []
        individual_regs: list[RegisterDef] = []
        for reg in register_list:
            if reg.name in self._permanently_failed_registers or reg.write_only:
                continue
            if reg.name in self._batch_unsafe_registers:
                individual_regs.append(reg)
            else:
                batch_regs.append(reg)

        if not batch_regs and not individual_regs:
            return {}

        await self._ensure_connected()

        groups = self._group_registers(batch_regs) if batch_regs else []
        results: dict[str, Any] = {}
        for group in groups:
            group_res = await self._read_group(group, group[0].register_type)
            results.update(group_res)

        # Once a batch response has violated a register's declared metadata,
        # keep that register out of batches for this client session. This
        # turns a detected controller/firmware quirk into a one-time recovery
        # cost instead of accepting the same risk on every poll.
        for reg in individual_regs:
            results.update(await self._read_individual_fallback([reg], reg.register_type))

        return results

    def _group_registers(
        self,
        regs: list[RegisterDef],
    ) -> list[list[RegisterDef]]:
        """Sort and group registers into contiguous chunks for batch reads.

        Registers are grouped by type (input/holding) and then merged into
        contiguous chunks only when their address ranges touch without
        overlapping. The official IDM map contains logical data points whose
        ranges overlap at block boundaries; those must be separate requests
        so each data point is read with its documented start address and size.
        """
        sorted_regs = sorted(regs, key=lambda r: (r.register_type.value, r.address))
        groups: list[list[RegisterDef]] = []
        current_group: list[RegisterDef] = [sorted_regs[0]]

        for reg in sorted_regs[1:]:
            first = current_group[0]
            last = current_group[-1]

            # Start a new group when the register type changes.
            if reg.register_type != first.register_type:
                groups.append(current_group)
                current_group = [reg]
                continue

            expected_next = last.address + last.size
            if (
                reg.address == expected_next
                and (reg.address + reg.size - first.address) <= self._max_group_size
            ):
                current_group.append(reg)
            else:
                groups.append(current_group)
                current_group = [reg]

        groups.append(current_group)
        return groups

    async def _read_group(
        self,
        group: list[RegisterDef],
        reg_type: RegisterType = RegisterType.INPUT,
    ) -> dict[str, Any]:
        """Read a group of registers in one batch, falling back to individual reads."""
        start = group[0].address
        end = group[-1].address + group[-1].size
        count = end - start

        try:
            registers = await self._read_registers(start, count, reg_type)
        except _TRANSPORT_ERRORS:
            _LOGGER.debug("Transport failed while reading group at address %d", start)
            raise
        except IdmDeviceError as err:
            if _is_transient_device_error(err):
                # The answer concerns the endpoint, not one register. Reading
                # every register of the group on its own would only repeat it
                # and count it against each of them.
                _LOGGER.debug(
                    "Group read at address %d was answered with a transient exception (%s); "
                    "not falling back to individual reads",
                    start,
                    err,
                )
                raise
            _LOGGER.debug(
                "Group read at address %d failed: %s. Falling back to individual reads.",
                start,
                err,
            )
            return await self._read_individual_fallback(group, reg_type)

        data: dict[str, Any] = {}
        suspect_regs: list[RegisterDef] = []
        for reg in group:
            offset = reg.address - start
            try:
                reg_slice = registers[offset : offset + reg.size]
                if len(reg_slice) < reg.size:
                    _LOGGER.warning(
                        "Incomplete data for register %s (address %d)",
                        reg.name,
                        reg.address,
                    )
                    continue
                value = self.decode_value(reg_slice, reg)
                reason = self._suspect_reason(reg, value)
                if reason is not None:
                    suspect_regs.append(reg)
                    self._record_outcome(
                        reg, status="suspect", value=value, raw_words=reg_slice, reason=reason
                    )
                else:
                    data[reg.name] = value
                    self._invalid_value_warned.discard(reg.name)
                    self._record_outcome(reg, status="ok", value=value, raw_words=reg_slice)
            except (ValueError, IndexError, struct.error) as err:
                _LOGGER.debug(
                    "Failed to decode register %s (address %d): %s",
                    reg.name,
                    reg.address,
                    err,
                )
                self._record_outcome(reg, status="decode_error", reason="decode_error")

        # Some IDM controllers return inconsistent data for certain registers
        # when read as part of a large contiguous batch, even though individual
        # reads return correct values. Re-read any register whose decoded value
        # falls outside its declared valid range to recover the real value.
        if suspect_regs:
            self._batch_unsafe_registers.update(reg.name for reg in suspect_regs)
            _LOGGER.debug(
                "Batch read at address %d returned %d suspect value(s); "
                "quarantining and re-reading individually: %s",
                start,
                len(suspect_regs),
                [r.name for r in suspect_regs],
            )
            re_read = await self._read_individual_fallback(suspect_regs, reg_type)
            data.update(re_read)
        return data

    @staticmethod
    def _is_value_suspect(reg: RegisterDef, value: Any) -> bool:
        """Return True if a decoded value is outside the register's valid range.

        Used after batch reads to detect registers where the controller
        returned corrupt data in a large contiguous read. Registers without
        ``enum_options`` or ``min_val``/``max_val`` are never flagged.
        """
        return IdmModbusClient._suspect_reason(reg, value) is not None

    @staticmethod
    def _describe_expected_range(reg: RegisterDef) -> str:
        """Render the documented valid range of ``reg`` for log messages."""
        if reg.enum_options is not None:
            return "one of the documented options"
        if reg.min_val is not None and reg.max_val is not None:
            return f"{reg.min_val:g}..{reg.max_val:g}"
        if reg.min_val is not None:
            return f">= {reg.min_val:g}"
        if reg.max_val is not None:
            return f"<= {reg.max_val:g}"
        return "a valid value"

    @staticmethod
    def _suspect_reason(reg: RegisterDef, value: Any) -> str | None:
        """Return why ``value`` violates ``reg``'s documented range, if it does.

        Same rules as :meth:`_is_value_suspect`, but reports the concrete
        reason (``below_min``/``above_max``/``not_in_enum``) so read
        diagnostics can explain a rejection instead of only noting it.
        """
        if value is None or isinstance(value, bool):
            return None
        if value in reg.sentinel_values:
            return None
        if reg.enum_options is not None:
            if value not in reg.enum_options:
                return "not_in_enum"
            return None
        if reg.min_val is not None and isinstance(value, (int, float)) and value < reg.min_val:
            return "below_min"
        if reg.max_val is not None and isinstance(value, (int, float)) and value > reg.max_val:
            return "above_max"
        return None

    def _record_outcome(
        self,
        reg: RegisterDef,
        *,
        status: str,
        value: Any = None,
        raw_words: Sequence[int] = (),
        reason: str | None = None,
    ) -> None:
        """Store the last read outcome for one register (bounded: one slot per name)."""
        self._register_outcomes[reg.name] = {
            "address": reg.address,
            "status": status,
            "value": value,
            "raw_words": tuple(int(word) for word in raw_words),
            "reason": reason,
        }

    async def _read_individual_fallback(
        self,
        group: list[RegisterDef],
        reg_type: RegisterType = RegisterType.INPUT,
    ) -> dict[str, Any]:
        """Read registers one by one and track failures."""
        data: dict[str, Any] = {}
        for reg in group:
            try:
                registers = await self._read_registers(reg.address, reg.size, reg_type)
                value = self.decode_value(registers, reg)
                reason = self._suspect_reason(reg, value)
                if reason is not None:
                    if reg.name in self._invalid_value_warned:
                        _LOGGER.debug(
                            "Register %s (address %d) still returns an invalid value "
                            "(%r, %s); omitted from this update (already warned)",
                            reg.name,
                            reg.address,
                            value,
                            reason,
                        )
                    else:
                        self._invalid_value_warned.add(reg.name)
                        _LOGGER.warning(
                            "Register %s (address %d) returned an invalid value during "
                            "individual validation (%r, %s; expected %s); omitting it "
                            "from this update. Repeat occurrences are logged at debug "
                            "level until the register reads valid again",
                            reg.name,
                            reg.address,
                            value,
                            reason,
                            self._describe_expected_range(reg),
                        )
                    self._record_outcome(
                        reg, status="suspect", value=value, raw_words=registers, reason=reason
                    )
                    continue
                data[reg.name] = value
                self._register_failures.pop(reg.name, None)
                self._invalid_value_warned.discard(reg.name)
                self._record_outcome(reg, status="ok", value=value, raw_words=registers)
            except _TRANSPORT_ERRORS:
                _LOGGER.debug(
                    "Transport failed during individual read of %s (address %d)",
                    reg.name,
                    reg.address,
                )
                raise
            except IllegalAddressError:
                # The register is not implemented on this device. Mark it as
                # permanently failed immediately (no need to wait for the
                # threshold of 3 transient failures) so it is skipped on the
                # next read_batch call. Log at debug only: this is an expected
                # condition when optional register blocks are probed.
                self._permanently_failed_registers.add(reg.name)
                self._unsupported_registers.add(reg.name)
                self._record_outcome(reg, status="unsupported", reason="illegal_address")
                _LOGGER.debug(
                    "Register %s (address %d) is not implemented on this device "
                    "(Illegal Data Address); skipping it on future reads",
                    reg.name,
                    reg.address,
                )
            except IdmDeviceError as err:
                if _is_transient_device_error(err):
                    # Nothing in this answer is specific to the register, so it
                    # must not count against it: fail the read instead.
                    _LOGGER.debug(
                        "Individual read of %s (address %d) was answered with a transient "
                        "exception (%s); aborting the fallback",
                        reg.name,
                        reg.address,
                        err,
                    )
                    raise
                failures = self._register_failures.get(reg.name, 0) + 1
                self._register_failures[reg.name] = failures
                self._record_outcome(reg, status="device_error", reason="device_error")
                if failures >= _PERMANENT_FAILURE_THRESHOLD:
                    self._permanently_failed_registers.add(reg.name)

                    # Some registers (e.g. firmware_version on certain Navigator 10 firmwares)
                    # are expected to be missing or unreliable. Log at debug level for those.
                    if "firmware" in reg.name.lower():
                        _LOGGER.debug(
                            "Register %s (address %d) is not available on this device. "
                            "Marking as permanently failed (this is normal on some firmware versions).",
                            reg.name,
                            reg.address,
                        )
                    else:
                        _LOGGER.warning(
                            "Register %s (address %d) has failed %d times. Marking as permanently failed.",
                            reg.name,
                            reg.address,
                            failures,
                        )
                else:
                    _LOGGER.debug(
                        "Register %s (address %d) failed: %s (%d/%d attempts)",
                        reg.name,
                        reg.address,
                        err,
                        failures,
                        _PERMANENT_FAILURE_THRESHOLD,
                    )
            except (ValueError, IndexError, struct.error) as err:
                if reg.name in self._invalid_value_warned:
                    _LOGGER.debug(
                        "Decoding still fails for register %s (address %d): %s (already warned)",
                        reg.name,
                        reg.address,
                        err,
                    )
                else:
                    self._invalid_value_warned.add(reg.name)
                    _LOGGER.warning(
                        "Decoding failed for register %s (address %d): %s. "
                        "Repeat occurrences are logged at debug level",
                        reg.name,
                        reg.address,
                        err,
                    )
                self._record_outcome(reg, status="decode_error", reason="decode_error")
        return data

    def reset_failed_registers(self) -> None:
        """Clear failure tracking and unsupported-register state so reads are retried."""
        self._permanently_failed_registers.clear()
        self._unsupported_registers.clear()
        self._register_failures.clear()
        self._register_outcomes.clear()
        self._invalid_value_warned.clear()
        _LOGGER.info("Permanently failed registers have been reset")

    def get_unsupported_registers(self) -> tuple[str, ...]:
        """Return register names the device rejected as not implemented.

        These are registers that responded with Modbus ``Illegal Data Address``
        (exception code 2) during a :meth:`read_batch` or individual read.
        The set grows monotonically within a client's lifetime and is cleared
        by :meth:`reset_failed_registers`.

        Consumers (e.g. the Home Assistant integration coordinator) can merge
        this into their own skip-list so unsupported addresses are not
        re-attempted on every poll, which keeps the log quiet and avoids
        needless Modbus traffic.
        """
        return tuple(sorted(self._unsupported_registers))

    def get_batch_unsafe_registers(self) -> tuple[str, ...]:
        """Return registers quarantined from grouped reads for this session.

        A register enters this set when a grouped response violates its enum
        or numeric range metadata. It remains readable, but subsequent
        :meth:`read_batch` calls fetch it individually.
        """
        return tuple(sorted(self._batch_unsafe_registers))

    def get_register_outcomes(self) -> dict[str, dict[str, Any]]:
        """Return the last read outcome per register name, for diagnostics.

        Each record is a plain JSON-friendly dict with the register
        ``address``, a ``status`` (``ok`` | ``suspect`` | ``unsupported`` |
        ``device_error`` | ``decode_error``), the last decoded ``value`` —
        kept even when it was rejected as outside the documented range —
        the raw 16-bit ``raw_words`` as last seen on the wire, and the
        ``reason`` for a rejection (``below_min`` | ``above_max`` |
        ``not_in_enum`` | ``illegal_address`` | ``device_error`` |
        ``decode_error``). Registers never read in this session (including
        write-only ones) have no entry. One slot per register name is kept
        and overwritten on every poll; :meth:`reset_failed_registers` clears
        the records along with the failure tracking.

        The point of keeping rejected values and raw words is field
        debugging: a register documented as UINT16 that actually carries the
        low word of a 32-bit float shows up here as a constant ``0`` with a
        suspicious neighbour instead of vanishing silently.
        """
        return {name: dict(record) for name, record in sorted(self._register_outcomes.items())}

    def mark_batch_unsafe(self, *registers: RegisterDef | str) -> None:
        """Quarantine registers from grouped reads for this client session.

        Consumers can use this when device-specific validation proves that a
        plausible grouped value is wrong even though it remains inside the
        register's declared enum or numeric range.
        """
        self._batch_unsafe_registers.update(
            register.name if isinstance(register, RegisterDef) else register
            for register in registers
        )
