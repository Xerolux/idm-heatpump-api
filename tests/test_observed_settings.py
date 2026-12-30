"""Synthetic menu response regressions without service access."""

import json
from unittest.mock import AsyncMock, patch

import pytest

from idm_heatpump.web import (
    IdmNavigator10WebClient,
    IdmWebSettingItem,
    IdmWebSettingPage,
    IdmWebSettingsTree,
)


@pytest.mark.asyncio
async def test_observed_setting_scope_and_equipment() -> None:
    client = IdmNavigator10WebClient("localhost", "test")
    records = [
        ("HOTWATER_CHARGE", "HOTWATER_MIN_TEMP", "FW027", "int", 41),
        ("HOTWATER_CHARGE", "HOTWATER_MAX_TEMP", "FW028", "int", 52),
        ("HEATING_CIRCUIT_C", "HC_C_MODE", "HKC01", "chooselist", 2),
        ("HEATING_CIRCUIT_C", "HC_ROOM_TEMP_HEATING", "HKC04", "float", 21.5),
        ("HEATING_CIRCUIT_C", "HC_ROOM_TEMP_HEATING_ECO", "HKC05", "float", 18),
        ("CONFIGURATION", "HEAT_METER", "CF030", "chooselist", 1),
        ("CONFIGURATION", "ELECTRIC_METER", "SSYSSMZ", "bool", True),
        ("CONFIGURATION", "COOLING_TYPE", "CF003", "chooselist", 0),
        ("CONFIGURATION", "HEAT_PUMP_TYPE", "CF110", "chooselist", 123),
    ]
    pages = []
    answers = []
    for i, (page, name, code, kind, value) in enumerate(records):
        item = IdmWebSettingItem(str(i), "N2_" + name, "iparam" if kind == "bool" else "hparam")
        pages.append(IdmWebSettingPage(str(i), "N2_" + page, (item,)))
        answers.append(
            json.dumps(
                {
                    "settingDetail": {
                        "id": str(i),
                        "name": item.name,
                        "param": code,
                        "type": kind,
                        "unit": "N2_GRAD",
                        "value": value,
                    }
                }
            )
        )
    with (
        patch.object(
            client, "read_settings_tree", AsyncMock(return_value=IdmWebSettingsTree(tuple(pages)))
        ),
        patch.object(client, "_send_json_and_receive_text", AsyncMock(side_effect=answers)) as send,
    ):
        assert await client.read_observed_settings() == {r[2]: float(r[4]) for r in records}
        assert all(
            call.args[0]
            == {"controller": "setting", "command": "detail", "data": {"settingId": str(i)}}
            for i, call in enumerate(send.call_args_list)
        )
    with (
        patch.object(
            client,
            "read_settings_tree",
            AsyncMock(return_value=IdmWebSettingsTree(tuple(pages + pages))),
        ),
        patch.object(client, "_send_json_and_receive_text", AsyncMock()) as send,
    ):
        assert not await client.read_observed_settings()
        send.assert_not_called()
    wrong = [
        answers[0].replace("41", "60"),
        answers[1],
        answers[2].replace("HKC01", "HKA01"),
        answers[3].replace("21.5", "true"),
        answers[4].replace("N2_GRAD", "V"),
        "{}",
        answers[6].replace("true", "1"),
        "malformed",
        answers[8].replace("123", "-1"),
    ]
    with (
        patch.object(
            client, "read_settings_tree", AsyncMock(return_value=IdmWebSettingsTree(tuple(pages)))
        ),
        patch.object(client, "_send_json_and_receive_text", AsyncMock(side_effect=wrong)),
    ):
        assert await client.read_observed_settings() == {}
