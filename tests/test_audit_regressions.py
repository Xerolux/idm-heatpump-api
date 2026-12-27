"""Regression tests for client, web, and sdlog bug fixes."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest

from idm_heatpump.client import IdmModbusClient
from idm_heatpump.registers import DataType, RegisterDef, RegisterType
from idm_heatpump.sdlog import _day_from_name
from idm_heatpump.web import (
    IdmNavigator10WebClient,
    _optional_float,
    parse_navigator_setting_parameter,
)
from tests.fake_modbus import FakeModbusTransport


@pytest.mark.parametrize("bad_timeout", [0, -1.0, float("nan"), float("inf"), float("-inf")])
def test_client_rejects_invalid_timeout(bad_timeout: float) -> None:
    with pytest.raises(ValueError, match="timeout"):
        IdmModbusClient("127.0.0.1", timeout=bad_timeout, transport=FakeModbusTransport())


@pytest.mark.parametrize(
    "datatype",
    [DataType.UCHAR, DataType.INT8, DataType.INT16, DataType.UINT16],
)
@pytest.mark.parametrize("bad_value", [float("nan"), float("inf"), float("-inf")])
def test_encode_value_integer_types_reject_nonfinite(
    datatype: DataType,
    bad_value: float,
) -> None:
    client = IdmModbusClient("127.0.0.1", transport=FakeModbusTransport())
    reg = RegisterDef(
        address=1000,
        name="test_int",
        datatype=datatype,
        register_type=RegisterType.HOLDING,
        writable=True,
    )
    with pytest.raises(ValueError, match="NaN/Inf"):
        client.encode_value(bad_value, reg)


def test_validate_write_allowed_accepts_scaled_integer_register() -> None:
    client = IdmModbusClient("127.0.0.1", transport=FakeModbusTransport())
    reg = RegisterDef(
        address=1000,
        name="scaled_int",
        datatype=DataType.INT16,
        register_type=RegisterType.HOLDING,
        multiplier=0.1,
        writable=True,
    )
    client._validate_write_allowed(reg, 21.5)


@pytest.mark.asyncio
async def test_try_reconnect_handles_oserror_without_aborting() -> None:
    transport = FakeModbusTransport()
    transport.close = AsyncMock(side_effect=OSError("socket reset"))  # type: ignore[method-assign]
    client = IdmModbusClient("127.0.0.1", transport=transport)
    await client._try_reconnect()


@pytest.mark.asyncio
async def test_read_group_handles_struct_error_as_decode_error() -> None:
    transport = FakeModbusTransport()
    await transport.connect()
    # Return an out-of-range 16-bit word that triggers struct.error in pack("<HH", ...)
    transport.read_input_registers = AsyncMock(return_value=[70000, 0])  # type: ignore[method-assign]
    client = IdmModbusClient("127.0.0.1", transport=transport)
    reg = RegisterDef(
        address=1000,
        name="bad_float",
        datatype=DataType.FLOAT,
        register_type=RegisterType.INPUT,
    )
    data = await client.read_batch([reg])
    assert "bad_float" not in data


@pytest.mark.parametrize(
    "raw",
    [float("nan"), float("inf"), float("-inf"), "NaN", "inf", "-Infinity", True, False],
)
def test_optional_float_rejects_nonfinite_and_bool(raw: object) -> None:
    assert _optional_float(raw) is None


def test_parse_navigator_setting_parameter_ignores_bool_default_and_value() -> None:
    param = parse_navigator_setting_parameter(
        '{"settingDetail": {"id": "42", "name": "TEST", "value": true, "def": false}}'
    )
    assert param.value is None
    assert param.default is None


@pytest.mark.asyncio
async def test_nav10_ws_closes_on_cancelled_receive() -> None:
    client = IdmNavigator10WebClient("127.0.0.1", pin="1234")
    fake_ws = MagicMock()
    fake_ws.closed = False
    fake_ws.send_json = AsyncMock()
    fake_ws.receive = AsyncMock(side_effect=asyncio.CancelledError())
    fake_ws.close = AsyncMock()
    client._ws = fake_ws

    with pytest.raises(asyncio.CancelledError):
        await client._send_json_and_receive_text_once({"controller": "status"})

    fake_ws.close.assert_awaited_once()
    assert client._ws is None


@pytest.mark.parametrize("bad_name", ["notes.mal", "20260101.mal", "abcdef.mal", ".mal"])
def test_sdlog_day_from_name_rejects_invalid_stems(bad_name: str) -> None:
    with pytest.raises(ValueError, match="Expected YYMMDD filename"):
        _day_from_name(bad_name)
