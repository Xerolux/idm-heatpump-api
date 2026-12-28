"""Value semantics of the Smart Grid status (register 90).

The official Navigator 10 table documents four traffic-light states for
register 90: 0 Red, 1 Yellow, 2 Green, 4 Supergreen.

A field report (idm-heatpump-hass#894, Navigator 10, firmware
``T_NAV10_20.24-2612-g4a01f6db0``) showed a controller answering 255 for as
long as the utility lock program EVU002 is enabled, with and without lock
windows. 255 is the UCHAR "no value" sentinel, not a fifth state: the
technical guide (iDM 812184, section 3.1) derives the traffic light from two
digital inputs, an active utility lock included, so a lock would read Red (0).
The validated poll must therefore pass 255 like ``variable_input``'s sentinel
instead of rejecting it as ``not_in_enum`` on every read, while every other
undocumented value stays rejected.
"""

from __future__ import annotations

import pytest

from idm_heatpump.client import DataType, IdmModbusClient, IdmModelInfo, RegisterType
from idm_heatpump.const import (
    MODEL_NAVIGATOR_10,
    MODEL_NAVIGATOR_17,
    MODEL_NAVIGATOR_20,
    MODEL_NAVIGATOR_PRO,
    SMART_GRID_OPTIONS,
)
from idm_heatpump.registers import build_register_map

from .fake_modbus import FakeModbusTransport

#: Controller families that serve the Smart Grid status at address 90.
_ADDRESS_90_MODELS = [MODEL_NAVIGATOR_20, MODEL_NAVIGATOR_10, MODEL_NAVIGATOR_PRO]


def _model_info(model: str) -> IdmModelInfo:
    return IdmModelInfo(model, ["A"], 0, False, False, False, False)


def test_smart_grid_enum_matches_official_table() -> None:
    reg = build_register_map(model_info=_model_info(MODEL_NAVIGATOR_10))["smart_grid_status"]
    assert SMART_GRID_OPTIONS == {0: "Red", 1: "Yellow", 2: "Green", 4: "Supergreen"}
    assert (reg.address, reg.datatype, reg.register_type) == (
        90,
        DataType.UCHAR,
        RegisterType.INPUT,
    )
    assert reg.enum_options == SMART_GRID_OPTIONS
    assert reg.writable is False
    # 255 is not a state: it must not appear among the documented options.
    assert 255 not in reg.enum_options


@pytest.mark.asyncio
@pytest.mark.parametrize("model", _ADDRESS_90_MODELS)
@pytest.mark.parametrize("state", [0, 1, 2, 4])
async def test_traffic_lights_survive_validated_poll(model: str, state: int) -> None:
    reg = build_register_map(model_info=_model_info(model))["smart_grid_status"]
    transport = FakeModbusTransport(input_registers={90: state})
    client = IdmModbusClient("127.0.0.1", transport=transport)

    assert await client.read_batch([reg]) == {"smart_grid_status": state}
    assert client.get_register_outcomes()["smart_grid_status"]["status"] == "ok"


@pytest.mark.asyncio
@pytest.mark.parametrize("model", _ADDRESS_90_MODELS)
async def test_no_value_sentinel_passes_validation(model: str) -> None:
    """A controller with the utility lock program enabled answers 255."""
    reg = build_register_map(model_info=_model_info(model))["smart_grid_status"]
    transport = FakeModbusTransport(input_registers={90: 255})
    client = IdmModbusClient("127.0.0.1", transport=transport)

    assert reg.sentinel_values == (255,)
    assert 255 in reg.effective_sentinel_values
    assert await client.read_batch([reg]) == {"smart_grid_status": 255}
    assert client.get_register_outcomes()["smart_grid_status"]["status"] == "ok"
    assert IdmModbusClient._suspect_reason(reg, 255) is None


@pytest.mark.asyncio
@pytest.mark.parametrize("model", _ADDRESS_90_MODELS)
@pytest.mark.parametrize("value", [3, 5, 254])
async def test_other_undocumented_values_stay_rejected(model: str, value: int) -> None:
    """Only the declared sentinel passes; the enum is not widened."""
    reg = build_register_map(model_info=_model_info(model))["smart_grid_status"]
    transport = FakeModbusTransport(input_registers={90: value})
    client = IdmModbusClient("127.0.0.1", transport=transport)

    assert IdmModbusClient._suspect_reason(reg, value) == "not_in_enum"
    assert await client.read_batch([reg]) == {}
    assert client.get_register_outcomes()["smart_grid_status"]["status"] == "suspect"


def test_navigator_17_register_is_unchanged() -> None:
    """The 1.x family serves its own word at 1523 with a 0..3 range."""
    legacy = build_register_map(model_info=_model_info(MODEL_NAVIGATOR_17))["smart_grid_status"]
    assert legacy.address == 1523
    assert legacy.datatype == DataType.UINT16
    assert legacy.sentinel_values == ()
    assert IdmModbusClient._suspect_reason(legacy, 255) == "above_max"
