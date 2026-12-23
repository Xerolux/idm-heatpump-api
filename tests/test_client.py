"""Tests for the IDM Modbus client."""

import asyncio
import logging
import math
from typing import Any

import pytest

from idm_heatpump.client import (
    DEFAULT_CYCLIC_WRITE_TTL,
    DataType,
    IdmModbusClient,
    IdmModelInfo,
    IllegalAddressError,
    ModbusCodec,
    PollRateLimiter,
    RegisterDef,
    RegisterType,
)
from idm_heatpump.const import (
    FEATURE_CASCADE,
    FEATURE_HEATING_CIRCUITS,
    FEATURE_ISC,
    FEATURE_PV,
    FEATURE_SOLAR,
    FEATURE_ZONE_MODULES,
    MODEL_NAVIGATOR_10,
    MODEL_NAVIGATOR_17,
    MODEL_NAVIGATOR_20,
    MODEL_UNKNOWN,
)
from idm_heatpump.exceptions import IdmConnectionError, IdmDeviceError, IdmTransportError
from idm_heatpump.registers import get_heating_circuit_registers, get_register
from idm_heatpump.transport import quiet_pymodbus_logging

from .fake_modbus import FakeModbusTransport


class ProbeOnlyClient(IdmModbusClient):
    """Client test double that answers model-detection probes without network I/O."""

    def __init__(self, probes: dict[tuple[int, int], list[int]]) -> None:
        super().__init__("127.0.0.1")
        self._probes = probes
        self.probe_calls: list[tuple[int, int]] = []

    async def _ensure_connected(self) -> Any:
        return object()

    async def probe_register(
        self,
        address: int,
        count: int = 1,
        **_: Any,
    ) -> list[int] | None:
        self.probe_calls.append((address, count))
        return self._probes.get((address, count))


class IncompleteResponseClient:
    """Minimal connected transport double returning a short response."""

    connected = True

    async def read_input_registers(self, **kwargs: Any) -> list[int]:
        # One register where two were requested; the client must reject this
        # before value decoding rather than silently decoding the wrong data.
        return [1]


def test_detect_model_uses_shared_feature_constants() -> None:
    """Detected features should use public constants from const.py."""
    client = ProbeOnlyClient(
        {
            (1350, 2): [0, 16968],  # 25.0 C, low word first
            (2000, 1): [1],
            (1850, 2): [0, 16968],
            (1870, 2): [0, 16968],
            (74, 2): [0, 16968],
            (1147, 1): [1],
            (1072, 1): [1],
            (4108, 2): [0, 16968],  # Navigator 10 power-limit register
            (4120, 2): [26214, 16622],  # firmware version 7.45
        }
    )

    model_info = asyncio.run(client.detect_model())

    assert model_info.model_name == MODEL_NAVIGATOR_10
    assert model_info.active_heating_circuits == ["A"]
    assert model_info.zone_modules == 1
    assert model_info.features == {
        FEATURE_HEATING_CIRCUITS,
        FEATURE_ZONE_MODULES,
        FEATURE_SOLAR,
        FEATURE_ISC,
        FEATURE_PV,
        FEATURE_CASCADE,
    }
    assert model_info.firmware_version == 7.45
    assert client.model_name == MODEL_NAVIGATOR_10


def test_detect_model_does_not_misclassify_sentinel_power_limit_as_navigator_10() -> None:
    """A Navigator 2.0 controller (e.g. IDM Terra SWM) that answers the
    Navigator-10-only power_limit_hp register (4108) with a sentinel value
    must NOT be classified as Navigator 10. Regression test: previously any
    non-error response at 4108 was treated as a Navigator 10 indicator,
    which then broke setup because the 4001+ register block was polled next
    and correctly rejected by the Navigator 2.0 controller.
    """
    # Sentinel -1.0 encoded as FLOAT32 little-endian word pair [0, 49024].
    client = ProbeOnlyClient(
        {
            (1350, 2): [0, 16968],  # 25.0 C -> circuit A present
            (1498, 1): [0],  # active-mode A configured
            (4108, 2): [0, 49024],  # power_limit_hp sentinel (-1.0)
        }
    )

    model_info = asyncio.run(client.detect_model())

    assert model_info.model_name == MODEL_NAVIGATOR_20
    assert client.model_name == MODEL_NAVIGATOR_20


def test_detect_model_does_not_misclassify_zero_power_limit_as_navigator_10() -> None:
    """A zero power_limit_hp (0.0, i.e. feature configured-off) must also not
    imply Navigator 10, mirroring the sentinel guard."""
    client = ProbeOnlyClient(
        {
            (1350, 2): [0, 16968],  # 25.0 C -> circuit A present
            (1498, 1): [0],  # active-mode A configured
            (4108, 2): [0, 0],  # power_limit_hp = 0.0
        }
    )

    model_info = asyncio.run(client.detect_model())

    assert model_info.model_name == MODEL_NAVIGATOR_20


def test_detect_model_classifies_real_power_limit_as_navigator_10() -> None:
    """A plausible configured power limit (>0) at 4108 still classifies as
    Navigator 10, preserving the original detection behavior."""
    client = ProbeOnlyClient(
        {
            (1350, 2): [0, 16968],  # 25.0 C -> circuit A present
            (1498, 1): [0],  # active-mode A configured
            (4108, 2): [0, 16968],  # power_limit_hp = 25.0 kW (plausible)
        }
    )

    model_info = asyncio.run(client.detect_model())

    assert model_info.model_name == MODEL_NAVIGATOR_10


def test_detect_model_does_not_misclassify_sentinel_booster_fault_as_navigator_10() -> None:
    """#170: a Navigator 2.0 that answers booster_fault (4001) with its declared
    "not configured" sentinel (255 / raw 0xFFFF) must NOT be classified as Navigator 10.
    Some Navigator 2.0 firmwares answer Navigator-10-only registers with a sentinel
    instead of rejecting them (the same Terra SWM behavior seen at 4108). Only a
    non-sentinel 4001 value is a genuine Navigator 10 indicator."""
    client = ProbeOnlyClient(
        {
            (1350, 2): [0, 16968],  # 25.0 C -> circuit A present
            (1498, 1): [0],  # active-mode A configured
            (4108, 2): [0, 49024],  # power_limit_hp sentinel (-1.0)
            (4001, 1): [65535],  # booster_fault "not configured" sentinel (255)
        }
    )

    model_info = asyncio.run(client.detect_model())

    assert model_info.model_name == MODEL_NAVIGATOR_20
    assert client.model_name == MODEL_NAVIGATOR_20


def test_detect_model_classifies_navigator_10_with_real_booster_block() -> None:
    """A genuine Navigator 10 with the booster block present (4001 answers a real,
    non-sentinel fault value) MUST still be detected as Navigator 10 when power_limit
    is at its factory sentinel, preserving the 0.8.4 fallback behavior."""
    client = ProbeOnlyClient(
        {
            (1350, 2): [0, 16968],  # 25.0 C -> circuit A present
            (1498, 1): [0],  # active-mode A configured
            (4108, 2): [0, 49024],  # power_limit_hp sentinel (-1.0, no limit configured)
            (4001, 1): [0],  # booster_fault = 0 (booster present, no fault) -> real Nav10
        }
    )

    model_info = asyncio.run(client.detect_model())

    assert model_info.model_name == MODEL_NAVIGATOR_10
    assert client.model_name == MODEL_NAVIGATOR_10


def test_detect_model_classifies_navigator_10_by_power_measurement_block() -> None:
    """#170 live regression: a genuine Navigator 10 in standby, with no booster
    configured (4001 = 255) and an inactive power limit (4108 sentinel), is still
    recognized as Navigator 10 through the Navigator-10-only power-measurement
    registers 4122 (power_consumption_hp) and 4126 (thermal_power_flow_sensor),
    which respond (here 0.0) on a real Nav10 but are rejected with Modbus
    Exception 2 by Navigator 2.0 controllers. Verified against a live
    NAV10_20.24-880-g265e09c4a controller."""
    client = ProbeOnlyClient(
        {
            (1350, 2): [0, 16968],  # 25.0 C -> circuit A present
            (1498, 1): [0],  # active-mode A configured
            (4108, 2): [0, 49024],  # power_limit_hp sentinel (-1.0)
            (4001, 1): [65535],  # booster_fault "not configured" sentinel (255)
            (4122, 2): [0, 0],  # power_consumption_hp = 0.0 (standby, register present)
            (4126, 2): [0, 0],  # thermal_power_flow_sensor = 0.0 (standby, register present)
        }
    )

    model_info = asyncio.run(client.detect_model())

    assert model_info.model_name == MODEL_NAVIGATOR_10
    assert client.model_name == MODEL_NAVIGATOR_10


def test_detect_model_requires_both_power_measurement_registers_for_nav10() -> None:
    """Only one of 4122/4126 responding must NOT classify as Navigator 10; both
    are required to keep the discriminator strict against partial echoes."""
    client = ProbeOnlyClient(
        {
            (1350, 2): [0, 16968],
            (1498, 1): [0],
            (4108, 2): [0, 49024],
            (4001, 1): [65535],
            (4122, 2): [0, 0],  # present
            # (4126, 2) intentionally absent -> rejected by the controller
        }
    )

    model_info = asyncio.run(client.detect_model())

    assert model_info.model_name == MODEL_NAVIGATOR_20


def test_detect_model_nav20_rejecting_power_measurement_block_stays_nav20() -> None:
    """A Navigator 2.0 (e.g. IDM Terra SWM) that rejects the Navigator-10-only
    power-measurement block with Modbus Exception 2 must stay Navigator 2.0,
    even when it answers 4108/4001 with a sentinel. This guards against
    reintroducing the Terra SWM misclassification (#44/#65)."""
    client = ProbeOnlyClient(
        {
            (1350, 2): [0, 16968],
            (1498, 1): [0],
            (4108, 2): [0, 49024],  # sentinel echo
            (4001, 1): [65535],  # sentinel echo
            # 4122 and 4126 intentionally absent -> Exception 2 on a Nav2.0
        }
    )

    model_info = asyncio.run(client.detect_model())

    assert model_info.model_name == MODEL_NAVIGATOR_20


def test_set_model_info_overrides_detected_model() -> None:
    """set_model_info should allow explicitly setting/overriding model_info on client."""
    client = IdmModbusClient("127.0.0.1")
    info = IdmModelInfo(
        model_name=MODEL_NAVIGATOR_10,
        active_heating_circuits=["A"],
        zone_modules=0,
        has_solar=False,
        has_isc=False,
        has_pv=False,
        has_cascade=False,
    )
    client.set_model_info(info)
    assert client.model_info == info
    assert client.model_name == MODEL_NAVIGATOR_10


def test_eeprom_write_interval_property_round_trip() -> None:
    """The eeprom_write_interval property exposes and validates the EEPROM cooldown."""
    client = IdmModbusClient("127.0.0.1")
    assert client.eeprom_write_interval == 60.0
    client.eeprom_write_interval = 15.0
    assert client.eeprom_write_interval == 15.0
    with pytest.raises(ValueError):
        client.eeprom_write_interval = 0
    with pytest.raises(ValueError):
        client.eeprom_write_interval = -5


def test_model_name_defaults_before_detection() -> None:
    """model_name should fall back to the default model until detection runs."""
    client = IdmModbusClient("127.0.0.1")
    assert client.model_name == MODEL_NAVIGATOR_20


def test_model_name_defaults_when_detection_inconclusive() -> None:
    """model_name should fall back to the default model when detection is inconclusive."""
    client = ProbeOnlyClient({})

    model_info = asyncio.run(client.detect_model())

    assert model_info.model_name == MODEL_UNKNOWN
    assert client.model_name == MODEL_NAVIGATOR_20
    assert model_info.firmware_version is None


def test_detect_model_ignores_incomplete_probe_responses() -> None:
    """Short Modbus responses must not crash detection or imply capabilities."""
    client = ProbeOnlyClient(
        {
            (1350, 2): [0],
            (2000, 1): [],
            (1850, 2): [0],
            (1870, 2): [],
            (74, 2): [0],
            (1147, 1): [],
            (1072, 1): [],
            (4108, 2): [0],
            (4120, 2): [0],
        }
    )

    model_info = asyncio.run(client.detect_model())

    assert model_info.model_name != MODEL_NAVIGATOR_10
    assert model_info.active_heating_circuits == []
    assert model_info.zone_modules == 0
    assert FEATURE_ZONE_MODULES not in model_info.features
    assert not model_info.has_solar
    assert not model_info.has_isc
    assert not model_info.has_pv
    assert not model_info.has_cascade
    assert model_info.firmware_version is None


def test_detect_model_ignores_unavailable_heating_circuit_sentinel() -> None:
    """A -1.0 flow register with no active-mode confirmation means an unconfigured slot.

    All seven slots A-G are probed (no early-break); each unconfigured slot has
    both a -1.0 flow-temperature sentinel and the active-mode UCHAR sentinel
    (raw word 0xFFFF), so neither presence signal fires and only circuit A is
    reported. This documents the "only A is installed" case.
    """
    unavailable_flow = ModbusCodec.encode_float32(-1.0)
    client = ProbeOnlyClient(
        {
            (1350, 2): ModbusCodec.encode_float32(27.12),
            (1352, 2): unavailable_flow,
            (1354, 2): unavailable_flow,
            (1356, 2): unavailable_flow,
            (1358, 2): unavailable_flow,
            (1360, 2): unavailable_flow,
            (1362, 2): unavailable_flow,
            # Active-mode registers: A configured (0), B-G "not configured" sentinel.
            (1498, 1): [0],
            (1499, 1): [0xFFFF],
            (1500, 1): [0xFFFF],
            (1501, 1): [0xFFFF],
            (1502, 1): [0xFFFF],
            (1503, 1): [0xFFFF],
            (1504, 1): [0xFFFF],
        }
    )

    model_info = asyncio.run(client.detect_model())

    assert model_info.active_heating_circuits == ["A"]
    # All seven heating-circuit slots are now probed (no early-break).
    assert (1350, 2) in client.probe_calls
    assert (1352, 2) in client.probe_calls
    assert (1356, 2) in client.probe_calls
    assert (1362, 2) in client.probe_calls


def test_detect_model_finds_non_contiguous_heating_circuits() -> None:
    """Non-contiguous installed circuits (e.g. only A and D) must be detected.

    Regression guard for a 2-device Navigator 10 capture (2026-07-16): an ALM
    with heating circuits A and D physically installed reported only ['A'],
    because detection early-broke after the two unconfigured sentinel slots
    B and C and never reached D. D reports a real flow temperature (26.9 C)
    AND a non-sentinel active-mode value; B/C report -1.0 flow temperature AND
    the UCHAR 0xFFFF "not configured" sentinel, so they are correctly excluded.
    """
    unavailable_flow = ModbusCodec.encode_float32(-1.0)
    client = ProbeOnlyClient(
        {
            # Flow temperatures: A and D real, B/C/E/F/G sentinel.
            (1350, 2): ModbusCodec.encode_float32(27.61),
            (1352, 2): unavailable_flow,
            (1354, 2): unavailable_flow,
            (1356, 2): ModbusCodec.encode_float32(26.90),
            (1358, 2): unavailable_flow,
            (1360, 2): unavailable_flow,
            (1362, 2): unavailable_flow,
            # Active-mode: A and D configured (0), B/C/E/F/G "not configured".
            (1498, 1): [0],
            (1499, 1): [0xFFFF],
            (1500, 1): [0xFFFF],
            (1501, 1): [0],
            (1502, 1): [0xFFFF],
            (1503, 1): [0xFFFF],
            (1504, 1): [0xFFFF],
        }
    )

    model_info = asyncio.run(client.detect_model())

    assert model_info.active_heating_circuits == ["A", "D"]
    assert FEATURE_HEATING_CIRCUITS in model_info.features


def test_detect_model_active_mode_detects_circuit_without_flow_temp() -> None:
    """A circuit whose flow temp is -1.0 but whose active-mode is configured counts.

    ODER-logic presence: an installed circuit can report -1.0 on flow temperature
    (e.g. pump off, no flow sensor) while its active-mode register confirms it is
    configured. This must still be detected as active.
    """
    unavailable_flow = ModbusCodec.encode_float32(-1.0)
    client = ProbeOnlyClient(
        {
            # A: real flow. B: flow sentinel BUT active-mode configured.
            (1350, 2): ModbusCodec.encode_float32(25.0),
            (1352, 2): unavailable_flow,
            (1354, 2): unavailable_flow,
            (1356, 2): unavailable_flow,
            (1358, 2): unavailable_flow,
            (1360, 2): unavailable_flow,
            (1362, 2): unavailable_flow,
            (1498, 1): [0],
            (1499, 1): [2],  # circuit B configured despite -1.0 flow temp
            (1500, 1): [0xFFFF],
            (1501, 1): [0xFFFF],
            (1502, 1): [0xFFFF],
            (1503, 1): [0xFFFF],
            (1504, 1): [0xFFFF],
        }
    )

    model_info = asyncio.run(client.detect_model())

    assert model_info.active_heating_circuits == ["A", "B"]


def test_detect_model_ignores_non_finite_flow_temperature_slots() -> None:
    """NaN and Inf in a flow register are no measurement, so the slot is not active.

    An unconfigured slot can hold uninitialized memory instead of the -1.0
    sentinel. Together with the active-mode "not configured" sentinel (raw
    0xFFFF) that is an absent circuit, not a responding one: detection used
    to count every answering, non-sentinel flow register as active, which
    turned such garbage into phantom heating circuits.
    """
    client = ProbeOnlyClient(
        {
            (1350, 2): ModbusCodec.encode_float32(25.0),
            (1352, 2): ModbusCodec.encode_float32(math.nan),  # uninitialized memory
            (1354, 2): ModbusCodec.encode_float32(math.inf),
            (1356, 2): ModbusCodec.encode_float32(-1.0),
            (1358, 2): ModbusCodec.encode_float32(-1.0),
            (1360, 2): ModbusCodec.encode_float32(-1.0),
            (1362, 2): ModbusCodec.encode_float32(-1.0),
            (1498, 1): [0],
            (1499, 1): [0xFFFF],
            (1500, 1): [0xFFFF],
            (1501, 1): [0xFFFF],
            (1502, 1): [0xFFFF],
            (1503, 1): [0xFFFF],
            (1504, 1): [0xFFFF],
        }
    )

    model_info = asyncio.run(client.detect_model())

    assert model_info.active_heating_circuits == ["A"]


def test_detect_model_keeps_out_of_range_flow_temperature_as_active_slot() -> None:
    """A finite flow value outside the plausibility window still counts as a circuit.

    The conservative legacy rule stays: a slot that answers with a real
    number (here a defective sensor reading 500 C) is treated as installed,
    even when the active-mode register does not confirm it.
    """
    client = ProbeOnlyClient(
        {
            (1350, 2): ModbusCodec.encode_float32(25.0),
            (1352, 2): ModbusCodec.encode_float32(-1.0),
            (1354, 2): ModbusCodec.encode_float32(-1.0),
            (1356, 2): ModbusCodec.encode_float32(500.0),  # finite, out of range
            (1358, 2): ModbusCodec.encode_float32(-1.0),
            (1360, 2): ModbusCodec.encode_float32(-1.0),
            (1362, 2): ModbusCodec.encode_float32(-1.0),
            (1498, 1): [0],
            (1499, 1): [0xFFFF],
            (1500, 1): [0xFFFF],
            (1501, 1): [0xFFFF],
            (1502, 1): [0xFFFF],
            (1503, 1): [0xFFFF],
            (1504, 1): [0xFFFF],
        }
    )

    model_info = asyncio.run(client.detect_model())

    assert model_info.active_heating_circuits == ["A", "D"]


def test_detect_model_navigator_20_with_heat_sink_flow_rate() -> None:
    """Address 1072 alone must not classify a Navigator 2.0 as Navigator 10.

    Some Navigator 2.0 controllers (e.g. IDM Terra SWM with software
    20.23-245) expose address 1072 but reject the Navigator-10-only power
    limit register at 4108. The detector must rely on 4108, not 1072.
    """
    client = ProbeOnlyClient(
        {
            (1350, 2): [0, 16968],  # 25.0 C, heating circuit A active
            (1072, 1): [1],  # heat_sink_flow_rate present on Nav 2.0
            # 4108 intentionally missing -> Navigator 2.0
        }
    )

    model_info = asyncio.run(client.detect_model())

    assert model_info.model_name == MODEL_NAVIGATOR_20
    assert model_info.active_heating_circuits == ["A"]


def test_detect_model_can_skip_unreliable_firmware_probe() -> None:
    client = ProbeOnlyClient(
        {
            (1350, 2): [0, 16968],
            (1072, 1): [1],
            (4108, 2): [0, 16968],  # Navigator 10 power-limit register
            (4120, 2): [26214, 16622],
        }
    )

    model_info = asyncio.run(client.detect_model(read_firmware=False))

    assert model_info.model_name == MODEL_NAVIGATOR_10
    assert model_info.firmware_version is None
    assert (4120, 2) not in client.probe_calls


def test_detect_model_scans_all_heating_circuits_but_stops_zone_modules() -> None:
    """Heating circuits are fully scanned A-G; zone modules still early-break.

    Heating-circuit detection no longer early-breaks on empty slots, because
    installed circuits can be non-contiguous (e.g. A+D with B/C unconfigured),
    so all seven flow-temperature and active-mode slots are probed. Zone-module
    detection keeps its early-break, since those are always contiguous.
    """
    client = ProbeOnlyClient({})

    asyncio.run(client.detect_model())

    # All seven heating-circuit flow-temperature slots are probed.
    assert (1350, 2) in client.probe_calls
    assert (1352, 2) in client.probe_calls
    assert (1354, 2) in client.probe_calls
    assert (1356, 2) in client.probe_calls
    assert (1358, 2) in client.probe_calls
    assert (1360, 2) in client.probe_calls
    assert (1362, 2) in client.probe_calls
    # Zone-module probing still early-breaks after consecutive empty slots.
    assert (2000, 1) in client.probe_calls
    assert (2065, 1) in client.probe_calls
    assert (2130, 1) not in client.probe_calls


def test_detect_model_batches_heating_circuit_probes_when_possible() -> None:
    """Fast path: when the gate slot answers, the remaining heating-circuit
    slots are fetched with one adjacent batch per signal (1350-1363 flow,
    1498-1504 active mode) instead of seven individual requests each."""
    unavailable_flow = ModbusCodec.encode_float32(-1.0)
    flow_batch: list[int] = []
    flow_batch += ModbusCodec.encode_float32(27.61)  # A real
    flow_batch += unavailable_flow  # B
    flow_batch += unavailable_flow  # C
    flow_batch += ModbusCodec.encode_float32(26.90)  # D real
    flow_batch += unavailable_flow  # E
    flow_batch += unavailable_flow  # F
    flow_batch += unavailable_flow  # G
    # Active-mode: A and D configured (0), B/C/E/F/G sentinel 0xFFFF.
    mode_batch = [0x0000, 0xFFFF, 0xFFFF, 0x0000, 0xFFFF, 0xFFFF, 0xFFFF]

    client = ProbeOnlyClient(
        {
            (1350, 2): ModbusCodec.encode_float32(27.61),  # gate slot A
            (1350, 14): flow_batch,
            (1498, 1): [0x0000],  # gate slot A
            (1498, 7): mode_batch,
        }
    )

    model_info = asyncio.run(client.detect_model())

    assert model_info.active_heating_circuits == ["A", "D"]
    # The batched fast path was used for both signals...
    assert (1350, 14) in client.probe_calls
    assert (1498, 7) in client.probe_calls
    # ...and no per-slot probes beyond the gates were issued.
    assert (1352, 2) not in client.probe_calls
    assert (1362, 2) not in client.probe_calls
    assert (1499, 1) not in client.probe_calls
    assert (1504, 1) not in client.probe_calls


def test_detect_model_falls_back_to_individual_probes_on_short_batch() -> None:
    """A wrong-length batch answer must degrade to the per-slot request shape
    rather than classifying slots from truncated words."""
    unavailable_flow = ModbusCodec.encode_float32(-1.0)
    client = ProbeOnlyClient(
        {
            (1350, 2): ModbusCodec.encode_float32(27.61),  # gate slot A
            (1350, 14): [0, 16968],  # short batch -> fallback
            (1352, 2): unavailable_flow,
            (1354, 2): unavailable_flow,
            (1356, 2): unavailable_flow,
            (1358, 2): unavailable_flow,
            (1360, 2): unavailable_flow,
            (1362, 2): unavailable_flow,
            (1498, 1): [0x0000],  # gate slot A
            (1498, 7): [0x0000],  # short batch -> fallback
            (1499, 1): [0xFFFF],
            (1500, 1): [0xFFFF],
            (1501, 1): [0xFFFF],
            (1502, 1): [0xFFFF],
            (1503, 1): [0xFFFF],
            (1504, 1): [0xFFFF],
        }
    )

    model_info = asyncio.run(client.detect_model())

    assert model_info.active_heating_circuits == ["A"]
    # The fallback re-probed every slot individually.
    assert (1352, 2) in client.probe_calls
    assert (1362, 2) in client.probe_calls
    assert (1499, 1) in client.probe_calls
    assert (1504, 1) in client.probe_calls


def test_detect_model_falls_back_to_individual_probes_on_batch_failure() -> None:
    """A batch rejection (None) falls back to per-slot probes, and the gate
    slot's rejection state still comes from its individual probe."""
    unavailable_flow = ModbusCodec.encode_float32(-1.0)
    client = ProbeOnlyClient(
        {
            (1350, 2): ModbusCodec.encode_float32(25.0),  # gate slot A
            # (1350, 14) missing -> batch probe returns None -> fallback
            (1352, 2): unavailable_flow,
            (1354, 2): unavailable_flow,
            (1356, 2): unavailable_flow,
            (1358, 2): unavailable_flow,
            (1360, 2): unavailable_flow,
            (1362, 2): unavailable_flow,
            (1498, 1): [0x0000],  # gate slot A
            # (1498, 7) missing -> fallback
            (1499, 1): [0xFFFF],
            (1500, 1): [0xFFFF],
            (1501, 1): [0xFFFF],
            (1502, 1): [0xFFFF],
            (1503, 1): [0xFFFF],
            (1504, 1): [0xFFFF],
        }
    )

    model_info = asyncio.run(client.detect_model())

    assert model_info.active_heating_circuits == ["A"]
    assert (1352, 2) in client.probe_calls
    assert (1499, 1) in client.probe_calls


def test_read_registers_rejects_incomplete_modbus_response() -> None:
    """Successful but short protocol responses must not reach value decoding."""
    client = IdmModbusClient("127.0.0.1", max_retries=1)
    client._client = IncompleteResponseClient()  # type: ignore[assignment]

    with pytest.raises(IdmDeviceError, match="got 1 registers, expected 2"):
        asyncio.run(client._read_registers(1000, 2))


@pytest.mark.parametrize("field,value", [("datatype", "FLOAT"), ("register_type", "input")])
def test_register_definition_rejects_invalid_enum_values(field: str, value: str) -> None:
    """String lookalikes must not bypass register metadata validation."""
    values: dict[str, object] = {
        "address": 1,
        "datatype": DataType.FLOAT,
        "name": "invalid",
        field: value,
    }

    with pytest.raises(ValueError):
        RegisterDef(**values)  # type: ignore[arg-type]


@pytest.mark.parametrize("multiplier", [0, float("nan"), float("inf")])
def test_register_definition_rejects_invalid_multiplier(multiplier: float) -> None:
    with pytest.raises(ValueError):
        RegisterDef(1, DataType.FLOAT, "invalid", multiplier=multiplier)


@pytest.mark.parametrize(
    "min_val,max_val",
    [(float("nan"), None), (None, float("inf")), (2, 1)],
)
def test_register_definition_rejects_invalid_bounds(
    min_val: float | None, max_val: float | None
) -> None:
    with pytest.raises(ValueError):
        RegisterDef(
            1,
            DataType.FLOAT,
            "invalid",
            min_val=min_val,
            max_val=max_val,
            register_type=RegisterType.INPUT,
        )


def test_pymodbus_retries_defaults_to_zero() -> None:
    """Library default should disable pymodbus internal retries to avoid double retry."""
    client = IdmModbusClient("127.0.0.1")
    assert client._pymodbus_retries == 0


def test_pymodbus_retries_can_be_overridden() -> None:
    client = IdmModbusClient("127.0.0.1", pymodbus_retries=2)
    assert client._pymodbus_retries == 2


def test_pymodbus_retries_rejects_negative_values() -> None:
    with pytest.raises(ValueError, match="pymodbus_retries"):
        IdmModbusClient("127.0.0.1", pymodbus_retries=-1)


def test_connect_internal_forwards_retries_and_reconnect_params(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """_connect_internal must hand retries/reconnect_delay to AsyncModbusTcpClient."""
    captured: dict[str, Any] = {}

    class StubClient:
        connected = False

        def __init__(self, **kwargs: Any) -> None:
            captured.update(kwargs)

        async def connect(self) -> bool:
            return True

    monkeypatch.setattr("idm_heatpump.transport._require_pymodbus", lambda: StubClient)

    client = IdmModbusClient("127.0.0.1", pymodbus_retries=0)
    asyncio.run(client._connect_internal())

    assert captured["retries"] == 0
    assert captured["reconnect_delay"] == pytest.approx(0.5)
    assert captured["reconnect_delay_max"] == pytest.approx(10.0)
    assert captured["timeout"] == pytest.approx(client._timeout)


def test_connect_internal_forwards_custom_pymodbus_retries(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, Any] = {}

    class StubClient:
        connected = False

        def __init__(self, **kwargs: Any) -> None:
            captured.update(kwargs)

        async def connect(self) -> bool:
            return True

    monkeypatch.setattr("idm_heatpump.transport._require_pymodbus", lambda: StubClient)

    client = IdmModbusClient("127.0.0.1", pymodbus_retries=3)
    asyncio.run(client._connect_internal())

    assert captured["retries"] == 3


def test_quiet_pymodbus_logging_accepts_string_level() -> None:
    pymodbus_logger = logging.getLogger("pymodbus")
    original = pymodbus_logger.level
    try:
        quiet_pymodbus_logging("ERROR")
        assert pymodbus_logger.level == logging.ERROR
    finally:
        pymodbus_logger.setLevel(original)


def test_quiet_pymodbus_logging_accepts_int_level() -> None:
    pymodbus_logger = logging.getLogger("pymodbus")
    original = pymodbus_logger.level
    try:
        quiet_pymodbus_logging(logging.CRITICAL)
        assert pymodbus_logger.level == logging.CRITICAL
    finally:
        pymodbus_logger.setLevel(original)


def test_quiet_pymodbus_logging_rejects_unknown_level() -> None:
    with pytest.raises(ValueError, match="Unknown log level"):
        quiet_pymodbus_logging("not-a-level")


def test_detect_model_treats_zero_cascade_register_as_present() -> None:
    """Register 1147 presence means cascade is available even if value is 0."""
    client = ProbeOnlyClient(
        {
            (1350, 2): [0, 16968],
            (1147, 1): [0],
        }
    )

    model_info = asyncio.run(client.detect_model())

    assert model_info.has_cascade is True


def test_detect_model_treats_cascade_sentinel_as_unavailable() -> None:
    """The UCHAR sentinel 255 is a response, but not cascade capability."""
    client = ProbeOnlyClient(
        {
            (1350, 2): [0, 16968],
            (1147, 1): [0xFFFF],
        }
    )

    model_info = asyncio.run(client.detect_model())

    assert model_info.has_cascade is False


def test_register_map_is_cached_after_model_detection() -> None:
    """_validate_model_availability should not rebuild the map on every call."""
    client = ProbeOnlyClient(
        {
            (1350, 2): [0, 16968],
            (1072, 1): [1],
            (4108, 2): [0, 16968],  # Navigator 10 power-limit register
        }
    )
    asyncio.run(client.detect_model())

    reg = RegisterDef(1005, DataType.UCHAR, "system_mode", writable=True)
    client._validate_model_availability(reg)
    assert client._cached_register_map is not None
    cached = client._cached_register_map

    client._validate_model_availability(reg)
    assert client._cached_register_map is cached


def test_connection_suspect_starts_false() -> None:
    """Freshly constructed clients must not flag themselves as suspect."""
    client = IdmModbusClient("127.0.0.1")
    assert client._connection_suspect is False


class _LazySharedTransportDouble:
    """Transport double for a shared link that opens the wire per request.

    ``connects_lazily`` mirrors a transport holding a claim on a shared
    connection (Home Assistant's ``modbus.async_get_unit``): connect()
    acquires the claim, the first request establishes the wire, and close()
    must not tear the link down for the other holders.
    """

    connects_lazily = True

    def __init__(self) -> None:
        self.connected = False
        self.connect_calls = 0
        self.read_calls = 0
        self.close_calls = 0

    async def connect(self) -> None:
        self.connect_calls += 1

    async def close(self) -> None:
        self.close_calls += 1
        self.connected = False

    async def read_input_registers(self, *, address: int, count: int) -> list[int]:
        self.read_calls += 1
        self.connected = True  # the shared backend opens the link on demand
        return [0] * count

    async def read_holding_registers(self, *, address: int, count: int) -> list[int]:
        self.connected = True
        return [0] * count

    async def write_registers(self, *, address: int, values: list[int]) -> None:
        self.connected = True


class _EagerDisconnectedTransportDouble:
    """Transport double without ``connects_lazily`` and without a live socket."""

    connected = False

    async def connect(self) -> None:
        pass

    async def close(self) -> None:
        pass

    async def read_input_registers(self, *, address: int, count: int) -> list[int]:
        return [0] * count

    async def read_holding_registers(self, *, address: int, count: int) -> list[int]:
        return [0] * count

    async def write_registers(self, *, address: int, values: list[int]) -> None:
        return None


def test_lazy_shared_transport_connects_on_first_request() -> None:
    """A shared-hold transport may open the wire with the first request.

    ``connects_lazily`` transports report ``connected == False`` right after
    connect() because they only acquired a claim; the client must not gate
    the request on the live socket state for them.
    """
    transport = _LazySharedTransportDouble()
    client = IdmModbusClient("127.0.0.1", transport=transport)

    regs = asyncio.run(client.probe_register(100, 1))

    assert regs == [0]
    assert transport.connect_calls == 1
    assert transport.read_calls == 1
    assert transport.connected is True


def test_eager_transport_still_requires_live_socket() -> None:
    """Without ``connects_lazily`` a closed socket must keep refusing requests."""
    transport = _EagerDisconnectedTransportDouble()
    client = IdmModbusClient("127.0.0.1", transport=transport)

    regs = asyncio.run(client.probe_register(100, 1))

    assert regs is None  # the connected-gate refused before any read


def test_lazy_shared_transport_survives_reconnect_cycle() -> None:
    """The soft close of a shared claim must not poison later requests.

    After a connection failure the client closes and reconnects the
    transport; for a lazy shared transport that is claim bookkeeping only,
    and the next request goes out (re-opening the wire) without the
    connected-gate raising.
    """
    transport = _LazySharedTransportDouble()
    client = IdmModbusClient("127.0.0.1", transport=transport)

    first = asyncio.run(client.probe_register(100, 1))
    assert first == [0]

    client._connection_suspect = True  # simulate a dropped link
    asyncio.run(client._ensure_connected())
    assert transport.close_calls == 1
    assert transport.connect_calls >= 2  # re-acquired the claim

    second = asyncio.run(client.probe_register(100, 1))
    assert second == [0]


def test_force_reconnect_closes_existing_client_and_reconnects(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """force_reconnect must always close + reopen, ignoring .connected."""
    instances: list[Any] = []

    class StubClient:
        def __init__(self, **kwargs: Any) -> None:
            self.closed = False
            instances.append(self)

        connected = True

        def close(self) -> None:
            self.closed = True

        async def connect(self) -> bool:
            return True

    monkeypatch.setattr("idm_heatpump.transport._require_pymodbus", lambda: StubClient)

    client = IdmModbusClient("127.0.0.1")
    asyncio.run(client._connect_internal())  # establish first client
    first = instances[0]
    assert first.closed is False

    asyncio.run(client.force_reconnect())

    assert first.closed is True  # old connection hard-closed
    assert len(instances) == 2  # new client created
    assert client._connection_suspect is False


def test_force_reconnect_safe_when_no_existing_client(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Calling force_reconnect before connect() must not raise."""

    class StubClient:
        def __init__(self, **kwargs: Any) -> None:
            pass

        async def connect(self) -> bool:
            return True

    monkeypatch.setattr("idm_heatpump.transport._require_pymodbus", lambda: StubClient)

    client = IdmModbusClient("127.0.0.1")
    asyncio.run(client.force_reconnect())
    assert client._client is not None


def test_ensure_connected_forces_reconnect_when_suspect(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A prior failure flag must trigger close+reconnect even if .connected=True."""

    class StubClient:
        def __init__(self, **kwargs: Any) -> None:
            self.closed = False

        connected = True

        def close(self) -> None:
            self.closed = True
            self.connected = False

        async def connect(self) -> bool:
            self.connected = True
            return True

    monkeypatch.setattr("idm_heatpump.transport._require_pymodbus", lambda: StubClient)

    client = IdmModbusClient("127.0.0.1")
    asyncio.run(client._connect_internal())
    # The default transport wraps the pymodbus instance; reach the inner
    # instance to simulate "pymodbus still thinks it's connected".
    original_inner = client._transport._client  # type: ignore[attr-defined]
    assert original_inner is not None
    original_inner.connected = True  # type: ignore[misc]
    instances_before = type(original_inner)

    client._connection_suspect = True  # simulate a prior IO failure

    asyncio.run(client._ensure_connected())

    assert original_inner.closed is True  # type: ignore[attr-defined] # hard-closed despite .connected=True
    assert client._connection_suspect is False  # flag cleared after reconnect
    # A brand-new inner pymodbus instance was created on reconnect.
    new_inner = client._transport._client  # type: ignore[attr-defined]
    assert new_inner is not None
    assert new_inner is not original_inner
    assert type(new_inner) is instances_before


def test_ensure_connected_reuses_healthy_client(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Without the suspect flag, a healthy .connected client must be reused."""

    class StubClient:
        def __init__(self, **kwargs: Any) -> None:
            self.closed = False

        connected = True

        def close(self) -> None:
            self.closed = True

        async def connect(self) -> bool:
            return True

    monkeypatch.setattr("idm_heatpump.transport._require_pymodbus", lambda: StubClient)

    client = IdmModbusClient("127.0.0.1")
    asyncio.run(client._connect_internal())
    first_transport = client._transport
    first_inner = client._transport._client  # type: ignore[attr-defined]
    assert first_inner is not None

    returned = asyncio.run(client._ensure_connected())

    assert returned is first_transport  # transport reused
    assert client._transport._client is first_inner  # type: ignore[attr-defined] # inner reused too
    assert first_inner.closed is False  # type: ignore[attr-defined]


def test_modbus_codec_centralizes_float_and_integer_encoding() -> None:
    encoded = ModbusCodec.encode_float32(21.5)

    assert ModbusCodec.decode_float32(encoded) == 21.5
    assert ModbusCodec.decode_int16(0xFFFF) == -1
    assert ModbusCodec.encode_int16(-1) == 0xFFFF
    assert ModbusCodec.decode_int8(0xFF) == -1
    assert ModbusCodec.encode_int8(-1) == 0xFF


def test_write_safety_simulate_write_validates_and_encodes_without_io() -> None:
    client = IdmModbusClient("192.0.2.10")
    plan = client.simulate_write("system_mode", 2)

    assert plan.register.name == "system_mode"
    assert plan.requested_value == 2
    assert plan.encoded_registers == (2,)
    assert plan.dry_run is True


def test_write_safety_rejects_unknown_and_read_only_registers() -> None:
    client = IdmModbusClient("192.0.2.10")

    with pytest.raises(KeyError, match="Unknown IDM register key"):
        client.simulate_write("does_not_exist", 1)
    with pytest.raises(ValueError, match="read-only"):
        client.simulate_write("outdoor_temp", 21.5)


def test_custom_write_requires_explicit_model_validation_bypass() -> None:
    client = ProbeOnlyClient(
        {
            (1350, 2): [0, 16968],
            (4108, 2): [0, 16968],
        }
    )
    asyncio.run(client.detect_model())
    custom = RegisterDef(1999, DataType.UINT16, "manual_1999", writable=True)

    with pytest.raises(ValueError, match="not available for detected model"):
        client.simulate_write(custom, 42)

    plan = client.simulate_write(custom, 42, allow_custom_register=True)

    assert plan.encoded_registers == (42,)


def _navigator10_client_with_fake_transport() -> tuple[IdmModbusClient, FakeModbusTransport]:
    """A client that already knows it talks to a Navigator 10 with one heating circuit."""
    transport = FakeModbusTransport()
    client = IdmModbusClient("127.0.0.1", transport=transport)
    client._model_info = IdmModelInfo(
        model_name=MODEL_NAVIGATOR_10,
        active_heating_circuits=["A"],
        zone_modules=0,
        has_solar=False,
        has_isc=False,
        has_pv=False,
        has_cascade=False,
    )
    return client, transport


def test_declared_sentinel_is_writable_only_on_explicit_request() -> None:
    """A register's declared "no value" sentinel lies outside its valid range.

    The Navigator 10 external room temperature at 1650 answers -1.0 when nothing
    is supplied, while valid values are 15-30 degrees (hardware capture in
    docs/Register-Map-Invariants.md). The range check refused that value, which
    blocked the write idm-heatpump-hass makes when every source of a heating
    circuit is unavailable, on every forwarding interval.
    """
    client, transport = _navigator10_client_with_fake_transport()
    reg = get_register("hc_a_ext_room_temp", model_info=client._model_info)
    assert reg.sentinel_values == (-1.0,)
    encoded_sentinel = client.encode_value(-1.0, reg)

    with pytest.raises(ValueError, match="below minimum"):
        client.simulate_write(reg, -1.0)
    with pytest.raises(ValueError, match="below minimum"):
        asyncio.run(client.write_register(reg, -1.0))
    assert transport.write_calls == []

    plan = client.simulate_write(reg, -1.0, allow_sentinel=True)

    assert list(plan.encoded_registers) == encoded_sentinel
    asyncio.run(client.write_register(reg, -1.0, allow_sentinel=True))
    assert transport.write_calls == [(1650, encoded_sentinel)]

    # The refusal of a declared sentinel names the opt-in, so a consumer that
    # meets it in a log can tell a range violation from a blocked sentinel.
    with pytest.raises(ValueError, match="below minimum 15; .*allow_sentinel=True"):
        client.simulate_write(reg, -1.0)
    with pytest.raises(ValueError, match="below minimum 15$"):
        client.simulate_write(reg, 14.0)


def test_allow_sentinel_relaxes_the_range_check_for_the_declared_value_only() -> None:
    client, transport = _navigator10_client_with_fake_transport()
    reg = get_register("hc_a_ext_room_temp", model_info=client._model_info)

    # Ordinary out-of-range values stay refused, sentinel or not.
    for value, match in (
        (14.0, "below minimum"),
        (-0.5, "below minimum"),
        (31.0, "exceeds maximum"),
    ):
        with pytest.raises(ValueError, match=match):
            client.simulate_write(reg, value, allow_sentinel=True)

    # The datatype default is a read-side heuristic, not a declared sentinel.
    undeclared = RegisterDef(
        1650, DataType.FLOAT, "undeclared", writable=True, min_val=15, max_val=30
    )
    with pytest.raises(ValueError, match="below minimum"):
        client.simulate_write(undeclared, -1.0, allow_custom_register=True, allow_sentinel=True)

    # An excluded value stays excluded.
    excluded = RegisterDef(
        1200,
        DataType.UCHAR,
        "excluded",
        writable=True,
        min_val=10,
        max_val=30,
        sentinel_values=(255,),
        exclude_from_write={255},
        register_type=RegisterType.HOLDING,
    )
    with pytest.raises(ValueError, match="not writable"):
        client.simulate_write(excluded, 255, allow_custom_register=True, allow_sentinel=True)

    # The enum check still applies to every value that is not the declared sentinel.
    enum_reg = RegisterDef(
        1200,
        DataType.UCHAR,
        "enum_reg",
        writable=True,
        min_val=10,
        max_val=30,
        sentinel_values=(0,),
        enum_options={10: "eco", 20: "normal", 30: "comfort"},
        register_type=RegisterType.HOLDING,
    )
    with pytest.raises(ValueError, match="not a supported option"):
        client.simulate_write(enum_reg, 15, allow_custom_register=True, allow_sentinel=True)
    plan = client.simulate_write(enum_reg, 0, allow_custom_register=True, allow_sentinel=True)
    assert plan.encoded_registers == (0,)

    # Read-only stays read-only.
    with pytest.raises(ValueError, match="read-only"):
        client.simulate_write(
            get_register("outdoor_temp", model_info=client._model_info), -1.0, allow_sentinel=True
        )

    # EEPROM pacing guards a declared sentinel write like any other.
    eeprom_reg = get_register("hc_a_room_setpoint_cool_normal", model_info=client._model_info)
    assert eeprom_reg.sentinel_values == (0.0,)
    asyncio.run(client.write_register(eeprom_reg, 0.0, allow_sentinel=True))
    with pytest.raises(ValueError, match="written too recently"):
        asyncio.run(client.write_register(eeprom_reg, 0.0, allow_sentinel=True))

    assert transport.write_calls == [
        (eeprom_reg.address, list(client.encode_value(0.0, eeprom_reg)))
    ]


def test_write_register_rejects_same_name_and_address_with_another_datatype() -> None:
    """A register is the model's data point only when its request shape matches too.

    Same name and address with another datatype or register type is another
    request (another function code or count, or another decoding of the same
    words). It used to pass the model check, which then allowed writing, for
    example, the FLOAT humidity 1392 as a single UCHAR.
    """
    transport = FakeModbusTransport()
    client = IdmModbusClient("127.0.0.1", transport=transport)
    client._model_info = IdmModelInfo(
        model_name=MODEL_NAVIGATOR_10,
        active_heating_circuits=["A"],
        zone_modules=0,
        has_solar=False,
        has_isc=False,
        has_pv=False,
        has_cascade=False,
    )
    humidity_as_uchar = RegisterDef(1392, DataType.UCHAR, "humidity_sensor", writable=True)
    humidity_as_holding = RegisterDef(
        1392, DataType.FLOAT, "humidity_sensor", writable=True, register_type=RegisterType.HOLDING
    )

    for reg in (humidity_as_uchar, humidity_as_holding):
        with pytest.raises(ValueError, match="differs from the detected model's definition"):
            asyncio.run(client.write_register(reg, 50))

    assert transport.write_calls == []

    # The explicit advanced-user bypass still skips the model check.
    asyncio.run(client.write_register(humidity_as_uchar, 50, allow_custom_register=True))

    assert transport.write_calls == [(1392, [50])]


def test_write_safety_rejects_invalid_enum_boolean_and_fractional_integer_values() -> None:
    client = IdmModbusClient("192.0.2.10")
    bool_reg = RegisterDef(1710, DataType.BOOL, "demand_heating", writable=True)
    int_reg = RegisterDef(1714, DataType.UCHAR, "pump_demand", writable=True)
    enum_reg = RegisterDef(
        9999, DataType.UCHAR, "sparse_mode", writable=True, enum_options={0: "Off", 2: "On"}
    )

    with pytest.raises(ValueError, match="not a supported option"):
        client.simulate_write(enum_reg, 1)
    with pytest.raises(ValueError, match="must be a boolean"):
        client.simulate_write(bool_reg, "false")
    with pytest.raises(ValueError, match="must be an integer"):
        client.simulate_write(int_reg, 1.5)


def test_modbus_diagnostics_reports_sanitized_state() -> None:
    client = IdmModbusClient("192.0.2.10")

    diagnostics = client.get_diagnostics()

    assert diagnostics.navigator_type == MODEL_NAVIGATOR_20
    assert diagnostics.modbus_connected is False
    assert diagnostics.last_error is None


def test_poll_rate_limiter_tracks_remaining_interval() -> None:
    now = 100.0

    def clock() -> float:
        return now

    limiter = PollRateLimiter(30.0, clock=clock)

    assert limiter.allow() is True
    limiter.mark()
    assert limiter.allow() is False
    assert limiter.remaining() == 30.0
    now = 130.0
    assert limiter.allow() is True


class TimeoutOnFirstReadClient:
    """Transport double that raises TimeoutError on the first read attempt."""

    connected = True

    def __init__(self) -> None:
        self.attempts = 0

    async def read_input_registers(self, **kwargs: Any) -> list[int]:
        self.attempts += 1
        if self.attempts == 1:
            raise TimeoutError("simulated timeout")
        return [0, 16968]

    async def close(self) -> None:
        self.connected = False


def test_retry_command_recovers_from_timeout_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """TimeoutError must use the same retry/reconnect path as OSError."""
    transport = TimeoutOnFirstReadClient()
    client = IdmModbusClient("127.0.0.1", max_retries=2)
    client._client = transport  # type: ignore[assignment]

    # Keep the test offline: reconnect just re-attaches the fake transport.
    async def fake_connect() -> None:
        client._client = transport  # type: ignore[assignment]
        transport.connected = True

    monkeypatch.setattr(client, "_connect_internal", fake_connect)

    result = asyncio.run(client._read_registers(1000, 2))

    assert transport.attempts == 2
    assert result == [0, 16968]


def test_read_register_skips_permanently_failed_registers() -> None:
    """Explicit single reads must not hammer registers already known to fail."""
    client = IdmModbusClient("127.0.0.1")
    client._permanently_failed_registers.add("outdoor_temp")

    reg = RegisterDef(1000, DataType.FLOAT, "outdoor_temp", unit="°C")
    with pytest.raises(ValueError, match="permanently failed"):
        asyncio.run(client.read_register(reg))


def test_heat_sink_flow_rate_decodes_word_swapped_float32() -> None:
    """Regression (idm-heatpump-hass discussion #516): address 1072 is a FLOAT32.

    The controller serves a word-swapped FLOAT32 at 1072, like its sibling
    temperatures 1068/1070. The raw words [0x999A, 0x4207] are 33.9 L/min;
    the previous UCHAR typing read one byte of the low word (0x9A = 154)
    and produced jumping, far-too-high values on plants with a live flow
    signal. Not-present plants answer the -1.0 float pattern [0, 49024].
    """
    reg = get_register("heat_sink_flow_rate")
    assert reg.address == 1072

    live = _make_client_with_transport(
        FakeModbusTransport(input_registers={1072: 0x999A, 1073: 0x4207})
    )
    assert asyncio.run(live.read_register(reg)) == 33.9

    not_present = _make_client_with_transport(
        FakeModbusTransport(input_registers={1072: 0, 1073: 49024})
    )
    assert asyncio.run(not_present.read_register(reg)) == -1.0
    assert -1.0 in reg.effective_sentinel_values


def test_successful_individual_read_resets_transient_failure_counter(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = IdmModbusClient("127.0.0.1")
    reg = RegisterDef(1200, DataType.UCHAR, "transient_register")
    client._register_failures[reg.name] = 2

    async def successful_read(
        address: int,
        count: int,
        reg_type: RegisterType = RegisterType.INPUT,
    ) -> list[int]:
        del address, count, reg_type
        return [7]

    monkeypatch.setattr(client, "_read_registers", successful_read)

    result = asyncio.run(client._read_individual_fallback([reg]))

    assert result == {reg.name: 7}
    assert reg.name not in client._register_failures


# ---------------------------------------------------------------------------
# Illegal Data Address (Modbus exception code 2) handling
#
# Optional register blocks that a device does not implement respond with
# exception code 2. This is a permanent condition: retrying is pointless and
# only produces noisy "failed after N attempts" warnings on every poll. The
# library must surface it as IllegalAddressError, bail out of the retry loop
# silently, and let read_batch isolate the offending register immediately.
# ---------------------------------------------------------------------------


def _make_client_with_transport(transport: Any, *, max_retries: int = 3) -> IdmModbusClient:
    client = IdmModbusClient("127.0.0.1", max_retries=max_retries)
    client._client = transport  # type: ignore[assignment]
    return client


def test_read_registers_raises_illegal_address_error_for_exception_code_2() -> None:
    """A device exception_code=2 response surfaces as IllegalAddressError."""
    from .fake_modbus import FakeModbusTransport

    transport = FakeModbusTransport(illegal_reads={("input", 1200, 2)})
    client = _make_client_with_transport(transport)

    with pytest.raises(IllegalAddressError):
        asyncio.run(client._read_registers(1200, 2))


def test_retry_command_does_not_retry_illegal_address_errors(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """IllegalAddressError must bail out of the retry loop immediately.

    A normal Modbus failure would be retried up to max_retries and emit a
    'failed after N attempts' WARNING on exhaustion. Illegal Data Address is
    permanent, so neither retries nor the warning must occur.
    """
    from .fake_modbus import FakeModbusTransport

    transport = FakeModbusTransport(illegal_reads={("input", 1200, 1)})
    client = _make_client_with_transport(transport, max_retries=3)

    caplog.set_level(logging.DEBUG, logger="idm_heatpump.client")
    with pytest.raises(IllegalAddressError):
        asyncio.run(client._read_registers(1200, 1))

    # Only one transport read attempt: the retry loop must not have looped.
    assert transport.read_calls == [("input", 1200, 1)]
    assert not any("failed after" in rec.getMessage() for rec in caplog.records), (
        "IllegalAddressError must not emit a 'failed after N attempts' warning"
    )


def test_read_batch_isolates_illegal_address_and_marks_register_unsupported() -> None:
    """read_batch must mark an illegal-address register as permanently failed.

    Two adjacent registers are read as a single batch range. When one of them
    responds with exception code 2, the batch read falls back to individual
    reads; the illegal one must be isolated immediately (not after the
    transient-failure threshold of 3) and exposed via get_unsupported_registers.
    """
    from .fake_modbus import FakeModbusTransport

    good = RegisterDef(1198, DataType.FLOAT, "good_temp", unit="°C")
    bad = RegisterDef(1200, DataType.FLOAT, "cascade_temp", unit="°C")

    # Batch range covers 1198..1201 (2 floats). Individual reads target the
    # exact register addresses/sizes.
    transport = FakeModbusTransport(
        input_registers={1198: 0, 1199: 16968},
        illegal_reads={
            ("input", 1198, 4),  # the batch range read fails as a whole
            ("input", 1200, 2),  # the individual bad-register read fails
        },
    )
    client = _make_client_with_transport(transport)

    data = asyncio.run(client.read_batch([good, bad]))

    assert "good_temp" in data
    assert "cascade_temp" not in data
    assert client.get_unsupported_registers() == ("cascade_temp",)


def test_get_unsupported_registers_starts_empty() -> None:
    """A fresh client has no unsupported registers."""
    client = IdmModbusClient("127.0.0.1")
    assert client.get_unsupported_registers() == ()


def test_reset_failed_registers_clears_unsupported_set() -> None:
    """reset_failed_registers must also clear the unsupported (illegal-address) set."""
    client = IdmModbusClient("127.0.0.1")
    client._permanently_failed_registers.add("cascade_temp")
    client._unsupported_registers.add("cascade_temp")
    assert client.get_unsupported_registers() == ("cascade_temp",)

    client.reset_failed_registers()

    assert client.get_unsupported_registers() == ()


# --- register read outcomes (get_register_outcomes) ------------------------


def test_read_outcome_records_ok_value_and_raw_words() -> None:
    """A successful read records status, decoded value and the raw wire words."""
    good = RegisterDef(1198, DataType.FLOAT, "good_temp", unit="°C")
    transport = FakeModbusTransport(input_registers={1198: 0, 1199: 16968})
    client = _make_client_with_transport(transport)

    data = asyncio.run(client.read_batch([good]))

    assert data == {"good_temp": 50.0}
    outcomes = client.get_register_outcomes()
    assert outcomes["good_temp"] == {
        "address": 1198,
        "status": "ok",
        "value": 50.0,
        "raw_words": (0, 16968),
        "reason": None,
    }


def test_read_outcome_keeps_rejected_value_with_reason() -> None:
    """An out-of-range value stays visible in the outcomes after being dropped.

    Field case from idm-heatpump-hass issue #364: a register documented as
    UINT16 35-60 reads 0 on firmware that stores a 32-bit float there — the
    decoded 0 is rejected, but the diagnostics must still show value and raw
    word so the maintainer can reassemble the float.
    """
    dhw_setpoint = RegisterDef(
        2152,
        DataType.UINT16,
        "dhw_setpoint",
        min_val=35,
        max_val=60,
        register_type=RegisterType.HOLDING,
    )
    transport = FakeModbusTransport(holding_registers={2152: 0})
    client = _make_client_with_transport(transport)

    data = asyncio.run(client.read_batch([dhw_setpoint]))

    assert data == {}
    assert client.get_register_outcomes()["dhw_setpoint"] == {
        "address": 2152,
        "status": "suspect",
        "value": 0,
        "raw_words": (0,),
        "reason": "below_min",
    }


def test_read_outcome_records_enum_rejection_reason() -> None:
    """Enum violations report not_in_enum with the offending value."""
    status = RegisterDef(
        1502,
        DataType.UINT16,
        "hc_a_status",
        min_val=0,
        max_val=2,
        enum_options={0: "off", 1: "heating", 2: "water"},
    )
    transport = FakeModbusTransport(input_registers={1502: 47358})
    client = _make_client_with_transport(transport)

    assert asyncio.run(client.read_batch([status])) == {}
    assert client.get_register_outcomes()["hc_a_status"] == {
        "address": 1502,
        "status": "suspect",
        "value": 47358,
        "raw_words": (47358,),
        "reason": "not_in_enum",
    }


def test_read_outcome_reflects_recovered_individual_value() -> None:
    """A suspect batch value that the individual re-read validates ends as ok."""
    mode = RegisterDef(1001, DataType.UINT16, "mode", enum_options={0: "off", 1: "on"})
    relay = RegisterDef(1002, DataType.UINT16, "relay")
    transport = FakeModbusTransport(
        input_registers={1001: 1, 1002: 0},
        # The grouped 2-register range returns a corrupt enum word; the
        # individual re-read of (1001, 1) hits a different key and succeeds.
        short_reads={("input", 1001, 2): [255, 0]},
    )
    client = _make_client_with_transport(transport)

    assert asyncio.run(client.read_batch([mode, relay])) == {"mode": 1, "relay": 0}
    outcomes = client.get_register_outcomes()["mode"]
    assert outcomes["status"] == "ok"
    assert outcomes["value"] == 1
    assert outcomes["raw_words"] == (1,)
    assert outcomes["reason"] is None


# --- invalid-value warning calibration (hass issue #460) --------------------


def _issue_460_register() -> RegisterDef:
    """The register from idm-heatpump-hass issue #460: UCHAR documented 46..53."""
    return RegisterDef(
        1034,
        DataType.UCHAR,
        "dhw_charge_off_temp",
        min_val=46,
        max_val=53,
    )


def test_invalid_value_warning_logged_once_per_episode(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A persistently out-of-range register warns once, then repeats at DEBUG.

    Field case from idm-heatpump-hass issue #460: ``dhw_charge_off_temp``
    (address 1034) reads outside its documented range on an AEOR ALM 4-12 and
    the per-poll WARNING flooded the Home Assistant log (6600+ entries/day).
    """
    transport = FakeModbusTransport(input_registers={1034: 200})
    client = _make_client_with_transport(transport)

    with caplog.at_level(logging.DEBUG, logger="idm_heatpump.client"):
        for _ in range(3):
            assert asyncio.run(client.read_batch([_issue_460_register()])) == {}

    warnings = [
        r
        for r in caplog.records
        if r.levelno == logging.WARNING and "invalid value" in r.getMessage()
    ]
    repeats = [
        r
        for r in caplog.records
        if r.levelno == logging.DEBUG and "still returns an invalid value" in r.getMessage()
    ]
    assert len(warnings) == 1
    assert len(repeats) == 2
    message = warnings[0].getMessage()
    assert "200" in message, "the warning must name the offending value"
    assert "above_max" in message, "the warning must name the rejection reason"
    assert "46..53" in message, "the warning must name the documented range"


def test_invalid_value_warning_recovers_and_warns_again(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A register that reads valid again starts a fresh episode on the next fault."""
    transport = FakeModbusTransport(input_registers={1034: 200})
    client = _make_client_with_transport(transport)

    with caplog.at_level(logging.WARNING, logger="idm_heatpump.client"):
        assert asyncio.run(client.read_batch([_issue_460_register()])) == {}
        transport.input_registers[1034] = 50
        assert asyncio.run(client.read_batch([_issue_460_register()])) == {
            "dhw_charge_off_temp": 50
        }
        transport.input_registers[1034] = 200
        assert asyncio.run(client.read_batch([_issue_460_register()])) == {}

    warnings = [
        r
        for r in caplog.records
        if r.levelno == logging.WARNING and "invalid value" in r.getMessage()
    ]
    assert len(warnings) == 2


def test_reset_failed_registers_clears_invalid_value_warnings(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """``reset_failed_registers()`` also forgets already-warned invalid registers."""
    transport = FakeModbusTransport(input_registers={1034: 200})
    client = _make_client_with_transport(transport)

    with caplog.at_level(logging.WARNING, logger="idm_heatpump.client"):
        assert asyncio.run(client.read_batch([_issue_460_register()])) == {}
        client.reset_failed_registers()
        assert asyncio.run(client.read_batch([_issue_460_register()])) == {}

    warnings = [
        r
        for r in caplog.records
        if r.levelno == logging.WARNING and "invalid value" in r.getMessage()
    ]
    assert len(warnings) == 2


def test_not_present_enum_fills_are_declared_sentinels() -> None:
    """255 on ``bivalence_state``/``solar_mode`` means "feature not present".

    Issue #532: those enum registers read the one-byte "not present" fill on
    plants without the feature, which used to warn on every restart while
    ``compressor_status_*`` stayed silent on the identical raw 0xFFFF. The
    sentinels are declared per register (not validator-wide) so the
    corrupt-batch re-read recovery of issue #69 keeps working for every
    other enum register.
    """
    bivalence = get_register("bivalence_state")
    solar = get_register("solar_mode")
    assert bivalence is not None and bivalence.sentinel_values == (255,)
    assert solar is not None and solar.sentinel_values == (255,)
    assert IdmModbusClient._suspect_reason(bivalence, 255) is None
    assert IdmModbusClient._suspect_reason(solar, 255) is None
    # A value that is neither documented option nor sentinel stays suspect
    # and keeps triggering the individual re-read recovery.
    assert IdmModbusClient._suspect_reason(bivalence, 7) == "not_in_enum"


def test_unconfigured_feature_zero_fills_are_sentinels() -> None:
    """Cooling setpoints and external demand temps read 0 when unconfigured.

    Navigator 2.0 without cooling or an external demand source fills the
    registers with 0, outside their documented ranges — classify as not
    present instead of warning on every restart (issue #532 diagnostics).
    """
    cool_normal = get_heating_circuit_registers("a")["hc_a_room_setpoint_cool_normal"]
    cool_eco = get_heating_circuit_registers("a")["hc_a_room_setpoint_cool_eco"]
    demand_heating = get_register("ext_demand_temp_heating")
    demand_cooling = get_register("ext_demand_temp_cooling")
    assert cool_normal.sentinel_values == (0.0,)
    assert cool_eco.sentinel_values == (0.0,)
    assert demand_heating is not None and demand_heating.sentinel_values == (0,)
    assert demand_cooling is not None and demand_cooling.sentinel_values == (0,)
    assert IdmModbusClient._suspect_reason(cool_normal, 0.0) is None
    assert IdmModbusClient._suspect_reason(cool_eco, 0.0) is None
    assert IdmModbusClient._suspect_reason(demand_heating, 0) is None
    assert IdmModbusClient._suspect_reason(demand_cooling, 0) is None
    # In-range values are unaffected by the sentinel.
    assert IdmModbusClient._suspect_reason(cool_normal, 22.0) is None
    assert IdmModbusClient._suspect_reason(cool_normal, 40.0) == "above_max"


def test_out_of_range_humidity_stays_suspect() -> None:
    """A live source reading above 100 % is a genuine range violation.

    Issue #532: the reporter's KNX-fed ``ext_humidity`` delivers 100.96 % —
    physically impossible upstream data that must stay rejected.
    """
    humidity = get_register("ext_humidity")
    assert humidity is not None
    assert IdmModbusClient._suspect_reason(humidity, 100.96) == "above_max"
    assert IdmModbusClient._suspect_reason(humidity, -1.0) is None


def test_datatype_sentinel_fill_publishes_without_warning(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The issue #532 scenario: 255 on bivalence_state reads silently."""
    transport = FakeModbusTransport(input_registers={1124: 255})
    client = _make_client_with_transport(transport)
    bivalence = get_register("bivalence_state")
    assert bivalence is not None

    with caplog.at_level(logging.DEBUG, logger="idm_heatpump.client"):
        result = asyncio.run(client.read_batch([bivalence]))

    assert result == {"bivalence_state": 255}
    assert not [r for r in caplog.records if "invalid value" in r.getMessage()]


def test_decode_error_warning_logged_once_per_episode(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A persistently undecodable register warns once, then repeats at DEBUG."""

    async def empty_read(address: int, count: int, reg_type: Any = None) -> list[int]:
        del address, count, reg_type
        return []

    reg = RegisterDef(1200, DataType.FLOAT, "broken_float", unit="°C")
    client = _make_client_with_transport(FakeModbusTransport())
    client._read_registers = empty_read  # type: ignore[method-assign]

    with caplog.at_level(logging.DEBUG, logger="idm_heatpump.client"):
        for _ in range(2):
            assert asyncio.run(client._read_individual_fallback([reg])) == {}

    warnings = [
        r
        for r in caplog.records
        if r.levelno == logging.WARNING and "Decoding failed for register" in r.getMessage()
    ]
    repeats = [
        r
        for r in caplog.records
        if r.levelno == logging.DEBUG and "Decoding still fails" in r.getMessage()
    ]
    assert len(warnings) == 1
    assert len(repeats) == 1


def test_read_outcome_records_illegal_address_as_unsupported() -> None:
    """Registers rejected with Illegal Data Address record status unsupported."""
    bad = RegisterDef(1200, DataType.FLOAT, "cascade_temp", unit="°C")
    transport = FakeModbusTransport(illegal_reads={("input", 1200, 2)})
    client = _make_client_with_transport(transport)

    assert asyncio.run(client.read_batch([bad])) == {}
    assert client.get_register_outcomes()["cascade_temp"] == {
        "address": 1200,
        "status": "unsupported",
        "value": None,
        "raw_words": (),
        "reason": "illegal_address",
    }


def test_read_outcome_records_device_error() -> None:
    """A register answered with a generic device error records device_error."""
    flaky = RegisterDef(1210, DataType.UINT16, "flaky", min_val=0, max_val=10)
    transport = FakeModbusTransport(error_reads={("input", 1210, 1)})
    client = _make_client_with_transport(transport, max_retries=1)

    assert asyncio.run(client.read_batch([flaky])) == {}
    outcome = client.get_register_outcomes()["flaky"]
    assert outcome["status"] == "device_error"
    assert outcome["reason"] == "device_error"


def test_read_outcomes_absent_for_never_read_registers() -> None:
    """Write-only and never-polled registers have no outcome entry."""
    client = IdmModbusClient("127.0.0.1")
    assert client.get_register_outcomes() == {}


def test_get_register_outcomes_returns_copies() -> None:
    """Mutating a returned record must not leak into client state."""
    good = RegisterDef(1198, DataType.FLOAT, "good_temp", unit="°C")
    transport = FakeModbusTransport(input_registers={1198: 0, 1199: 16968})
    client = _make_client_with_transport(transport)
    asyncio.run(client.read_batch([good]))

    outcomes = client.get_register_outcomes()
    outcomes["good_temp"]["status"] = "tampered"
    outcomes["injected"] = {}

    assert client.get_register_outcomes()["good_temp"]["status"] == "ok"
    assert "injected" not in client.get_register_outcomes()


def test_reset_failed_registers_clears_outcomes() -> None:
    """reset_failed_registers also clears the per-register read outcomes."""
    good = RegisterDef(1198, DataType.FLOAT, "good_temp", unit="°C")
    transport = FakeModbusTransport(input_registers={1198: 0, 1199: 16968})
    client = _make_client_with_transport(transport)
    asyncio.run(client.read_batch([good]))
    assert client.get_register_outcomes()

    client.reset_failed_registers()

    assert client.get_register_outcomes() == {}


class _DyingTransport(FakeModbusTransport):
    """Answers the first probe, then behaves like a link that went away."""

    def __init__(self) -> None:
        super().__init__(input_registers={1350: 0, 1351: 16968})
        self.successful_reads = 0

    async def _read(self, kind: str, registers: dict[int, int], address: int, count: int) -> Any:
        if self.successful_reads >= 1:
            self.read_calls.append((kind, address, count))
            raise IdmConnectionError("link lost")
        self.successful_reads += 1
        return await super()._read(kind, registers, address, count)


def test_detect_model_raises_when_the_link_dies_mid_detection() -> None:
    """A link that dies after the first probe must not yield a confident, wrong model.

    Every probe turns a transport failure into "register not implemented", so
    without this guard a Navigator 10 with several circuits was reported as a
    bare Navigator 2.0 with circuit A only.
    """
    transport = _DyingTransport()
    client = IdmModbusClient("127.0.0.1", max_retries=1, transport=transport)

    with pytest.raises(IdmConnectionError, match="model detection"):
        asyncio.run(client.detect_model())

    assert client.model_info is None


def _standby_navigator_10_registers() -> dict[int, int]:
    """Input registers of a Navigator 10 without booster and with the power limit off.

    Only the power-measurement registers 4122 and 4126 identify this plant
    (the live case of issue #170), which makes a lost answer on either of
    them the most consequential detection gap.
    """
    registers = {
        1000 + offset: word for offset, word in enumerate(ModbusCodec.encode_float32(10.0))
    }
    for index in range(7):
        flow = ModbusCodec.encode_float32(27.61 if index in (0, 3) else -1.0)
        for offset, word in enumerate(flow):
            registers[1350 + index * 2 + offset] = word
        registers[1498 + index] = 0 if index in (0, 3) else 0xFFFF
    for address in (4122, 4126):
        for offset, word in enumerate(ModbusCodec.encode_float32(0.0)):
            registers[address + offset] = word
    registers[4001] = 0xFFFF
    for offset, word in enumerate(ModbusCodec.encode_float32(-1.0)):
        registers[4108 + offset] = word
    return registers


class _OneLostAnswerTransport(FakeModbusTransport):
    """A healthy link on which exactly one request gets no answer."""

    def __init__(self, unanswered: tuple[str, int, int]) -> None:
        super().__init__(input_registers=_standby_navigator_10_registers())
        self._unanswered = unanswered
        self.lost = False

    async def _read(
        self, kind: str, registers: dict[int, int], address: int, count: int
    ) -> list[int]:
        if (kind, address, count) == self._unanswered and not self.lost:
            self.lost = True
            raise IdmTransportError("one lost frame")
        return await super()._read(kind, registers, address, count)


def test_detect_model_identifies_the_standby_navigator_10_control_plant() -> None:
    """The plant behind the lost-answer tests classifies correctly on a healthy link."""
    transport = FakeModbusTransport(input_registers=_standby_navigator_10_registers())
    client = IdmModbusClient("127.0.0.1", max_retries=1, transport=transport)

    model_info = asyncio.run(client.detect_model())

    assert model_info.model_name == MODEL_NAVIGATOR_10
    assert model_info.active_heating_circuits == ["A", "D"]


@pytest.mark.parametrize(
    "unanswered",
    [
        ("input", 1350, 14),  # the batched flow-temperature read of circuits A-G
        ("input", 1498, 7),  # the batched active-mode read of circuits A-G
        ("input", 2000, 1),  # zone-module base
        ("input", 1850, 2),  # solar
        ("input", 74, 2),  # PV
        ("input", 4122, 2),  # Navigator 10 power measurement
        ("input", 4126, 2),  # Navigator 10 thermal power
    ],
)
def test_detect_model_raises_when_any_probe_lost_its_answer(
    unanswered: tuple[str, int, int],
) -> None:
    """A single lost frame must fail detection, even when the link recovers at once.

    A probe that gets no answer is reported like a register the device does
    not implement. The guard used to look only at the last failure, so a
    blip that later probes recovered from produced a confident, wrong model:
    a Navigator 10 became a "Navigator Pro" without its booster block, or
    lost its zone modules, solar or PV.
    """
    transport = _OneLostAnswerTransport(unanswered)
    client = IdmModbusClient("127.0.0.1", max_retries=1, transport=transport)

    with pytest.raises(IdmConnectionError, match="model detection"):
        asyncio.run(client.detect_model())

    assert transport.lost is True
    assert client.model_info is None


def test_detect_model_tolerates_rejected_registers_as_usual() -> None:
    """An Illegal Data Address answer is a statement about the register, not the link."""
    transport = FakeModbusTransport(
        input_registers=_standby_navigator_10_registers(),
        illegal_reads={
            ("input", 2000, 1),
            ("input", 2065, 1),
            ("input", 1850, 2),
            ("input", 1870, 2),
            ("input", 74, 2),
            ("input", 1147, 1),
            ("input", 4108, 2),
            ("input", 4001, 1),
            ("input", 4120, 2),
        },
    )
    client = IdmModbusClient("127.0.0.1", max_retries=1, transport=transport)

    model_info = asyncio.run(client.detect_model())

    assert model_info.model_name == MODEL_NAVIGATOR_10
    assert model_info.zone_modules == 0
    assert not model_info.has_solar
    assert not model_info.has_pv


# ---------------------------------------------------------------------------
# Key-based API: read_value() and set_value()
# ---------------------------------------------------------------------------


def test_read_value_returns_decoded_value_by_key() -> None:
    """read_value resolves the registry key and returns the decoded value."""
    transport = FakeModbusTransport(
        input_registers={
            1000 + offset: word for offset, word in enumerate(ModbusCodec.encode_float32(30.5))
        }
    )
    client = IdmModbusClient("127.0.0.1", max_retries=1, transport=transport)

    assert asyncio.run(client.read_value("outdoor_temp")) == pytest.approx(30.5)
    assert transport.read_calls == [("input", 1000, 2)]


def test_read_value_unknown_key_raises_keyerror() -> None:
    client = IdmModbusClient("127.0.0.1", transport=FakeModbusTransport())

    with pytest.raises(KeyError, match="Unknown IDM register key"):
        asyncio.run(client.read_value("no_such_register"))


def test_set_value_dry_run_returns_plan_without_writing() -> None:
    """A dry run validates and encodes by key but sends no Modbus packet."""
    transport = FakeModbusTransport()
    client = IdmModbusClient("127.0.0.1", transport=transport)

    plan = asyncio.run(client.set_value("hc_a_mode", 2, dry_run=True))

    assert plan.dry_run is True
    assert plan.register.name == "hc_a_mode"
    assert plan.register.address == 1393
    assert plan.encoded_registers == (2,)
    assert transport.write_calls == []
    assert transport.coil_write_calls == []


def test_set_value_executes_holding_write_by_key() -> None:
    transport = FakeModbusTransport()
    client = IdmModbusClient("127.0.0.1", transport=transport)

    plan = asyncio.run(client.set_value("hc_a_mode", 2))

    assert plan.dry_run is False
    assert transport.write_calls == [(1393, [2])]


def test_set_value_eeprom_guard_applies_to_key_writes() -> None:
    """The EEPROM throttle is recorded and enforced through set_value() too."""
    transport = FakeModbusTransport()
    client = IdmModbusClient("127.0.0.1", transport=transport)
    client._time = lambda: 1000.0

    asyncio.run(client.set_value("hc_a_mode", 2))

    with pytest.raises(ValueError, match=r"try again in 60\.0s"):
        asyncio.run(client.set_value("hc_a_mode", 3))

    assert transport.write_calls == [(1393, [2])]


def test_set_value_coil_branch_writes_fc05() -> None:
    """A coil register goes through the FC05 path of set_value, never FC16."""
    transport = FakeModbusTransport()
    client = IdmModbusClient("127.0.0.1", transport=transport)
    client.set_model_info(
        IdmModelInfo(
            model_name=MODEL_NAVIGATOR_17,
            active_heating_circuits=[],
            zone_modules=0,
            has_solar=False,
            has_isc=False,
            has_pv=False,
            has_cascade=False,
        )
    )

    plan = asyncio.run(client.set_value("demand_dhw_17", True))

    assert transport.coil_write_calls == [(3003, True)]
    assert transport.write_calls == []
    assert plan.encoded_registers == (1,)


def test_set_value_records_cyclic_write_deadline() -> None:
    """A successful set_value on a cyclic register arms the cyclic TTL."""
    transport = FakeModbusTransport()
    client = IdmModbusClient("127.0.0.1", transport=transport)
    client._time = lambda: 1000.0

    asyncio.run(client.set_value("glt_temp_demand_heating", 55.0))

    assert transport.write_calls == [(1696, ModbusCodec.encode_float32(55.0))]
    active = client.get_active_cyclic_writes()
    assert set(active) == {"glt_temp_demand_heating"}
    assert active["glt_temp_demand_heating"] == pytest.approx(1000.0 + DEFAULT_CYCLIC_WRITE_TTL)


def test_set_value_rejects_read_only_register_before_any_write() -> None:
    transport = FakeModbusTransport()
    client = IdmModbusClient("127.0.0.1", transport=transport)

    with pytest.raises(ValueError, match="read-only"):
        asyncio.run(client.set_value("outdoor_temp", 42.0))

    assert transport.write_calls == []


def test_set_value_unknown_key_raises_keyerror() -> None:
    client = IdmModbusClient("127.0.0.1", transport=FakeModbusTransport())

    with pytest.raises(KeyError, match="Unknown IDM register key"):
        asyncio.run(client.set_value("no_such_register", 1))


# ---------------------------------------------------------------------------
# Transient device answers: Acknowledge (5), Server Device Busy (6) and the
# gateway exceptions (10, 11).
#
# These answers concern the whole endpoint, never the register that was asked
# for. The per-register fallback used to repeat the question for every register
# of a group and count each failure, which retired the registers of the first
# poll group after three polls behind a proxy whose circuit breaker was open
# (Xerolux/modbridge#278).
# ---------------------------------------------------------------------------

_PV_GROUP = (
    RegisterDef(74, DataType.FLOAT, "pv_surplus"),
    RegisterDef(76, DataType.FLOAT, "electric_heater_power"),
)


@pytest.mark.parametrize("code", [5, 6, 10, 11])
def test_transient_answer_on_group_read_raises_without_fallback(code: int) -> None:
    """An answer for the endpoint fails the poll; it is never counted against a register."""
    transport = FakeModbusTransport(
        exception_reads={("input", 74, 4): IdmDeviceError("busy", exception_code=code)}
    )
    client = _make_client_with_transport(transport, max_retries=1)

    for _ in range(5):
        with pytest.raises(IdmDeviceError) as exc_info:
            asyncio.run(client.read_batch(list(_PV_GROUP)))
        assert exc_info.value.exception_code == code

    # Only the group was ever asked: one request per poll, no individual reads.
    assert transport.read_calls == [("input", 74, 4)] * 5
    assert not client._register_failures
    assert client.get_diagnostics().permanently_failed_registers == ()


def test_transient_answer_known_only_from_its_message_also_skips_the_fallback() -> None:
    """A transport that leaves the code in the message text is understood as well."""
    regs = [RegisterDef(1000, DataType.FLOAT, "outdoor_temp")]
    transport = FakeModbusTransport(
        exception_reads={
            ("input", 1000, 2): IdmDeviceError("Modbus read failed (exception_code=11)")
        }
    )
    client = _make_client_with_transport(transport, max_retries=1)

    with pytest.raises(IdmDeviceError):
        asyncio.run(client.read_batch(regs))

    assert transport.read_calls == [("input", 1000, 2)]
    assert client.get_diagnostics().permanently_failed_registers == ()


def test_register_specific_answer_still_falls_back_and_counts() -> None:
    """Server Device Failure (4) remains a statement about the register."""
    regs = [RegisterDef(1200, DataType.UCHAR, "flaky"), RegisterDef(1201, DataType.UCHAR, "steady")]
    failure = IdmDeviceError("failure", exception_code=4)
    transport = FakeModbusTransport(
        input_registers={1201: 7},
        exception_reads={("input", 1200, 2): failure, ("input", 1200, 1): failure},
    )
    client = _make_client_with_transport(transport, max_retries=1)

    for _ in range(3):
        assert asyncio.run(client.read_batch(regs)) == {"steady": 7}

    assert client._register_failures == {"flaky": 3}
    assert client.get_diagnostics().permanently_failed_registers == ("flaky",)
    # From now on the retired register is left out and the other one is read on its own.
    transport.read_calls.clear()
    assert asyncio.run(client.read_batch(regs)) == {"steady": 7}
    assert transport.read_calls == [("input", 1201, 1)]


def test_transient_answer_during_individual_fallback_aborts_without_counting() -> None:
    """A busy answer while isolating a failing register says nothing about the next one."""
    regs = [
        RegisterDef(1200, DataType.UCHAR, "broken"),
        RegisterDef(1201, DataType.UCHAR, "busy_now"),
    ]
    failure = IdmDeviceError("failure", exception_code=4)
    transport = FakeModbusTransport(
        exception_reads={
            ("input", 1200, 2): failure,
            ("input", 1200, 1): failure,
            ("input", 1201, 1): IdmDeviceError("busy", exception_code=6),
        }
    )
    client = _make_client_with_transport(transport, max_retries=1)

    with pytest.raises(IdmDeviceError) as exc_info:
        asyncio.run(client.read_batch(regs))

    assert exc_info.value.exception_code == 6
    assert client._register_failures == {"broken": 1}
    assert client.get_diagnostics().permanently_failed_registers == ()


class _OneBusyAnswerTransport(_OneLostAnswerTransport):
    """A healthy link on which exactly one request is answered with Server Device Busy."""

    async def _read(
        self, kind: str, registers: dict[int, int], address: int, count: int
    ) -> list[int]:
        if (kind, address, count) == self._unanswered and not self.lost:
            self.lost = True
            raise IdmDeviceError("Server Device Busy", exception_code=6)
        return await FakeModbusTransport._read(self, kind, registers, address, count)


@pytest.mark.parametrize(
    "unanswered",
    [
        ("input", 1350, 14),  # the batched flow-temperature read of circuits A-G
        ("input", 4122, 2),  # Navigator 10 power measurement
    ],
)
def test_detect_model_raises_when_a_probe_was_answered_for_the_endpoint(
    unanswered: tuple[str, int, int],
) -> None:
    """A busy answer is no statement about the register, so nothing may be concluded from it.

    Without the guard the probe counted as "register not implemented" and
    detection reported a plant with fewer circuits, or a Navigator Pro without
    its power-measurement block.
    """
    transport = _OneBusyAnswerTransport(unanswered)
    client = IdmModbusClient("127.0.0.1", max_retries=1, transport=transport)

    with pytest.raises(IdmConnectionError, match="model detection"):
        asyncio.run(client.detect_model())

    assert transport.lost is True
    assert client.model_info is None
