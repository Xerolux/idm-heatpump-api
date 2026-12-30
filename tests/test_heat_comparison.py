"""Heating counter comparisons with synthetic totals."""

import json
from unittest.mock import AsyncMock

import pytest

from idm_heatpump.heat_comparison import compare_heat
from idm_heatpump.web import IdmNavigator20WebClient


def test_gains():
    start = dict(
        web=100, modbus=80, defrost=2, analytics=4, electric=1, heating=2, heating_electric=1
    )
    end = dict(
        web=112, modbus=90, defrost=3, analytics=13, electric=4, heating=10, heating_electric=3
    )
    result = compare_heat(end, start)
    assert result["web_vs_modbus_pct"] == 20
    assert result["analytics_vs_modbus_pct"] == -10
    assert result["defrost_kwh"] == 1
    assert result["analytics_cop"] == 3 and result["heating_cop"] == 4
    assert compare_heat(dict(total=20, meter=19))["meter_vs_total_pct"] == -5
    assert compare_heat(dict(web=True, modbus=float("inf"), defrost=-1)) == {}
    assert compare_heat(dict(web=1, modbus=80), start) == {"modbus_kwh": 0}
    assert "web_vs_modbus_pct" not in compare_heat(dict(web=1, modbus=0))


@pytest.mark.asyncio
async def test_nav20_pro_mixed_limits(monkeypatch):
    rooms = [
        {
            "edesc": "_ZRNAME",
            "id": f"ZR{1 + i // 6:02}{1 + i % 6:02}NAME",
            "value": "Room",
            "min": 0 if i % 2 else "0",
            "max": "55" if i % 2 else 55.0,
        }
        for i in range(11)
    ]
    group = {"edesc": "_NAVIGATOR_PRO", "items": rooms}
    settings = [
        {
            "edesc": "_GENERAL_SETTINGS",
            "items": [{"edesc": "_HC_ROOM_DESCRIPTION", "items": [group]}],
        }
    ]
    client = IdmNavigator20WebClient("192.0.2.10", "example-pin", session=object())
    client._data_paths = ("/data/settings.php", "/data/heatpump.php")
    temps = {
        k: dict(id=id_, param=id_, value=v)
        for k, id_, v in [("loadmin", "FW027", 40), ("loadmax", "FW028", 52)]
    }
    frames = [json.dumps(settings), json.dumps({"freshwater": {"temperatures": temps}})]
    monkeypatch.setattr(client, "_request_text", AsyncMock(side_effect=frames))
    data = await client.read_data(include_raw=False)
    assert data.navigator_pro_zones_observed and data.navigator_version == "Navigator 2.0"
    assert data.get_numeric("nav20_dhw_charge_on_temp") == 40
    assert data.get_numeric("nav20_dhw_charge_off_temp") == 52
