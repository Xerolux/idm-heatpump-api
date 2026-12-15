"""Public raw Modbus transport contract plus the default Pymodbus adapter.

The :class:`IdmModbusTransport` protocol is the stable 1.0 boundary between the
device-agnostic IDM library logic (register maps, codecs, batching, retry,
quarantine, model detection, write safety) and the concrete byte transport
used to talk to a heat pump.

Two implementations ship in-tree:

* :class:`_PymodbusTransport` -- the default, backward-compatible path that
  keeps direct Pymodbus TCP behaviour identical to pre-1.0 releases. Selected
  automatically when ``IdmModbusClient(..., transport=None)`` (the default).
* Any caller-supplied object satisfying :class:`IdmModbusTransport`, injected
  via ``IdmModbusClient(..., transport=custom)``. This is how the Home
  Assistant integration routes raw I/O through ``modbus-connection``/``tmodbus``
  without subclassing the client and overriding private hooks.

Coil access (Modbus FC01/FC05, needed for the Navigator 1.x coil block from
address 3000) is an *optional* extension: :class:`IdmCoilTransportExtension`.
It is deliberately not part of :class:`IdmModbusTransport` so that injected
transports written against the 1.0 boundary keep satisfying the base protocol
and keep passing the client's ``isinstance`` validation. The client detects
the extension at call time and raises an actionable error when a coil register
is touched through a transport that does not implement it.

The transport owns **only** connection lifecycle and raw register words. It
must surface device-side Modbus exception code 2 (Illegal Data Address) by
raising :class:`IllegalAddressError` so the library retry loop can short-
circuit it as a permanent condition for the affected address. All other
device-side failures should be raised as :class:`IdmDeviceError`
(the device refused), :class:`IdmConnectionError` (link down),
:class:`IdmTransportError` (no usable answer), :class:`OSError` or
:class:`TimeoutError`; transient codes 5/6/10/11 belong to the retry-in-place
path and must never be classified as an unsupported individual register.

Since 2.0.0 the library exception hierarchy is independent from pymodbus.
Caller-supplied transports must raise the library types above; the built-in
pymodbus adapter translates backend failures at this boundary (see issue #85).
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any, Protocol, runtime_checkable

from .exceptions import (
    IdmConnectionError,
    IdmDeviceError,
    IdmModbusError,
    IdmTransportError,
    IllegalAddressError,
)

if TYPE_CHECKING:  # pragma: no cover - typing only, never imported at runtime
    from pymodbus.client import AsyncModbusTcpClient

__all__ = [
    "IdmCoilTransportExtension",
    "IdmModbusTransport",
    "check_coil_response",
    "check_transport_response",
    "create_pymodbus_transport",
    "quiet_pymodbus_logging",
    "resolve_slave_param",
]


def _require_pymodbus() -> Any:
    """Return ``AsyncModbusTcpClient``, or explain how to get it.

    pymodbus is an optional extra since 2.0.0: a consumer that injects its own
    transport must not have to install a Modbus stack it never calls (#85).
    """
    try:
        from pymodbus.client import AsyncModbusTcpClient
    except ImportError as err:  # pragma: no cover - depends on the install extras
        raise ImportError(
            "The built-in Modbus TCP transport requires pymodbus, which is an "
            "optional extra since idm-heatpump-api 2.0.0. Install it with "
            "'pip install idm-heatpump-api[pymodbus]', or pass your own "
            "transport= to IdmModbusClient."
        ) from err
    return AsyncModbusTcpClient


_LOGGER = logging.getLogger(__name__)

# Pymodbus reconnect tuning, kept identical to the pre-1.0 client behaviour so
# the default transport is observably unchanged for existing consumers.
_PMODBUS_RECONNECT_DELAY = 0.5
_PMODBUS_RECONNECT_DELAY_MAX = 10.0


@runtime_checkable
class IdmModbusTransport(Protocol):
    """Neutral raw Modbus TCP transport contract.

    Implementations are responsible for a single logical socket connection to
    one Modbus TCP endpoint (host:port, unit/slave id). The library serialises
    access via its own ``asyncio.Lock`` and drives the retry loop, batching,
    model detection and write safety above this layer, so transports must not
    stack their own retries or re-acquire the library lock.

    Required coroutine semantics:

    * :meth:`connect` opens the socket; it must raise :class:`IdmConnectionError`
      on failure rather than returning a truthy/falsy value.
    * :meth:`close` releases the socket and any background tasks; idempotent.
    * :attr:`connected` reflects the live socket state.

    Optional attribute (since 2.15.0) for transports that do not own their
    socket: ``connects_lazily = True`` declares that :meth:`connect` only
    acquires a *claim* on a shared link and that the link itself is
    established by the backend on the first request. Such a transport may
    report ``connected == False`` right after a successful :meth:`connect`;
    the client then skips its connected-gate and lets the request open the
    link. Transports without the attribute keep the pre-2.15 behaviour
    unchanged: the client refuses to send while ``connected`` is False.

    The three register methods return raw 16-bit register words and must map
    device-side exception responses through :func:`check_transport_response`
    (or raise the equivalent exceptions directly). Incomplete responses
    (fewer registers than requested) must raise :class:`IdmTransportError`.

    A shared-hold transport (``connects_lazily``) must keep :meth:`close`
    side-effect free for the other holders: releasing its claim may not tear
    down a link that other consumers still use.
    """

    __slots__ = ()

    @property
    def connected(self) -> bool:
        """Whether the transport currently holds an open socket."""
        ...

    async def connect(self) -> None:
        """Open the connection; raise :class:`IdmConnectionError` on failure."""
        ...

    async def close(self) -> None:
        """Close the connection and release resources. Idempotent."""
        ...

    async def read_input_registers(self, *, address: int, count: int) -> list[int]:
        """Read ``count`` input registers (FC04) starting at ``address``."""
        ...

    async def read_holding_registers(self, *, address: int, count: int) -> list[int]:
        """Read ``count`` holding registers (FC03) starting at ``address``."""
        ...

    async def write_registers(self, *, address: int, values: list[int]) -> None:
        """Write the 16-bit ``values`` (FC16) starting at ``address``."""
        ...


@runtime_checkable
class IdmCoilTransportExtension(Protocol):
    """Optional coil extension (FC01/FC05) for :class:`IdmModbusTransport`.

    Implemented by the built-in Pymodbus adapter and by injected transports
    that can read and write discrete coils — required for the Navigator
    1.0/1.7 coil block (``c3000`` Störung quittieren, ``c3001``–``c3003``
    Anforderung bits of ma_de_812049). Transports that predate this extension
    keep satisfying the base protocol; the client raises a clear error only
    when a coil register is actually read or written through them.

    The error mapping rules of the base protocol apply unchanged:
    exception code 2 must surface as :class:`IllegalAddressError`, any other
    device-side refusal as :class:`IdmDeviceError`. ``read_coils`` must return
    exactly ``count`` booleans; a short answer is a transport error.
    """

    __slots__ = ()

    async def read_coils(self, *, address: int, count: int) -> list[bool]:
        """Read ``count`` coils (FC01) starting at ``address``."""
        ...

    async def write_coil(self, *, address: int, value: bool) -> None:
        """Write one coil (FC05) at ``address`` to ``value``."""
        ...


def _raise_device_error_from_response(result: Any, address: int, *, operation: str) -> None:
    """Map a pymodbus-shaped ``isError()`` response onto the library hierarchy.

    Shared by :func:`check_transport_response` and
    :func:`check_coil_response`:

    * exception code 2 -> :class:`IllegalAddressError` (permanent for the
      address; the library retry loop short-circuits it).
    * any other error -> :class:`IdmDeviceError` carrying the device's
      ``exception_code`` (transient, retried in place; never treated as an
      unsupported register).
    """
    exception_code = getattr(result, "exception_code", None)
    code = int(exception_code) if isinstance(exception_code, int) else None
    if code == 2:
        raise IllegalAddressError(f"Illegal Data Address {operation} address {address}: {result}")
    raise IdmDeviceError(
        f"Modbus error {operation} address {address}: {result}",
        exception_code=code,
    )


def check_transport_response(result: Any, address: int, *, operation: str) -> list[int]:
    """Validate a pymodbus-shaped response and return its register words.

    Centralises the device-response mapping so the default Pymodbus adapter
    and any pymodbus-shaped injected transport classify responses identically.
    Error responses are mapped through
    :func:`_raise_device_error_from_response`; a non-error response yields
    its ``registers`` list (empty when absent).

    ``operation`` is one of ``"read"``/``"write"`` and only flavours the error
    message. Transports that already raise the correct exceptions directly do
    not need to call this helper.
    """
    if result.isError():
        _raise_device_error_from_response(result, address, operation=operation)
    registers_obj = getattr(result, "registers", None)
    registers = list(registers_obj) if registers_obj is not None else []
    return registers


def check_coil_response(result: Any, address: int, *, operation: str) -> list[bool]:
    """Validate a pymodbus-shaped coil response and return its bits.

    Coil twin of :func:`check_transport_response`: the same device-side error
    mapping via :func:`_raise_device_error_from_response`, but the payload is
    the response's ``bits`` list. Length validation is left to the caller — the
    client treats a short coil answer like a short register answer
    (:class:`IdmDeviceError`) so the batch fallback can isolate the address.
    """
    if result.isError():
        _raise_device_error_from_response(result, address, operation=operation)
    bits_obj = getattr(result, "bits", None)
    return [bool(bit) for bit in bits_obj] if bits_obj is not None else []


def quiet_pymodbus_logging(level: str | int = "WARNING") -> None:
    """Reduce pymodbus frame-logging noise (``>>>>> send/recv`` lines).

    Only relevant when the built-in transport is in use. pymodbus logs every
    raw Modbus frame at DEBUG level via the ``pymodbus.logging`` logger, and
    logs transport failures such as ``Cancel send, because not connected!`` at
    ERROR level; on unstable TCP links that floods the consumer's log.

    Safe to call when pymodbus is not installed: adjusting a logger does not
    import it, and the call is then simply inert.
    """
    if isinstance(level, str):
        numeric = logging.getLevelName(level.upper())
        if not isinstance(numeric, int):
            raise ValueError(f"Unknown log level: {level}")
        level = numeric
    logging.getLogger("pymodbus").setLevel(level)


def resolve_slave_param() -> str:
    """Return the unit-id keyword the installed pymodbus release expects.

    pymodbus renamed ``slave`` to ``device_id`` in 3.10. Resolved by signature
    inspection, with a version-string fallback.
    """
    import inspect

    client_cls = _require_pymodbus()
    try:
        params = inspect.signature(client_cls.read_input_registers).parameters
        if "device_id" in params:
            return "device_id"
        return "slave"
    except Exception:  # noqa: BLE001
        # Signature inspection failed (an unusual client class, or a stub in a
        # consumer's tests). Fall back to the version string, and to the older
        # parameter name if even that is unavailable - never let this raise.
        try:
            import pymodbus

            major_str, minor_str, *_ = pymodbus.__version__.split(".")
            if int(major_str) > 3 or (int(major_str) == 3 and int(minor_str) >= 10):
                return "device_id"
        except (ImportError, AttributeError, ValueError):
            pass
        return "slave"


def create_pymodbus_transport(
    *,
    host: str,
    port: int,
    timeout: float,
    retries: int,
    slave_id: int,
) -> IdmModbusTransport:
    """Build the built-in Modbus TCP transport.

    Requires the ``[pymodbus]`` extra. Raises :class:`ImportError` with an
    actionable message when it is missing.
    """
    return _PymodbusTransport(
        host=host,
        port=port,
        timeout=timeout,
        retries=retries,
        slave_id=slave_id,
        slave_param=resolve_slave_param(),
    )


def _translate_pymodbus_error(
    err: BaseException, *, operation: str, address: int | None
) -> IdmModbusError | None:
    """Map an exception *raised* by pymodbus onto the library hierarchy.

    :func:`check_transport_response` covers failures pymodbus reports as a
    response object. pymodbus raises for the rest: ``ModbusIOException`` for
    a request that got no answer (timeout, cancelled request, short frame)
    and ``ConnectionException`` for a link that is not up any more. Both
    inherit from ``ModbusException`` only, so without this translation they
    escape the client's retry and reconnect loop, ``probe_register`` and
    ``detect_model`` as foreign exception types. Returns ``None`` for any
    exception that is not a pymodbus one, so the caller can re-raise it.
    """
    try:
        from pymodbus.exceptions import ConnectionException, ModbusException, ModbusIOException
    except ImportError:  # pragma: no cover - the adapter only runs with pymodbus
        return None

    where = f" at address {address}" if address is not None else ""
    if isinstance(err, ConnectionException):
        return IdmConnectionError(f"Connection lost while {operation}{where}: {err}")
    if isinstance(err, ModbusIOException):
        return IdmTransportError(f"No usable Modbus response while {operation}{where}: {err}")
    if isinstance(err, ModbusException):
        return IdmTransportError(f"Modbus {operation} failed{where}: {err}")
    return None


class _PymodbusTransport:
    """Default :class:`IdmModbusTransport` backed by Pymodbus TCP.

    Wraps :class:`pymodbus.client.AsyncModbusTcpClient` so the library can
    treat the default Pymodbus path and an injected transport symmetrically.
    The adapter owns no retry, lock, batching or write-safety logic; it only
    manages socket lifecycle and raw register words, matching the public
    transport contract.

    The pymodbus unit-id parameter name differs across pymodbus releases
    (``slave`` vs ``device_id``); :func:`resolve_slave_param` resolves it once,
    and :func:`create_pymodbus_transport` wires it in.
    """

    __slots__ = ("_host", "_port", "_timeout", "_retries", "_slave_id", "_slave_param", "_client")

    def __init__(
        self,
        *,
        host: str,
        port: int,
        timeout: float,
        retries: int,
        slave_id: int,
        slave_param: str,
    ) -> None:
        self._host = host
        self._port = port
        self._timeout = timeout
        self._retries = retries
        self._slave_id = slave_id
        self._slave_param = slave_param
        self._client: "AsyncModbusTcpClient | None" = None

    @property
    def connected(self) -> bool:
        return self._client is not None and bool(self._client.connected)

    async def connect(self) -> None:
        """Open the Pymodbus TCP connection or raise :class:`IdmConnectionError`."""
        if self._client is not None and self._client.connected:
            return
        if self._client is not None:
            # A client that lost its link keeps a reconnect task of its own
            # (``reconnect_delay`` above). Releasing it without ``close()``
            # leaves that task running: it would re-open a second TCP session
            # to the controller that nothing owns and ``close()`` never ends.
            self._close_client()
        client_cls = _require_pymodbus()
        self._client = client_cls(
            host=self._host,
            port=self._port,
            timeout=self._timeout,
            retries=self._retries,
            reconnect_delay=_PMODBUS_RECONNECT_DELAY,
            reconnect_delay_max=_PMODBUS_RECONNECT_DELAY_MAX,
        )
        try:
            connected = await self._client.connect()
        except BaseException as err:
            self._close_client()
            translated = _translate_pymodbus_error(err, operation="connecting", address=None)
            if translated is None:
                raise
            raise IdmConnectionError(
                f"Failed to connect to {self._host}:{self._port}: {err}"
            ) from err
        if not connected:
            self._close_client()
            raise IdmConnectionError(f"Failed to connect to {self._host}:{self._port}")
        _LOGGER.debug("Connected to %s:%s", self._host, self._port)

    async def close(self) -> None:
        if self._client is not None:
            self._close_client()
            _LOGGER.debug("Disconnected from %s:%s", self._host, self._port)

    def _close_client(self) -> None:
        """Close and drop the pymodbus client, tolerating a client already gone."""
        client, self._client = self._client, None
        if client is None:
            return
        try:
            client.close()
        except Exception:  # noqa: BLE001 - the client is discarded either way
            _LOGGER.debug("Ignoring error while closing pymodbus client", exc_info=True)

    async def read_input_registers(self, *, address: int, count: int) -> list[int]:
        return await self._read(address, count, holding=False)

    async def read_holding_registers(self, *, address: int, count: int) -> list[int]:
        return await self._read(address, count, holding=True)

    async def read_coils(self, *, address: int, count: int) -> list[bool]:
        """Read ``count`` coils (FC01); see :class:`IdmCoilTransportExtension`."""
        client = self._require_client()
        kwargs: Any = {self._slave_param: self._slave_id}
        try:
            result = await client.read_coils(address=address, count=count, **kwargs)
        except Exception as err:
            translated = _translate_pymodbus_error(err, operation="reading coils", address=address)
            if translated is None:
                raise
            raise translated from err
        bits = check_coil_response(result, address, operation="reading coils")
        # pymodbus pads the bit payload up to byte boundaries; hand the client
        # exactly the requested count so its central length check is honest.
        if len(bits) < count:
            raise IdmTransportError(
                f"Incomplete coil response at address {address}: "
                f"got {len(bits)} coils, expected {count}"
            )
        return bits[:count]

    async def write_coil(self, *, address: int, value: bool) -> None:
        """Write one coil (FC05); see :class:`IdmCoilTransportExtension`."""
        client = self._require_client()
        kwargs: Any = {self._slave_param: self._slave_id}
        try:
            result = await client.write_coil(address=address, value=bool(value), **kwargs)
        except Exception as err:
            translated = _translate_pymodbus_error(err, operation="writing coil", address=address)
            if translated is None:
                raise
            raise translated from err
        check_transport_response(result, address, operation="writing coil")

    async def write_registers(self, *, address: int, values: list[int]) -> None:
        client = self._require_client()
        kwargs: Any = {self._slave_param: self._slave_id}
        try:
            result = await client.write_registers(
                address=address,
                values=[int(v) for v in values],
                **kwargs,
            )
        except Exception as err:
            translated = _translate_pymodbus_error(err, operation="writing", address=address)
            if translated is None:
                raise
            raise translated from err
        check_transport_response(result, address, operation="writing")

    def _require_client(self) -> "AsyncModbusTcpClient":
        if self._client is None or not self._client.connected:
            raise IdmConnectionError(f"Not connected to {self._host}:{self._port}")
        return self._client

    async def _read(self, address: int, count: int, *, holding: bool) -> list[int]:
        client = self._require_client()
        kwargs: Any = {self._slave_param: self._slave_id}
        try:
            if holding:
                result = await client.read_holding_registers(address=address, count=count, **kwargs)
            else:
                result = await client.read_input_registers(address=address, count=count, **kwargs)
        except Exception as err:
            translated = _translate_pymodbus_error(err, operation="reading", address=address)
            if translated is None:
                raise
            raise translated from err
        # The requested count is validated by the client (``_read_registers``)
        # for every transport alike, and as a device error on purpose: a short
        # or shifted batch answer makes the batch reader fall back to single
        # reads, which isolates the register the firmware mishandles. Checking
        # it here as a transport error pre-empted that fallback with a
        # reconnect and failed the whole poll instead.
        return check_transport_response(result, address, operation="reading")
