"""Synthetic schema regressions; no donated plant identifiers or readings."""

from __future__ import annotations

import json
from unittest.mock import AsyncMock

import pytest

from idm_heatpump.web import (
    IdmNavigator20WebClient,
    _looks_like_data_response,
    parse_navigator20_response,
    parse_navigator20_statistics_response,
)


def test_structured_temperatures_use_existing_sensor_names() -> None:
    payload = {
        "system": {"temperatures": {"hpout": "37.5", "hpin": "31.25"}},
        "out": -4.5,
        "header": {"myIDMID": "PRIVATE-EXAMPLE"},
        "hk": [
            {
                "hk": "B",
                "name": "Custom room title",
                "flow": {"temperatures": {"act": "28.75", "set": 35}},
                "room": {"temperatures": {"act": "19.25"}},
            }
        ],
    }
    values = parse_navigator20_response(json.dumps(payload))
    assert {name: value.numeric_value for name, value in values.items()} == {
        "flow_temperature": 37.5,
        "return_temperature": 31.25,
        "outside_air_temperature": -4.5,
        "flow_temp_HK_B": 28.75,
        "flow_setpoint_HK_B": 35,
        "room_temperature_HK_B": 19.25,
    }
    assert all(value.unit == "°C" for value in values.values())
    assert "PRIVATE-EXAMPLE" not in str(values)
    assert "Custom room title" not in str(values)
    assert _looks_like_data_response('{"system":{"temperatures":{"hpout":"37.5"}}}')


@pytest.mark.parametrize("value", [None, True, False, "---", "nan", "inf", [], {}])
def test_missing_and_nonfinite_temperatures_are_not_zero(value: object) -> None:
    assert parse_navigator20_response(json.dumps({"out": value})) == {}
    assert parse_navigator20_response('{"out":0}')["outside_air_temperature"].numeric_value == 0


def test_ambiguous_or_unknown_circuit_ids_are_not_assigned() -> None:
    entries = [
        {"hk": key, "flow": {"temperatures": {"act": 28}}}
        for key in ("A", "A", "A", "unknown", "AA", "a")
    ]
    assert parse_navigator20_response(json.dumps({"hk": entries})) == {}


def test_read_back_verified_nav20_temperature_setpoints() -> None:
    payload = {
        "freshwater": {"temperatures": {"boost": {"id": "FW048", "param": "FW048", "value": 62}}},
        "hk": [
            {
                "hk": "A",
                "temperatures": {
                    "cool": {
                        "normal": {"id": "HKA50", "param": "HKA50", "value": "22.5"},
                        "eco": {"param": "HKA51", "value": 26},
                    },
                },
            },
            {"hk": "B", "temperatures": {"cool": {"normal": {"param": "HKB50", "value": 24}}}},
        ],
        "quickinfo": {"hk": [{"name": "unverified circuit", "humidity": 50, "mode": 0}]},
    }
    values = parse_navigator20_response(json.dumps(payload))
    assert {
        key: (value.raw_key, value.numeric_value, value.unit) for key, value in values.items()
    } == {
        "nav20_dhw_boost_target": ("FW048", 62, "°C"),
        "nav20_hc_a_cooling_normal_setpoint": ("HKA50", 22.5, "°C"),
        "nav20_hc_a_cooling_eco_setpoint": ("HKA51", 26, "°C"),
    }
    payload["hk"].append({"hk": "A"})
    assert set(parse_navigator20_response(json.dumps(payload))) == {"nav20_dhw_boost_target"}


@pytest.mark.parametrize(
    "setting",
    [
        {"param": "FW048"},
        {"param": "OTHER", "value": 65},
        {"param": "FW048", "id": "OTHER", "value": 65},
        {"param": "FW048", "value": True},
        {"param": "FW048", "value": "nan"},
        {"param": "FW048", "value": 0},
        {"param": "FW048", "value": 76},
    ],
)
def test_invalid_boost_targets_are_unavailable(setting: dict[str, object]) -> None:
    assert not parse_navigator20_response(
        json.dumps({"freshwater": {"temperatures": {"boost": setting}}})
    )


def test_legacy_html_and_json_embedded_html_remain_supported() -> None:
    table = "<table><tr><td>B33</td><td>37.5 °C</td></tr></table>"
    for text in (table, json.dumps({"settings": table})):
        value = parse_navigator20_response(text)["flow_temperature"]
        assert value.numeric_value == 37.5
        assert value.unit == "°C"


@pytest.mark.parametrize(
    "unit,factor", [("h", 1), ("min", 1 / 60), ("Wh", 0.001), ("kWh", 1), ("MWh", 1000)]
)
def test_version_two_statistics_keep_scaling_and_legacy_keys(unit: str, factor: float) -> None:
    body = {
        "unitTotal": unit,
        "total": [
            {"name": "Heizen", "value": 120},
            {"name": "Kühlen", "value": 0},
            {"name": "Warmwasser", "value": 30},
        ],
    }
    kind = "runtime" if unit in ("h", "min") else "genheat"
    old = parse_navigator20_statistics_response(json.dumps(body), kind)
    new = parse_navigator20_statistics_response(json.dumps({"version": 2, "data": body}), kind)
    assert new == old
    assert new[f"stat_{kind}_total_heating"].numeric_value == 120 * factor
    assert new[f"stat_{kind}_total_cooling"].numeric_value == 0


@pytest.mark.asyncio
async def test_read_data_uses_the_json_parser(monkeypatch: pytest.MonkeyPatch) -> None:
    client = IdmNavigator20WebClient("192.0.2.10", "example-pin", session=object())
    client._data_paths = ("/data/heatpump.php",)
    request = AsyncMock(return_value='{"system":{"temperatures":{"hpout":"37.5"}}}')
    monkeypatch.setattr(client, "_request_text", request)
    result = await client.read_data(include_raw=True)
    assert result.values["flow_temperature"].numeric_value == 37.5
    assert "/data/heatpump.php" in result.raw_responses
    request.assert_awaited_once_with("GET", "/data/heatpump.php")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "room_id, configured",
    [("ZR0102NAME", True), ("ZR1008NAME", True), ("ZR0000NAME", False), ("", False)],
)
async def test_pro_zone_evidence_is_separate_from_http_generation(
    room_id: str, configured: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    room = {"edesc": "_ZRNAME", "id": room_id, "value": "Private room"}
    group = {"edesc": "_NAVIGATOR_PRO", "items": [room] if room_id else []}
    labels = {"edesc": "_HC_ROOM_DESCRIPTION", "items": [group]}
    settings = [{"edesc": "_GENERAL_SETTINGS", "items": [labels], "name": "Navigator Pro"}]
    circuits = [
        {"hk": "A", "flow": {"temperatures": {"act": "34.5", "set": "33.0"}}},
        {"hk": "C", "flow": {"temperatures": {"act": "28", "set": "27.5"}}},
    ]
    client = IdmNavigator20WebClient("192.0.2.10", "example-pin", session=object())
    client._data_paths = ("/data/settings.php", "/data/heatpump.php")
    frames = [json.dumps(settings), json.dumps({"hk": circuits})]
    monkeypatch.setattr(client, "_request_text", AsyncMock(side_effect=frames))
    data = await client.read_data(include_raw=False)
    assert data.navigator_pro_zones_observed is configured
    assert data.navigator_version == "Navigator 2.0"
    assert not data.raw_responses and "Private room" not in repr(data)
    assert data.get_numeric("flow_temp_HK_A") == 34.5
    assert data.get_numeric("flow_setpoint_HK_A") == 33
    assert data.get_numeric("flow_setpoint_HK_C") == 27.5
    assert data.get_numeric("flow_setpoint_HK_B") is None
    assert "nav20_dhw_boost_target" not in data.values
    assert "nav20_hc_a_cooling_normal_setpoint" not in data.values


@pytest.mark.parametrize("target", [True, "NaN", -327.68, 65535, None])
def test_unusable_or_ambiguous_flow_targets_are_not_bridged(target: object) -> None:
    circuit = {"hk": "A", "flow": {"temperatures": {"set": target}}}
    valid = {"hk": "A", "flow": {"temperatures": {"set": 30}}}
    for circuits in ([circuit], [valid, circuit]):
        assert "flow_setpoint_HK_A" not in parse_navigator20_response(json.dumps({"hk": circuits}))


def test_http_readbacks_keep_dhw_and_heat_targets_separate() -> None:
    heat = {
        "normal": {"id": "HKA04", "param": "HKA04", "value": "20.5"},
        "eco": {"id": "HKA05", "param": "HKA05", "value": 17},
    }
    circuit = {"hk": "A", "temperatures": {"heat": heat}}
    desired = {"id": "FW030", "param": "FW030", "value": 49}
    payload = {"hk": [circuit], "freshwater": {"temperatures": {"desired": desired}}}
    parsed = parse_navigator20_response(json.dumps(payload))
    assert {k: v.numeric_value for k, v in parsed.items()} == {
        "nav20_dhw_setpoint": 49,
        "nav20_hc_a_heat_normal_setpoint": 20.5,
        "nav20_hc_a_heat_eco_setpoint": 17,
    }
    desired["id"] = "FW048"
    heat["normal"]["param"] = "HKA50"
    heat["eco"]["value"] = 26
    assert not parse_navigator20_response(json.dumps(payload))


def test_scoped_settings_temperatures_and_output_direction() -> None:
    def table(section: str, code: str, value: str, unit: str = "°C") -> dict[str, str]:
        return {
            "id": section,
            "value": f"<tr><td>{code}</td><td>Label</td><td>{value}</td><td>{unit}</td></tr>",
        }

    tables = [
        table("INFOAIN", "B43", "8,5"),
        table("INFOAIN", "B36", "5"),
        table("INFOAIN", "B73", "-327"),
        table("INFOAIN", "B75", "1", "%"),
        table("INFODOUT", "M15", "0", ""),
        table("INFODIN", "M15", "1", ""),
        table("INFOAOUT", "M16", "1", "%"),
    ]
    payload = [
        {"edesc": "_INFORMATIONS", "items": [{"edesc": "_INPUTS_OUTPUTS_INFO", "items": tables}]},
        {
            "edesc": "_SOLAR",
            "items": [
                {"param": "SC002", "id": "HPSC002", "value": 2},
                {"param": "SC006", "id": "HPSC006", "value": 74},
                {"param": "SC007", "id": "HPSC006", "value": 80},
                {"param": "SC133", "id": "HPSC133", "value": 61},
            ],
        },
    ]
    values = parse_navigator20_response(json.dumps(payload))
    assert {k: v.numeric_value for k, v in values.items()} == {
        "nav20_heat_source_inlet_temp": 8.5,
        "nav20_heat_source_outlet_temp": 5,
        "nav20_groundwater_pump_output": 0,
        "nav20_solar_mode": 2,
        "nav20_solar_dhw_max": 74,
    }
    tables.append(table("INFOAIN", "B43", "6"))
    assert "nav20_heat_source_inlet_temp" not in parse_navigator20_response(json.dumps(payload))


def test_dhw_thresholds_do_not_infer_tapping_target_or_source_direction() -> None:
    data = {
        "system": {"temperatures": {"srcin": 1, "srcout": 4}},
        "freshwater": {
            "temperatures": {
                "loadmin": {"id": "FW027", "param": "FW027", "value": 41},
                "loadmax": {"id": "FW028", "param": "FW028", "value": 53},
            }
        },
    }
    assert {
        k: v.numeric_value for k, v in parse_navigator20_response(json.dumps(data)).items()
    } == {"nav20_dhw_charge_on_temp": 41, "nav20_dhw_charge_off_temp": 53}
