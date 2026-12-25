"""Check the read-only, allowlisted inspection boundary."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from idm_heatpump import inspect_session as console
from idm_heatpump.web import IdmWebSettingItem, IdmWebSettingPage, IdmWebSettingsTree


def fixture_client():
    client = Mock()
    client.read_status_overview = AsyncMock(return_value=SimpleNamespace(userlevel=0))
    client.read_notifications = AsyncMock(return_value=SimpleNamespace(current=[]))
    client.read_setting_overview = AsyncMock(return_value=IdmWebSettingPage("-1"))
    items = tuple(
        IdmWebSettingItem(str(i), name, "hparam")
        for i, name in enumerate((*console.NAMES, "SYSLPIN"))
    )
    client.read_settings_tree = AsyncMock(
        return_value=IdmWebSettingsTree(pages=(IdmWebSettingPage("-1", items=items),))
    )
    client.read_setting_parameter = AsyncMock(
        side_effect=[
            SimpleNamespace(setting_id="0", name=console.NAMES[0], value=-5),
            SimpleNamespace(setting_id="1", name="SYSLPIN", value=123),
            SimpleNamespace(setting_id="2", name=console.NAMES[2], value="private"),
        ]
    )
    client.close = AsyncMock()
    return client


def test_allowlist_and_redaction():
    client = fixture_client()
    result = asyncio.run(console.snapshot(client))
    assert result["numeric_values"] == {console.NAMES[0]: -5}
    assert [c.args for c in client.read_setting_parameter.await_args_list] == [
        ("0",),
        ("1",),
        ("2",),
    ]
    assert all(c[0].startswith("read_") for c in client.mock_calls)


@pytest.mark.parametrize("level,active", [(4, False), (None, False), (0, True)])
def test_stop_before_walk(level, active):
    client = fixture_client()
    client.read_status_overview.return_value.userlevel = level
    if active:
        client.read_notifications.return_value.current = [SimpleNamespace(code="20005")]
    result = asyncio.run(console.snapshot(client))
    assert result["message_20005"] is active
    client.read_settings_tree.assert_not_awaited()


def test_truncated():
    client = fixture_client()
    client.read_settings_tree.return_value = IdmWebSettingsTree(truncated=True)
    assert asyncio.run(console.snapshot(client))["truncated"]
    client.read_setting_parameter.assert_not_awaited()


def test_failure_closes_and_redacts(monkeypatch, capsys):
    client = fixture_client()
    client.read_status_overview.side_effect = RuntimeError("private")
    monkeypatch.setattr(console, "IdmNavigator10WebClient", lambda *args: client)
    monkeypatch.setattr(
        console.sys, "argv", ["inspect", str(console.ipaddress.IPv4Address(0x0A000001))]
    )
    monkeypatch.setattr(console.getpass, "getpass", lambda prompt: "private")
    assert console.main() == 1
    client.close.assert_awaited_once()
    assert "private" not in str(capsys.readouterr())


@pytest.mark.parametrize("final_level", [0, 2])
def test_preopened_session_only(final_level):
    client = fixture_client()
    client.read_status_overview.side_effect = [
        SimpleNamespace(userlevel=2),
        SimpleNamespace(userlevel=final_level),
    ]
    client.read_notifications.return_value.current = [SimpleNamespace(code="20005")]
    item = IdmWebSettingItem("77", console.SERVICE_NAMES[0], "hparam")
    client.read_settings_tree.return_value = IdmWebSettingsTree(
        pages=(IdmWebSettingPage("-1", items=(item,)),)
    )
    client.read_setting_parameter.side_effect = [
        SimpleNamespace(setting_id="77", name=item.name, value=10)
    ]
    result = asyncio.run(console.snapshot(client, service=True))
    if final_level == 2:
        assert result["numeric_values"] == {item.name: 10}
    else:
        assert result == {"session_changed": True}
    assert all(c[0].startswith("read_") for c in client.mock_calls)


@pytest.mark.parametrize("level", [0, 2, 4])
def test_no_active_technician_message(level):
    client = fixture_client()
    client.read_status_overview.return_value.userlevel = level
    result = asyncio.run(console.snapshot(client, service=True))
    assert "numeric_values" not in result
    client.read_settings_tree.assert_not_awaited()


def technician_fixture(monkeypatch):
    from idm_heatpump import technician as tech

    client = fixture_client()
    client.read_status_overview.side_effect = [SimpleNamespace(userlevel=v) for v in (0, 2, 2, 2)]
    client.read_notifications.side_effect = [SimpleNamespace(current=[])] + [
        SimpleNamespace(current=[SimpleNamespace(code="20005")]) for _ in range(3)
    ]
    client.read_setting_overview.return_value = IdmWebSettingPage(
        "-1", items=(IdmWebSettingItem("45", "N2_CODE_ENTRY_EXPERT", "action"),)
    )
    client.read_settings_tree.return_value = IdmWebSettingsTree(
        pages=(
            IdmWebSettingPage(
                "7",
                "N2_GENERAL_SETTINGS",
                (
                    IdmWebSettingItem("99", "N2_MIN_DWELL_TIME_COMPRESSOR", "hparam"),
                    IdmWebSettingItem("101", "SYSLPIN", "iparam"),
                    IdmWebSettingItem("102", "N2_DISPLAY_TIMEOUT", "action"),
                ),
            ),
        )
    )
    client._send_json_and_receive_text = AsyncMock(
        side_effect=[
            '{"settingSave":{"note":{"type":"success"}}}',
            '{"settingDetail":{"id":"99","name":"N2_MIN_DWELL_TIME_COMPRESSOR","value":10}}',
        ]
    )
    monkeypatch.setattr(tech, "IdmNavigator10WebClient", lambda *a: client)
    monkeypatch.setattr(tech.asyncio, "sleep", AsyncMock())
    return client


def run_technician():
    from idm_heatpump.technician import read_technician_snapshot

    return asyncio.run(
        read_technician_snapshot(
            str(console.ipaddress.IPv4Address(0x0A000001)), "test-network", technician_code="00000"
        )
    )


def test_only_sign_in_and_allowlisted_detail(monkeypatch):
    client = technician_fixture(monkeypatch)
    report = run_technician()
    assert report["manual_sign_out_required"] is True
    assert report["readings"] == {"N2_GENERAL_SETTINGS": {"N2_MIN_DWELL_TIME_COMPRESSOR": 10}}
    assert [c.args[0] for c in client._send_json_and_receive_text.await_args_list] == [
        {"controller": "setting", "command": "save", "data": {"settingId": "45", "value": "00000"}},
        {"controller": "setting", "command": "detail", "data": {"settingId": "99"}},
    ]
    client.acknowledge_notification.assert_not_called()
    client.close.assert_awaited_once()


@pytest.mark.parametrize("reason", ["timeout", "declined", "other_action", "active", "changed"])
def test_fail_closed_no_replay(monkeypatch, reason):
    from idm_heatpump.technician import InspectionError

    client = technician_fixture(monkeypatch)
    if reason == "timeout":
        client._send_json_and_receive_text.side_effect = TimeoutError("secret")
    if reason == "declined":
        client._send_json_and_receive_text.side_effect = [
            '{"settingSave":{"note":{"type":"danger","text":"secret"}}}'
        ]
    if reason == "other_action":
        client.read_setting_overview.return_value = IdmWebSettingPage(
            "-1", items=(IdmWebSettingItem("45", "N2_SYSTEM_REBOOT", "action"),)
        )
    if reason == "active":
        client.read_status_overview.side_effect = [SimpleNamespace(userlevel=2)]
    if reason == "changed":
        client.read_status_overview.side_effect = [
            SimpleNamespace(userlevel=v) for v in (0, 2, 2, 0)
        ]
    with pytest.raises(InspectionError) as err:
        run_technician()
    assert "secret" not in str(err.value)
    assert err.value.__context__ is None
    calls = client._send_json_and_receive_text.await_args_list
    assert sum(c.args[0]["command"] == "save" for c in calls) == int(
        reason not in ("active", "other_action")
    )
    client.close.assert_awaited_once()


def test_filter_values():
    from idm_heatpump.technician import _filtered_value

    assert _filtered_value("N2_MODBUSTCP", False) is False
    assert _filtered_value("N2_LANGUAGE", "de") == "de"
    assert _filtered_value("N2_EVU_PROGRAM", "0" * 48) == "0" * 48
    assert _filtered_value("N2_EVU_PROGRAM", "private") is None
    assert _filtered_value("N2_LANGUAGE", float("nan")) is None
