"""Tests for optional IDM local web interface parsing."""

from __future__ import annotations

import asyncio
import json

import pytest

from idm_heatpump.web import (
    DEFAULT_NAVIGATOR10_REQUEST_DELAY,
    DEFAULT_NAVIGATOR20_PATHS,
    WEB_VALUE_DESCRIPTIONS,
    IdmNavigator10WebClient,
    IdmNavigator20WebClient,
    IdmWebAuthenticationError,
    IdmWebConnectionError,
    IdmWebData,
    IdmWebError,
    IdmWebPinRejectedError,
    IdmWebProtocolError,
    IdmWebResponseError,
    IdmWebTimeoutError,
    IdmWebValue,
    IdmWebWebSocketError,
    _extract_csrf_token,
    _is_ip_literal,
    _looks_like_data_response,
    create_optional_navigator10_web_client,
    create_optional_navigator20_web_client,
    parse_idm_html_table_values,
    parse_navigator_notifications_response,
    parse_navigator_setting_response,
    parse_navigator_statistic_response,
    web_pin_configured,
)

NAV10_SENSOR_HTML = """
<table>
<tr><td>B32</td><td>Außentemperatur</td><td>21.7°C</td></tr>
<tr><td>B71</td><td>Heißgastemperatur</td><td>31.0°C</td></tr>
<tr><td>B78</td><td>Verdampferdruck</td><td>7.9bar</td></tr>
<tr><td>B86</td><td>Kondensatordruck</td><td>7.9bar</td></tr>
<tr><td> </td><td>Platinentemperatur</td><td>28.7°C</td></tr>
<tr><td> </td><td>Batteriespannung Zentraleinheit</td><td>3.00V</td></tr>
<tr><td>B2</td><td>Durchfluss</td><td>0.0l/min</td></tr>
<tr><td>B5</td><td>Taupunktwächter Heizkreis A</td><td>1</td><td></td></tr>
<tr><td>B51</td><td>Vorlauftemperatur HK A</td><td>27.6</td><td>°C</td></tr>
<tr><td>B54</td><td>Vorlauftemperatur HK D</td><td>26.8</td><td>°C</td></tr>
<tr><td>B61</td><td>Raumtemperatur HK A</td><td>22.5</td><td>°C</td></tr>
<tr><td>B64</td><td>Raumtemperatur HK D</td><td>21.8</td><td>°C</td></tr>
<tr><td>Modell</td><td></td><td>iDM ALM 6-15</td></tr>
<tr><td>Laufzeit Stufe&nbsp;1</td><td>24.5h</td></tr>
<tr><td>myIDMID</td><td>m123@example</td></tr>
<tr><td></td><td>Wärmemenge Zapfung</td><td>1653.1</td><td>kWh</td></tr>
<tr><td></td><td>Wärmemenge Zirkulation</td><td>4384.7</td><td>kWh</td></tr>
<tr><td>M124</td><td>Zwischenkreispumpe</td><td>Unterbrechung</td><td>V</td></tr>
</table>
"""


def test_parse_idm_html_table_values_maps_known_values() -> None:
    values = parse_idm_html_table_values(NAV10_SENSOR_HTML)

    assert values["outside_air_temperature"].numeric_value == 21.7
    assert values["outside_air_temperature"].unit == "°C"
    assert values["hotgas_temperature"].value == "31.0°C"
    assert values["verdamper_pressure"].value == "7.9bar"
    assert values["condenser_pressure"].value == "7.9bar"
    assert values["board_temperature"].value == "28.7°C"
    assert values["battery_voltage_central_unit"].numeric_value == 3.0
    assert values["flowmeter"].unit == "l/min"
    assert values["dewpoint_humidity_alarm"].value == "1"
    assert values["heatpump_model"].value == "iDM ALM 6-15"
    assert values["runtime_stage_1_hours"].value == "24.5h"
    assert values["myidm_id"].value == "m123@example"
    assert values["hotwater_tapping_heat_quantity"].value == "1653.1kWh"
    assert values["hotwater_tapping_heat_quantity"].numeric_value == 1653.1
    assert values["hotwater_tapping_heat_quantity"].unit == "kWh"
    assert values["hotwater_circulation_heat_quantity"].value == "4384.7kWh"
    # Heating-circuit flow temperatures (A+D, verified live Nav10 ALM).
    assert values["flow_temp_HK_A"].numeric_value == 27.6
    assert values["flow_temp_HK_A"].unit == "°C"
    assert values["flow_temp_HK_D"].numeric_value == 26.8
    assert values["flow_temp_HK_D"].unit == "°C"
    # Heating-circuit room temperatures (A+D, verified live Nav10 ALM).
    assert values["room_temperature_HK_A"].numeric_value == 22.5
    assert values["room_temperature_HK_A"].unit == "°C"
    assert values["room_temperature_HK_D"].numeric_value == 21.8
    assert values["room_temperature_HK_D"].unit == "°C"


def test_parse_idm_html_table_values_maps_dual_label_flow_and_return() -> None:
    """Navigator 10 ALM systems with intermediate loop report B33/B113 and B34/B114."""
    html = """
    <table>
    <tr><td>B33/B113</td><td>Vorlauftemperatur</td><td>28.4°C</td></tr>
    <tr><td>B34/B114</td><td>Rücklauftemperatur</td><td>24.1°C</td></tr>
    </table>
    """
    values = parse_idm_html_table_values(html)
    assert values["flow_temperature"].numeric_value == 28.4
    assert values["flow_temperature"].unit == "°C"
    assert values["return_temperature"].numeric_value == 24.1
    assert values["return_temperature"].unit == "°C"


def test_web_data_helpers_return_defaults_and_numeric_values() -> None:
    data = IdmWebData(
        model="Navigator 10 Web",
        values={"flowmeter": IdmWebValue("flowmeter", "12.5l/min", "B2", numeric_value=12.5)},
    )

    assert data.get_value("flowmeter") == "12.5l/min"
    assert data.get_value("missing", "fallback") == "fallback"
    assert data.get_numeric("flowmeter") == 12.5
    assert data.get_numeric("missing", 0.0) == 0.0
    assert WEB_VALUE_DESCRIPTIONS["flowmeter"].preferred_unit == "l/min"


def test_parse_navigator_setting_response_extracts_setting_detail_value() -> None:
    raw = json.dumps(
        {
            "settingDetail": {
                "id": "4768",
                "name": "N2_SENSORS",
                "value": NAV10_SENSOR_HTML,
            }
        }
    )

    values = parse_navigator_setting_response(raw)

    assert values["flowmeter"].value == "0.0l/min"


def test_parse_navigator_setting_response_uses_setting_specific_names() -> None:
    raw = json.dumps(
        {
            "settingDetail": {
                "id": "4789",
                "name": "N2_DIGITAL_OUTPUTS",
                "value": """
                <table>
                <tr><td>M1</td><td>Verdichter 1</td><td>0</td><td></td></tr>
                <tr><td>M73</td><td>Ladepumpe</td><td>100</td><td></td></tr>
                <tr><td>M31</td><td>Pumpe Heizkreis A</td><td>0</td><td></td></tr>
                <tr><td>M41</td><td>Mischer Heizkreis A</td><td>Aus</td><td></td></tr>
                <tr><td>M34</td><td>Pumpe Heizkreis D</td><td>0</td><td></td></tr>
                <tr><td>M44</td><td>Mischer Heizkreis D</td><td>Aus</td><td></td></tr>
                <tr><td>M64</td><td>Zirkulationspumpe</td><td>Aus</td><td></td></tr>
                </table>
                """,
            }
        }
    )

    values = parse_navigator_setting_response(raw)

    assert values["compressor_1"].value == "0"
    assert values["flow_pump_output"].value == "100"
    assert values["hotwater_circulation_pump"].value == "Aus"
    # Heating-circuit pump/mixer mappings (A+D, verified live Nav10 ALM).
    assert values["pump_heating_circuitA"].value == "0"
    assert values["mixer_heating_circuitA"].value == "Aus"
    assert values["pump_heating_circuitD"].value == "0"
    assert values["mixer_heating_circuitD"].value == "Aus"

    raw_analogue = json.dumps(
        {
            "settingDetail": {
                "id": "4782",
                "name": "N2_ANALOGUE_OUTPUTS",
                "value": """
                <table>
                <tr><td>M125</td><td>Zwischenkreispumpe</td><td>Unterbrechung</td><td>V</td></tr>
                </table>
                """,
            }
        }
    )

    analogue_values = parse_navigator_setting_response(raw_analogue)

    assert analogue_values["heat_sink_intermediate_circuit_pump_signal"].value == "Unterbrechung"

    # M124 is kept as an alias for plants whose firmware still labels the
    # intermediate-circuit pump output that way (#151).
    raw_analogue_m124 = json.dumps(
        {
            "settingDetail": {
                "id": "4782",
                "name": "N2_ANALOGUE_OUTPUTS",
                "value": """
                <table>
                <tr><td>M124</td><td>Zwischenkreispumpe</td><td>42</td><td>%</td></tr>
                </table>
                """,
            }
        }
    )

    analogue_values_m124 = parse_navigator_setting_response(raw_analogue_m124)

    assert analogue_values_m124["heat_sink_intermediate_circuit_pump_signal"].value == "42%"


def test_parse_navigator_setting_response_maps_hydraulic_visualization_rows() -> None:
    """Navigator 10 hydraulic-visualization outputs (issue #750 capture).

    SLM 6-17, firmware NAV10_20.24-1124-g509fead95, captured 2026-11-26 with
    IDM Web Capture 1.19.9: the analogue-outputs rows M71 (HGL mixer control
    signal) and M88 (differential-temperature-control pump) and the digital
    outputs row M61 (heating/cooling valve) were requested as read-only
    entities and were absent from the section maps before.
    """
    raw_analogue = json.dumps(
        {
            "settingDetail": {
                "id": "4782",
                "name": "N2_ANALOGUE_OUTPUTS",
                "value": """
                <table id="idm_info">
                <tr><td>M71</td><td>HGL Mischer</td><td>2.0</td><td>V</td></tr>
                <tr><td>M73</td><td>Ladepumpe</td><td>60</td><td>%</td></tr>
                <tr><td>M88</td><td>Pumpe Differenztemperaturregelung</td><td>-1.0</td><td>%</td></tr>
                </table>
                """,
            }
        }
    )

    analogue = parse_navigator_setting_response(raw_analogue)

    assert analogue["hgl_mixer_signal"].numeric_value == 2.0
    assert analogue["hgl_mixer_signal"].unit == "V"
    assert analogue["diff_temp_pump_signal"].numeric_value == -1.0
    assert analogue["diff_temp_pump_signal"].unit == "%"
    # The previously mapped rows keep working unchanged.
    assert analogue["flow_pump_percentage"].numeric_value == 60.0

    raw_digital = json.dumps(
        {
            "settingDetail": {
                "id": "4789",
                "name": "N2_DIGITAL_OUTPUTS",
                "value": """
                <table id="idm_info">
                <tr><td>M41</td><td>Mischer Heizkreis A</td><td>Auf</td><td></td></tr>
                <tr><td>M61</td><td>Ventil Heizen/Kuehlen</td><td>Heizen</td><td></td></tr>
                </table>
                """,
            }
        }
    )

    digital = parse_navigator_setting_response(raw_digital)

    # M61 passes the controller's own wording through like the M63 web value
    # does; the value domain is the display text, not a numeric enum.
    assert digital["valve_heating_cooling"].value == "Heizen"
    assert digital["mixer_heating_circuitA"].value == "Auf"


def test_parse_navigator_setting_response_rejects_invalid_json() -> None:
    with pytest.raises(IdmWebResponseError):
        parse_navigator_setting_response("not json")


def test_parse_navigator_statistic_response_extracts_today_values() -> None:
    payload = {
        "statisticDetail": {
            "name": "N2_HEATQUANTITIES",
            "type": 6,
            "data": {
                "today": {"heating": 7.15, "priority": 0},
                "typeDict": {"heating": "N2_HEATING", "priority": "N2_HOTWATER"},
            },
        }
    }

    values = parse_navigator_statistic_response(json.dumps(payload), "hq")

    assert values["hq_today_heating"].value == "7.15"
    assert values["hq_today_priority"].value == "0"
    assert "hq_today_typeDict" not in values


def test_parse_navigator_statistic_response_extracts_total_and_latest_year() -> None:
    raw = json.dumps(
        {
            "statisticDetail": {
                "data": {
                    "total": {"heating": 142.98, "priority": 46.5},
                    "yearly": [{"date": "2026-05-04", "idx": 1, "heating": 12.0, "priority": 3.0}],
                },
                "name": "N2_RUNTIMEHEATPUMP",
                "type": 0,
            }
        }
    )

    values = parse_navigator_statistic_response(raw, "stat_runtime")

    assert values["stat_runtime_total_heating"].value == "142.98"
    assert values["stat_runtime_current_year_priority"].value == "3.0"


def test_parse_navigator_notifications_response_handles_empty_current_list() -> None:
    notifications = parse_navigator_notifications_response(
        '{"notification":{"current":[]},"remoteSessionId":"abc"}'
    )

    assert notifications.count == 0
    assert notifications.summary == "Keine aktiven Meldungen"


def test_parse_navigator_notifications_response_extracts_current_messages() -> None:
    raw = json.dumps(
        {
            "notification": {
                "current": [
                    {
                        "code": "E123",
                        "textEnum": "RD_EXAMPLE_ERROR",
                        "dateTime": 1783032856000,
                        "type": "danger",
                        "quitType": 1,
                        "deferrable": True,
                    },
                    {
                        "code": "W456",
                        "description": "Filter pruefen",
                    },
                ]
            },
            "remoteSessionId": "abc",
        }
    )

    notifications = parse_navigator_notifications_response(raw, include_raw=True)

    assert notifications.count == 2
    assert notifications.current[0].code == "E123"
    assert notifications.current[0].message == "RD_EXAMPLE_ERROR"
    assert notifications.current[0].timestamp == 1783032856000
    assert notifications.current[0].severity == "danger"
    assert notifications.current[0].quit_type == 1
    assert notifications.current[0].deferrable is True
    assert notifications.current[0].raw["code"] == "E123"
    assert notifications.current[1].message == "Filter pruefen"
    assert notifications.summary == "E123: RD_EXAMPLE_ERROR | W456: Filter pruefen"


@pytest.mark.parametrize("pin", [None, "", "   "])
def test_optional_web_client_factories_return_none_without_pin(pin: str | None) -> None:
    assert not web_pin_configured(pin)
    assert create_optional_navigator10_web_client("192.0.2.10", pin) is None
    assert create_optional_navigator20_web_client("192.0.2.10", pin) is None


def test_optional_web_client_factories_create_clients_with_pin() -> None:
    nav10 = create_optional_navigator10_web_client("192.0.2.10", " 1234 ")
    nav20 = create_optional_navigator20_web_client("192.0.2.10", " 1234 ")

    assert web_pin_configured(" 1234 ")
    assert isinstance(nav10, IdmNavigator10WebClient)
    assert isinstance(nav20, IdmNavigator20WebClient)
    assert nav10._request_delay == DEFAULT_NAVIGATOR10_REQUEST_DELAY
    assert nav10._pin == "1234"
    assert nav20._pin == "1234"


@pytest.mark.parametrize(
    "host",
    [
        "192.0.2.10@attacker.example",
        "http://192.0.2.10",
        "192.0.2.10/path",
        " 192.0.2.10",
    ],
)
@pytest.mark.parametrize("client_type", [IdmNavigator10WebClient, IdmNavigator20WebClient])
def test_web_clients_reject_hosts_that_can_change_url_authority(
    host: str,
    client_type: type[IdmNavigator10WebClient] | type[IdmNavigator20WebClient],
) -> None:
    with pytest.raises(ValueError, match="Host|host"):
        client_type(host, "1234")


@pytest.mark.parametrize(
    "payload",
    ['{"authorized": false}', '{"error":"unauthorized"}', '{"temperature":21.5}'],
)
def test_nav2_data_detection_rejects_auth_errors_and_unparsed_json(payload: str) -> None:
    assert _looks_like_data_response(payload) is False


class FakeWsMessage:
    def __init__(self, data: str) -> None:
        self.type = "TEXT"
        self.data = data


class FakeWs:
    def __init__(self, responses: list[str]) -> None:
        self.responses = responses
        self.sent: list[dict[str, object]] = []
        self.closed = False

    async def receive(self, timeout: float) -> FakeWsMessage:
        return FakeWsMessage(self.responses.pop(0))

    async def send_json(self, payload: dict[str, object]) -> None:
        self.sent.append(payload)

    async def close(self) -> None:
        self.closed = True

    def exception(self) -> None:
        return None


class FailingSendWs(FakeWs):
    async def send_json(self, payload: dict[str, object]) -> None:
        self.closed = True
        raise OSError("drop")


class LostWriteReplyWs(FakeWs):
    async def receive(self, timeout: float) -> FakeWsMessage:
        if self.sent:
            raise TimeoutError("write reply lost")
        return await super().receive(timeout)


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["send", "receive"])
@pytest.mark.parametrize("operation", ["mode", "notification", "freshwater", "heatingcircuit"])
async def test_web_saves_are_not_replayed_after_transport_failure(
    failure: str, operation: str
) -> None:
    ws_type = FailingSendWs if failure == "send" else LostWriteReplyWs
    ws = ws_type(['{"authorized":true}'])
    replacement = FakeWs(['{"authorized":true}', '{"home":{}}'])
    session = FakeSession([ws, replacement])
    client = IdmNavigator10WebClient("192.0.2.10", "1234", session=session, reconnect_base_delay=0)
    with pytest.raises(IdmWebWebSocketError, match="outcome is unknown"):
        if operation == "mode":
            await client.set_system_mode(1)
        elif operation == "notification":
            await client.acknowledge_all_notifications()
        elif operation == "freshwater":
            await client.save_freshwater_parameter("FW030", 45)
        else:
            await client.save_heatingcircuit_parameter("test", 20)
    assert len(session.urls) == 1
    assert len(ws.sent) == (0 if failure == "send" else 1)
    assert replacement.sent == []
    assert ws.closed
    assert client._ws is None
    # A later explicit read opens a clean socket and cannot consume a late save reply.
    await client.read_home_overview()
    assert len(session.urls) == 2
    assert replacement.sent == [{"controller": "home", "command": "overview"}]
    await client.close()


class FakeSession:
    def __init__(self, ws: FakeWs | list[FakeWs]) -> None:
        self.ws = ws
        self.urls: list[str] = []
        self.closed = False

    async def ws_connect(self, url: str, timeout: float) -> FakeWs:
        self.urls.append(url)
        if isinstance(self.ws, list):
            return self.ws.pop(0)
        return self.ws

    async def close(self) -> None:
        self.closed = True


@pytest.mark.asyncio
async def test_navigator10_client_reads_setting_details() -> None:
    setting_raw = json.dumps(
        {"settingDetail": {"id": "4768", "name": "N2_SENSORS", "value": NAV10_SENSOR_HTML}}
    )
    ws = FakeWs(['{"authorized":true}', setting_raw])
    session = FakeSession(ws)
    client = IdmNavigator10WebClient(
        "192.0.2.10",
        "1234",
        timeout=1,
        session=session,
    )

    data = await client.read_data(("4768",))

    assert data.model == "Navigator 10 Web"
    assert data.navigator_version == "Navigator 10"
    assert data.heatpump_model == "iDM ALM 6-15"
    assert data.simple_values["hotgas_temperature"] == "31.0°C"
    assert ws.sent == [
        {
            "controller": "setting",
            "command": "detail",
            "data": {"settingId": "4768"},
        }
    ]
    assert session.urls == ["ws://192.0.2.10:61220/?auth_code=1234"]


@pytest.mark.asyncio
async def test_navigator10_formats_ipv6_host_and_rejects_scalar_auth_payload() -> None:
    ws = FakeWs(['"authorized"'])
    session = FakeSession(ws)
    client = IdmNavigator10WebClient("2001:db8::10", "1234", timeout=1, session=session)

    with pytest.raises(IdmWebProtocolError, match="not recognized"):
        await client.connect()

    assert session.urls == ["ws://[2001:db8::10]:61220/?auth_code=1234"]
    assert ws.closed is True


@pytest.mark.asyncio
async def test_navigator10_client_reconnects_once_after_stale_websocket() -> None:
    setting_raw = json.dumps(
        {"settingDetail": {"id": "4768", "name": "N2_SENSORS", "value": NAV10_SENSOR_HTML}}
    )
    stale_ws = FakeWs(['{"authorized":true}'])
    fresh_ws = FakeWs(['{"authorized":true}', setting_raw])
    session = FakeSession([stale_ws, fresh_ws])
    client = IdmNavigator10WebClient("192.0.2.10", "1234", timeout=1, session=session)

    await client.connect()
    stale_ws.closed = True

    data = await client.read_data(("4768",))

    assert data.get_value("flowmeter") == "0.0l/min"
    assert len(session.urls) == 2
    assert fresh_ws.sent == [
        {
            "controller": "setting",
            "command": "detail",
            "data": {"settingId": "4768"},
        }
    ]


@pytest.mark.asyncio
async def test_navigator10_client_can_skip_inter_setting_delay(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    setting_raw = json.dumps(
        {"settingDetail": {"id": "4768", "name": "N2_SENSORS", "value": NAV10_SENSOR_HTML}}
    )
    ws = FakeWs(['{"authorized":true}', setting_raw, setting_raw])
    sleeps: list[float] = []

    async def fake_sleep(delay: float) -> None:
        sleeps.append(delay)

    monkeypatch.setattr("idm_heatpump.web.asyncio.sleep", fake_sleep)
    client = IdmNavigator10WebClient(
        "192.0.2.10",
        "1234",
        timeout=1,
        request_delay=0,
        session=FakeSession(ws),
    )

    await client.read_data(("4768", "4775"))

    assert sleeps == []


@pytest.mark.asyncio
async def test_navigator10_client_closes_owned_session_on_connect_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FailingSession:
        def __init__(self) -> None:
            self.closed = False

        async def ws_connect(self, url: str, timeout: float) -> FakeWs:
            raise OSError("connection refused")

        async def close(self) -> None:
            self.closed = True

    session = FailingSession()
    monkeypatch.setattr("aiohttp.ClientSession", lambda: session)
    client = IdmNavigator10WebClient("192.0.2.10", "1234", timeout=1)

    with pytest.raises(IdmWebConnectionError, match="connection failed"):
        await client.connect()

    assert session.closed is True
    assert client._session is None
    assert client._own_session is False


@pytest.mark.asyncio
async def test_navigator10_client_parses_pretty_printed_auth_response() -> None:
    ws = FakeWs(['{\n  "authorized": true\n}'])
    client = IdmNavigator10WebClient("192.0.2.10", "1234", timeout=1, session=FakeSession(ws))

    await client.connect()

    assert client._ws is ws


@pytest.mark.asyncio
async def test_navigator10_client_does_not_retry_authentication_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ws = FakeWs(['{"authorized":true}'])
    session = FakeSession(ws)
    client = IdmNavigator10WebClient("192.0.2.10", "1234", timeout=1, session=session)
    await client.connect()

    async def raise_auth(payload: dict[str, object]) -> str:
        raise IdmWebAuthenticationError("auth failed")

    monkeypatch.setattr(client, "_send_json_and_receive_text_once", raise_auth)

    with pytest.raises(IdmWebAuthenticationError):
        await client._send_json_and_receive_text({"controller": "test"})

    assert session.urls == ["ws://192.0.2.10:61220/?auth_code=1234"]


@pytest.mark.asyncio
async def test_navigator10_diagnostics_and_cache_track_success() -> None:
    setting_raw = json.dumps(
        {"settingDetail": {"id": "4768", "name": "N2_SENSORS", "value": NAV10_SENSOR_HTML}}
    )
    ws = FakeWs(['{"authorized":true}', setting_raw])
    client = IdmNavigator10WebClient("192.0.2.10", "1234", timeout=1, session=FakeSession(ws))

    data = await client.read_data(("4768",))
    diagnostics = client.diagnostics()

    assert client.get_cached_data() is data
    assert diagnostics.navigator_type == "nav10"
    assert diagnostics.websocket_connected is True
    assert diagnostics.cached is True
    assert diagnostics.last_success_monotonic is not None


@pytest.mark.asyncio
async def test_navigator10_reconnect_uses_bounded_exponential_backoff(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stale_ws = FakeWs(['{"authorized":true}'])
    failing_ws = FailingSendWs(['{"authorized":true}'])
    fresh_ws = FakeWs(['{"authorized":true}', '{"notification":{"current":[]}}'])
    session = FakeSession([stale_ws, failing_ws, fresh_ws])
    sleeps: list[float] = []

    async def fake_sleep(delay: float) -> None:
        sleeps.append(delay)

    monkeypatch.setattr("idm_heatpump.web.asyncio.sleep", fake_sleep)
    client = IdmNavigator10WebClient(
        "192.0.2.10",
        "1234",
        timeout=1,
        reconnect_base_delay=0.5,
        reconnect_max_delay=1.0,
        max_reconnect_attempts=2,
        session=session,
    )
    await client.connect()
    stale_ws.closed = True

    notifications = await client.read_notifications()

    assert notifications.count == 0
    assert sleeps == [0.5]
    assert len(session.urls) == 3


@pytest.mark.asyncio
async def test_navigator10_client_reads_notifications() -> None:
    ws = FakeWs(
        [
            '{"authorized":true}',
            '{"notification":{"current":[{"code":"E123","textEnum":"RD_EXAMPLE_ERROR"}]}}',
        ]
    )
    client = IdmNavigator10WebClient("192.0.2.10", "1234", timeout=1, session=FakeSession(ws))

    notifications = await client.read_notifications()

    assert notifications.count == 1
    assert notifications.summary == "E123: RD_EXAMPLE_ERROR"
    assert ws.sent == [{"controller": "notification", "command": "overview"}]


@pytest.mark.asyncio
async def test_navigator10_client_rejects_invalid_pin() -> None:
    ws = FakeWs(['{"authorized":false}'])
    client = IdmNavigator10WebClient("192.0.2.10", "1234", timeout=1, session=FakeSession(ws))

    with pytest.raises(IdmWebAuthenticationError):
        await client.connect()

    assert ws.closed


class FailingCloseWs(FakeWs):
    async def close(self) -> None:
        raise OSError("close failed")


@pytest.mark.asyncio
async def test_navigator10_close_clears_state_even_when_ws_close_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A failing websocket.close() must not leak the session or websocket reference."""
    ws = FailingCloseWs(['{"authorized":true}'])
    session = FakeSession(ws)
    monkeypatch.setattr("aiohttp.ClientSession", lambda: session)
    client = IdmNavigator10WebClient("192.0.2.10", "1234", timeout=1)

    await client.connect()
    assert client._own_session is True

    await client.close()

    assert client._ws is None
    assert session.closed is True


@pytest.mark.parametrize(
    "html",
    [
        'csrf_token="abc123"',
        '<input type="hidden" name="csrf_token" value="abc123">',
        '<meta name="csrf-token" content="abc123">',
        '<script>var csrfToken = "abc123";</script>',
        "<script>var csrf_token = 'abc123';</script>",
    ],
)
def test_extract_csrf_token_supports_common_nav2_variants(html: str) -> None:
    assert _extract_csrf_token(html) == "abc123"


def test_extract_csrf_token_returns_none_without_token() -> None:
    assert _extract_csrf_token("<html><body>No token</body></html>") is None


class FakeHttpResponse:
    def __init__(self, status: int, text: str, cookies: dict[str, str] | None = None) -> None:
        self.status = status
        self._text = text
        self.cookies = cookies or {}

    async def __aenter__(self) -> "FakeHttpResponse":
        return self

    async def __aexit__(self, *args: object) -> None:
        return None

    async def text(self) -> str:
        return self._text


class FakeHttpSession:
    def __init__(self, responses: dict[tuple[str, str], list[FakeHttpResponse]]) -> None:
        self.responses = responses
        self.cookies: dict[str, str] = {}
        self.requests: list[tuple[str, str, dict[str, str] | None]] = []
        self.closed = False

    def request(
        self,
        method: str,
        url: str,
        *,
        data: dict[str, str] | None = None,
        headers: dict[str, str] | None = None,
        timeout: float | None = None,
    ) -> FakeHttpResponse:
        del headers, timeout
        path = "/" + url.split("/", 3)[3] if "/" in url[7:] else "/"
        key = (method, path)
        self.requests.append((method, path, data))
        response = self.responses.get(key, [FakeHttpResponse(404, "")]).pop(0)
        self.cookies.update(response.cookies)
        return response

    async def close(self) -> None:
        self.closed = True


@pytest.mark.parametrize(
    ("host", "expected"),
    [
        ("192.168.1.50", True),
        ("192.168.1.50:80", True),
        ("2001:db8::1", True),
        ("[2001:db8::1]", True),
        ("[2001:db8::1]:80", True),
        ("idm-navigator.local", False),
        ("idm-navigator.local:80", False),
    ],
)
def test_is_ip_literal_detects_ip_hosts(host: str, expected: bool) -> None:
    assert _is_ip_literal(host) is expected


@pytest.mark.parametrize(
    ("host", "unsafe"), [("192.168.1.50", True), ("idm-navigator.local", False)]
)
def test_navigator20_internal_session_cookie_jar_matches_host_type(
    monkeypatch: pytest.MonkeyPatch, host: str, unsafe: bool
) -> None:
    created_cookie_jars: list[FakeCookieJar] = []

    class FakeCookieJar:
        def __init__(self, *, unsafe: bool = False) -> None:
            self.unsafe = unsafe
            created_cookie_jars.append(self)

    class FakeClientSession(FakeHttpSession):
        def __init__(self, *, cookie_jar: FakeCookieJar) -> None:
            super().__init__(
                {
                    ("GET", "/"): [FakeHttpResponse(200, "OK")],
                    ("POST", "/"): [FakeHttpResponse(200, "OK")],
                    ("GET", "/data/info.php"): [FakeHttpResponse(200, '{"heatpump":"ok"}')],
                }
            )
            self.cookie_jar = cookie_jar

    class FakeAiohttp:
        CookieJar = FakeCookieJar
        ClientSession = FakeClientSession

    monkeypatch.setattr("idm_heatpump.web._require_aiohttp", lambda: FakeAiohttp)

    client = IdmNavigator20WebClient(host, "1234", timeout=1)
    asyncio.run(client.connect())

    assert created_cookie_jars[0].unsafe is unsafe
    assert isinstance(client._session, FakeClientSession)


def test_navigator20_external_session_is_not_replaced() -> None:
    session = FakeHttpSession({})
    client = IdmNavigator20WebClient("192.168.1.50", "1234", timeout=1, session=session)

    assert client._session is session
    assert client._own_session is False


@pytest.mark.asyncio
async def test_navigator20_login_fallback_without_csrf_uses_cookie_only_session() -> None:
    session = FakeHttpSession(
        {
            ("GET", "/"): [FakeHttpResponse(404, "")],
            ("GET", "/index.php"): [
                FakeHttpResponse(200, '<html><form><input name="pin"></form></html>')
            ],
            ("POST", "/index.php"): [
                FakeHttpResponse(
                    200,
                    '<html><form><input name="pin"></form></html>',
                    cookies={"sid": "ok"},
                )
            ],
            ("GET", "/data/info.php"): [FakeHttpResponse(200, '{"heatpump":"ok","value":1}')],
        }
    )
    client = IdmNavigator20WebClient("192.0.2.10", "1234", timeout=1, session=session)

    assert await client.detect() is True
    assert client._data_paths == ("/data/info.php",)


@pytest.mark.asyncio
async def test_navigator20_login_rejected_raises_authentication_error() -> None:
    login = '<html><form><input name="pin"></form></html>'
    session = FakeHttpSession(
        {
            ("GET", "/"): [FakeHttpResponse(404, "")],
            ("GET", "/index.php"): [FakeHttpResponse(200, login)],
            ("POST", "/index.php"): [FakeHttpResponse(200, login)],
        }
    )
    client = IdmNavigator20WebClient("192.0.2.10", "bad", timeout=1, session=session)

    with pytest.raises(IdmWebAuthenticationError, match="PIN rejected"):
        await client.connect()


@pytest.mark.asyncio
async def test_navigator20_rejects_json_auth_failure_as_endpoint_data() -> None:
    session = FakeHttpSession(
        {
            ("GET", "/"): [FakeHttpResponse(200, "OK")],
            ("POST", "/"): [FakeHttpResponse(200, "OK")],
            ("GET", "/data/heatpump.php"): [
                FakeHttpResponse(200, '{"authorized":false,"error":"unauthorized"}')
            ],
        }
    )
    client = IdmNavigator20WebClient("192.0.2.10", "bad", timeout=1, session=session)

    with pytest.raises(IdmWebAuthenticationError, match="PIN rejected"):
        await client.connect()


@pytest.mark.asyncio
async def test_navigator20_reuses_fresh_probe_response_for_initial_read() -> None:
    session = FakeHttpSession(
        {
            ("GET", "/"): [FakeHttpResponse(200, "OK")],
            ("POST", "/"): [FakeHttpResponse(200, "OK")],
            ("GET", "/data/heatpump.php"): [
                FakeHttpResponse(200, "<table><tr><td>B33</td><td>21.5 °C</td></tr></table>")
            ],
        }
    )
    client = IdmNavigator20WebClient("192.0.2.10", "1234", timeout=1, session=session)

    data = await client.read_data(paths=("/data/heatpump.php",))

    assert data.get_value("flow_temperature") == "21.5 °C"
    assert [request[:2] for request in session.requests].count(("GET", "/data/heatpump.php")) == 1


@pytest.mark.asyncio
async def test_navigator20_skips_missing_endpoint_and_uses_working_endpoint() -> None:
    session = FakeHttpSession(
        {
            ("GET", "/"): [FakeHttpResponse(404, "")],
            ("GET", "/index.php"): [FakeHttpResponse(200, "OK")],
            ("POST", "/"): [FakeHttpResponse(200, "OK")],
            ("GET", "/data/heatpump.php"): [FakeHttpResponse(200, '{"heatpump":"ok"}')],
        }
    )
    client = IdmNavigator20WebClient("192.0.2.10", "1234", timeout=1, session=session)

    await client.connect()

    assert client._data_paths == ("/data/heatpump.php",)


@pytest.mark.asyncio
async def test_navigator20_treats_login_page_data_endpoint_as_authentication_failure() -> None:
    session = FakeHttpSession(
        {
            ("GET", "/"): [FakeHttpResponse(404, "")],
            ("GET", "/index.php"): [FakeHttpResponse(200, "OK")],
            ("POST", "/"): [FakeHttpResponse(200, "OK")],
            ("GET", "/data/heatpump.php"): [
                FakeHttpResponse(200, '<html><form><input name="pin"></form></html>')
            ],
        }
    )
    client = IdmNavigator20WebClient("192.0.2.10", "1234", timeout=1, session=session)

    with pytest.raises(IdmWebAuthenticationError, match="login form returned"):
        await client.connect()


@pytest.mark.asyncio
async def test_navigator20_read_data_relogs_in_once_on_csrf_error() -> None:
    """A single CSRF rejection during read_data triggers one re-login attempt."""
    session = FakeHttpSession(
        {
            ("GET", "/"): [
                FakeHttpResponse(200, "OK"),
                FakeHttpResponse(200, "OK"),
            ],
            ("POST", "/"): [
                FakeHttpResponse(200, "OK"),
                FakeHttpResponse(200, "OK"),
            ],
            ("GET", "/data/settings.php"): [
                FakeHttpResponse(200, '{"settings":"ok"}'),
                FakeHttpResponse(200, '{"settings":"ok"}'),
            ],
            ("GET", "/data/heatpump.php"): [
                FakeHttpResponse(200, "<table><tr><td>B33</td><td>21,5 °C</td></tr></table>"),
                FakeHttpResponse(200, "invalid csrf token"),
                FakeHttpResponse(200, "<table><tr><td>B33</td><td>21,5 °C</td></tr></table>"),
                FakeHttpResponse(200, "<table><tr><td>B33</td><td>21,5 °C</td></tr></table>"),
            ],
            ("GET", "/data/info.php"): [
                FakeHttpResponse(200, '{"info":"ok"}'),
                FakeHttpResponse(200, '{"info":"ok"}'),
            ],
            ("GET", "/data/state.php"): [
                FakeHttpResponse(200, '{"state":"ok"}'),
                FakeHttpResponse(200, '{"state":"ok"}'),
            ],
            ("GET", "/data/status.php"): [
                FakeHttpResponse(200, '{"status":"ok"}'),
                FakeHttpResponse(200, '{"status":"ok"}'),
            ],
            ("GET", "/data/values.php"): [
                FakeHttpResponse(200, '{"values":"ok"}'),
                FakeHttpResponse(200, '{"values":"ok"}'),
            ],
        }
    )
    client = IdmNavigator20WebClient("192.0.2.10", "1234", timeout=1, session=session)
    await client.connect()

    data = await client.read_data(paths=("/data/heatpump.php",))

    assert data.get_value("flow_temperature") == "21,5 °C"
    # Initial login + re-login after CSRF rejection.
    assert session.requests.count(("POST", "/", {"pin": "1234"})) == 2


@pytest.mark.asyncio
async def test_navigator10_client_reads_statistics() -> None:
    """read_statistics drives the statistic/detail request and caches the parse result."""
    statistic_raw = json.dumps(
        {
            "statisticDetail": {
                "data": {
                    "total": {"heating": 142.98},
                    "yearly": [{"date": "2026-05-04", "idx": 1, "heating": 12.0}],
                },
                "type": 0,
            }
        }
    )
    ws = FakeWs(['{"authorized":true}', statistic_raw])
    client = IdmNavigator10WebClient("192.0.2.10", "1234", timeout=1, session=FakeSession(ws))

    data = await client.read_statistics(statistic_type=0, period_type=7, prefix="stat_runtime")

    # The statistic parser stores scalar values as strings without numeric_value.
    assert data.get_value("stat_runtime_total_heating") == "142.98"
    assert data.get_value("stat_runtime_current_year_heating") == "12.0"
    assert ws.sent == [
        {
            "controller": "statistic",
            "command": "detail",
            "data": {"statisticType": 0, "periodType": 7, "statisticSubType": None},
        }
    ]
    assert client.diagnostics().last_success_monotonic is not None


@pytest.mark.asyncio
async def test_navigator20_capabilities_and_diagnostics_reflect_detected_endpoints() -> None:
    session = FakeHttpSession(
        {
            ("GET", "/"): [FakeHttpResponse(404, "")],
            ("GET", "/index.php"): [FakeHttpResponse(200, "OK")],
            ("POST", "/"): [FakeHttpResponse(200, "OK")],
            ("GET", "/data/heatpump.php"): [
                FakeHttpResponse(200, "<table><tr><td>B33</td><td>21,5 °C</td></tr></table>")
            ],
            ("GET", "/data/rooms.php"): [FakeHttpResponse(200, '{"rooms":"ok"}')],
        }
    )
    client = IdmNavigator20WebClient("192.0.2.10", "1234", timeout=1, session=session)
    # Override the probed endpoint candidates so the login probe also discovers
    # the rooms endpoint (rooms.php is not part of the default candidate list).
    client._data_paths = ("/data/heatpump.php", "/data/rooms.php")

    await client.read_data(paths=("/data/heatpump.php",))

    capabilities = client.capabilities()
    assert capabilities["web_data"] is True
    assert capabilities["heatpump"] is True
    assert capabilities["rooms"] is True
    assert capabilities["settings"] is False

    diagnostics = client.diagnostics()
    assert diagnostics.navigator_type == "nav2"
    assert diagnostics.web_data_enabled is True
    assert diagnostics.used_endpoints == ("/data/heatpump.php", "/data/rooms.php")
    assert diagnostics.cached is True
    assert diagnostics.last_success_monotonic is not None


@pytest.mark.parametrize(
    "kwargs, match",
    [
        ({"host": "", "pin": "1234"}, "Host must not be empty"),
        ({"host": "192.0.2.10", "pin": ""}, "PIN must not be empty"),
        ({"host": "192.0.2.10", "pin": "1234", "port": 0}, "Port must be between"),
        ({"host": "192.0.2.10", "pin": "1234", "port": 70000}, "Port must be between"),
    ],
)
def test_navigator10_client_rejects_invalid_constructor_arguments(
    kwargs: dict[str, object], match: str
) -> None:
    with pytest.raises(ValueError, match=match):
        IdmNavigator10WebClient(**kwargs)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "kwargs, match",
    [
        ({"host": "", "pin": "1234"}, "Host must not be empty"),
        ({"host": "192.0.2.10", "pin": ""}, "PIN must not be empty"),
    ],
)
def test_navigator20_client_rejects_invalid_constructor_arguments(
    kwargs: dict[str, object], match: str
) -> None:
    with pytest.raises(ValueError, match=match):
        IdmNavigator20WebClient(**kwargs)  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_navigator10_context_manager_connects_and_closes() -> None:
    ws = FakeWs(['{"authorized":true}'])
    session = FakeSession(ws)

    async with IdmNavigator10WebClient("192.0.2.10", "1234", timeout=1, session=session) as client:
        assert client._ws is ws
        assert client.diagnostics().websocket_connected is True

    # __aexit__ must close the websocket.
    assert client._ws is None
    assert ws.closed is True


@pytest.mark.asyncio
async def test_navigator20_context_manager_connects_and_closes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = FakeHttpSession(
        {
            ("GET", "/"): [FakeHttpResponse(404, "")],
            ("GET", "/index.php"): [FakeHttpResponse(200, "OK")],
            ("POST", "/"): [FakeHttpResponse(200, "OK")],
            ("GET", "/data/heatpump.php"): [FakeHttpResponse(200, '{"heatpump":"ok"}')],
        }
    )
    # Navigator 2.0 builds its own cookie_jar and passes it to ClientSession;
    # the fake ignores that kwarg and returns the prebuilt session.
    monkeypatch.setattr("aiohttp.ClientSession", lambda *args, **kwargs: session)

    async with IdmNavigator20WebClient("192.0.2.10", "1234", timeout=1) as client:
        assert client._data_paths == ("/data/heatpump.php",)

    assert client._session is None
    assert session.closed is True


class FailingCloseHttpSession(FakeHttpSession):
    """A FakeHttpSession variant whose close() always raises."""

    async def close(self) -> None:
        raise OSError("close failed")


@pytest.mark.asyncio
async def test_navigator20_close_resets_state_even_when_session_close_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = FailingCloseHttpSession(
        {
            ("GET", "/"): [FakeHttpResponse(404, "")],
            ("GET", "/index.php"): [FakeHttpResponse(200, "OK")],
            ("POST", "/"): [FakeHttpResponse(200, "OK")],
            ("GET", "/data/heatpump.php"): [FakeHttpResponse(200, '{"heatpump":"ok"}')],
        }
    )
    monkeypatch.setattr("aiohttp.ClientSession", lambda *args, **kwargs: session)
    client = IdmNavigator20WebClient("192.0.2.10", "1234", timeout=1)
    await client.connect()
    assert client._own_session is True
    assert client._data_paths == ("/data/heatpump.php",)

    # A failing session.close() must not leak the session reference or detected
    # endpoints, and must not propagate the exception.
    await client.close()

    assert client._session is None
    assert client._own_session is False
    assert client._data_paths == ()
    assert client._csrf_token is None


# ---------------------------------------------------------------------------
# Navigator 10: connect timeout, close() racing a request, handshake errors
# ---------------------------------------------------------------------------


class HangingSession:
    """A host that accepts TCP but never completes the WebSocket upgrade."""

    def __init__(self) -> None:
        self.closed = False

    async def ws_connect(self, url: str, timeout: object) -> FakeWs:
        await asyncio.Event().wait()
        raise AssertionError("unreachable")

    async def close(self) -> None:
        self.closed = True


@pytest.mark.asyncio
async def test_navigator10_connect_timeout_bounds_the_handshake() -> None:
    """``timeout`` must apply to the connect/upgrade, not only to the close handshake."""
    session = HangingSession()
    client = IdmNavigator10WebClient("192.0.2.10", "1234", timeout=0.05, session=session)

    with pytest.raises(IdmWebTimeoutError, match="timed out"):
        await asyncio.wait_for(client.connect(), timeout=2.0)

    assert client.diagnostics().websocket_connected is False


@pytest.mark.asyncio
async def test_navigator10_connect_passes_a_websocket_timeout_object() -> None:
    """The aiohttp ws_connect timeout is the close timeout and wants ClientWSTimeout."""
    aiohttp = pytest.importorskip("aiohttp")
    seen: list[object] = []

    class RecordingSession(FakeSession):
        async def ws_connect(self, url: str, timeout: object) -> FakeWs:
            seen.append(timeout)
            return await super().ws_connect(url, timeout)  # type: ignore[arg-type]

    session = RecordingSession(FakeWs(['{"authorized":true}']))
    client = IdmNavigator10WebClient("192.0.2.10", "1234", timeout=3, session=session)

    await client.connect()

    assert len(seen) == 1
    assert isinstance(seen[0], aiohttp.ClientWSTimeout)
    assert seen[0].ws_close == 3


class BlockingWs(FakeWs):
    """receive() blocks until close() is called, then reports the CLOSED frame."""

    def __init__(self, responses: list[str]) -> None:
        super().__init__(responses)
        self.receiving = asyncio.Event()
        self.released = asyncio.Event()

    async def receive(self, timeout: float) -> FakeWsMessage:
        if self.responses:
            return FakeWsMessage(self.responses.pop(0))
        self.receiving.set()
        await self.released.wait()
        message = FakeWsMessage("")
        message.type = "CLOSED"
        return message

    async def close(self) -> None:
        self.closed = True
        self.released.set()


@pytest.mark.asyncio
async def test_navigator10_close_during_request_does_not_reconnect(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """close() while a request is in flight must not make that request reconnect.

    The in-flight receive() sees the CLOSED frame, which the reconnect loop
    otherwise treats as a device-side drop: it opened a fresh websocket and an
    owned ClientSession after close() had already returned, and nothing ever
    closed them.
    """
    first_ws = BlockingWs(['{"authorized":true}'])
    replacement_ws = FakeWs(['{"authorized":true}', '{"settingDetail":{"value":""}}'])
    session = FakeSession([first_ws, replacement_ws])
    monkeypatch.setattr("aiohttp.ClientSession", lambda: session)
    client = IdmNavigator10WebClient("192.0.2.10", "1234", timeout=1, reconnect_base_delay=0)

    await client.connect()
    reader = asyncio.create_task(client.read_data(("4768",)))
    await first_ws.receiving.wait()

    await client.close()

    with pytest.raises(IdmWebProtocolError, match="closed during the request"):
        await reader
    assert len(session.urls) == 1, "the closed client must not have reconnected"
    assert session.closed is True
    assert client._session is None
    assert client._ws is None
    assert client.diagnostics().websocket_connected is False

    # An explicit connect() afterwards is still allowed.
    await client.connect()
    assert len(session.urls) == 2
    await client.close()


@pytest.mark.parametrize("exc_name", ["ServerDisconnectedError", "ClientError"])
@pytest.mark.asyncio
async def test_navigator10_handshake_client_errors_are_web_errors(exc_name: str) -> None:
    """aiohttp errors that are not OSError (no 101, disconnect mid-upgrade) are wrapped."""
    aiohttp = pytest.importorskip("aiohttp")
    raised = getattr(aiohttp, exc_name)()

    class HandshakeFailingSession(FakeSession):
        async def ws_connect(self, url: str, timeout: object) -> FakeWs:
            raise raised

    session = HandshakeFailingSession(FakeWs([]))
    client = IdmNavigator10WebClient("192.0.2.10", "1234", timeout=1, session=session)

    with pytest.raises(IdmWebConnectionError, match="handshake failed") as info:
        await client.connect()

    assert info.value.__cause__ is raised


@pytest.mark.parametrize("payload", ["[]", "null", "42", '"text"'])
def test_navigator10_parsers_reject_non_object_json(payload: str) -> None:
    with pytest.raises(IdmWebResponseError, match="not a JSON object"):
        parse_navigator_setting_response(payload)
    with pytest.raises(IdmWebResponseError, match="not a JSON object"):
        parse_navigator_statistic_response(payload, "stat")
    with pytest.raises(IdmWebResponseError, match="not a JSON object"):
        parse_navigator_notifications_response(payload)


# ---------------------------------------------------------------------------
# Navigator 2.0: transport errors after login, HTTP 401/403, session expiry
# ---------------------------------------------------------------------------


def _nav2_logged_in_responses(
    heatpump: list[FakeHttpResponse],
) -> dict[tuple[str, str], list[FakeHttpResponse]]:
    return {
        ("GET", "/"): [FakeHttpResponse(200, "OK")] * 3,
        ("POST", "/"): [FakeHttpResponse(200, "OK")] * 3,
        ("GET", "/data/heatpump.php"): heatpump,
    }


class RaisingAfterLoginSession(FakeHttpSession):
    def __init__(self, responses: dict[tuple[str, str], list[FakeHttpResponse]]) -> None:
        super().__init__(responses)
        self.raise_with: BaseException | None = None

    def request(self, method: str, url: str, **kwargs: object) -> FakeHttpResponse:
        if self.raise_with is not None:
            raise self.raise_with
        return super().request(method, url, **kwargs)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("raised", "expected"),
    [
        (TimeoutError(), IdmWebTimeoutError),
        (OSError("unreachable"), IdmWebConnectionError),
        ("ClientConnectionError", IdmWebConnectionError),
        ("ServerDisconnectedError", IdmWebConnectionError),
    ],
)
@pytest.mark.asyncio
async def test_navigator20_read_after_login_wraps_transport_errors(
    raised: BaseException | str, expected: type[Exception]
) -> None:
    """Only login() used to translate these; a later poll leaked the raw error."""
    if isinstance(raised, str):
        aiohttp = pytest.importorskip("aiohttp")
        raised = getattr(aiohttp, raised)()
    session = RaisingAfterLoginSession(
        _nav2_logged_in_responses(
            [FakeHttpResponse(200, "<table><tr><td>B33</td><td>21,5 °C</td></tr></table>")]
        )
    )
    client = IdmNavigator20WebClient("192.0.2.10", "1234", timeout=1, session=session)
    await client.connect()
    session.raise_with = raised

    with pytest.raises(expected) as info:
        await client.read_data(paths=("/data/heatpump.php",))

    assert isinstance(info.value, IdmWebError)
    assert info.value.__cause__ is raised
    assert client.diagnostics().last_error


@pytest.mark.parametrize("status", [401, 403])
@pytest.mark.asyncio
async def test_navigator20_http_status_pin_rejection_keeps_its_type(status: int) -> None:
    """A firmware answering the login POST with 401/403 is a rejected PIN, not 'detection failed'."""
    login_form = '<html><form><input type="password" name="pin"></form></html>'
    session = FakeHttpSession(
        {
            ("GET", "/"): [FakeHttpResponse(200, login_form)],
            ("POST", "/"): [FakeHttpResponse(status, "")] * 4,
            ("POST", "/index.php"): [FakeHttpResponse(status, "")] * 4,
            ("POST", "/login.php"): [FakeHttpResponse(status, "")] * 4,
            **{("GET", path): [FakeHttpResponse(status, "")] for path in DEFAULT_NAVIGATOR20_PATHS},
        }
    )
    client = IdmNavigator20WebClient("192.0.2.10", "1234", timeout=1, session=session)

    with pytest.raises(IdmWebPinRejectedError):
        await client.connect()

    assert client.diagnostics().last_error is not None


@pytest.mark.asyncio
async def test_navigator20_read_data_relogs_in_once_after_session_expiry() -> None:
    """A data endpoint serving the login page again means the session expired."""
    login_page = '<html><form><input type="password" name="pin"></form></html>'
    data = "<table><tr><td>B33</td><td>21,5 °C</td></tr></table>"
    session = FakeHttpSession(
        _nav2_logged_in_responses(
            [
                FakeHttpResponse(200, data),  # probe during connect()
                FakeHttpResponse(200, data),  # first poll
                FakeHttpResponse(200, login_page),  # second poll: session expired
                FakeHttpResponse(200, data),  # probe during the re-login, served to that poll
                FakeHttpResponse(200, data),  # third poll
            ]
        )
    )
    client = IdmNavigator20WebClient("192.0.2.10", "1234", timeout=1, session=session)
    await client.connect()

    first = await client.read_data(paths=("/data/heatpump.php",))
    second = await client.read_data(paths=("/data/heatpump.php",))
    third = await client.read_data(paths=("/data/heatpump.php",))

    assert first.get_value("flow_temperature") == "21,5 °C"
    assert second.get_value("flow_temperature") == "21,5 °C"
    assert third.get_value("flow_temperature") == "21,5 °C"
    assert session.requests.count(("POST", "/", {"pin": "1234"})) == 2
    assert session.requests.count(("GET", "/data/heatpump.php", None)) == 5


@pytest.mark.asyncio
async def test_navigator20_read_data_gives_up_after_one_failed_relogin() -> None:
    login_page = '<html><form><input type="password" name="pin"></form></html>'
    data = "<table><tr><td>B33</td><td>21,5 °C</td></tr></table>"
    session = FakeHttpSession(
        _nav2_logged_in_responses(
            [
                FakeHttpResponse(200, data),  # probe during connect()
                FakeHttpResponse(200, login_page),  # poll: session expired
                FakeHttpResponse(200, login_page),  # the re-login gets the form again
            ]
        )
    )
    client = IdmNavigator20WebClient("192.0.2.10", "1234", timeout=1, session=session)
    await client.connect()

    with pytest.raises(IdmWebAuthenticationError, match="login form returned again"):
        await client.read_data(paths=("/data/heatpump.php",))

    # Exactly one re-login was attempted; the client is reset for the next poll.
    assert session.requests.count(("POST", "/", {"pin": "1234"})) == 2
    assert client._data_paths == ()


INACCESSIBLE_SETTING = json.dumps(
    {
        "setting": {
            "note": {"text": "setting item [13259] is not accessible!", "type": "danger"},
            "redirect": {
                "command": "overview",
                "controller": "setting",
                "data": {"settingId": "4747"},
            },
        }
    }
)


@pytest.mark.asyncio
@pytest.mark.parametrize("ids", [("4768", "13259"), ("13259", "4768")])
async def test_nav10_skips_inaccessible_section_and_preserves_values(
    ids: tuple[str, ...], caplog: pytest.LogCaptureFixture
) -> None:
    section = json.dumps({"settingDetail": {"id": "4768", "value": NAV10_SENSOR_HTML}})
    ws = FakeWs(
        ['{"authorized":true}']
        + [INACCESSIBLE_SETTING if item == "13259" else section for item in ids]
    )
    client = IdmNavigator10WebClient("192.0.2.10", "1234", session=FakeSession(ws), request_delay=0)
    with caplog.at_level("DEBUG", logger="idm_heatpump.web"):
        data = await client.read_data(ids, include_raw=True)
    assert data.simple_values["hotgas_temperature"] == "31.0°C"
    assert data.raw_responses["setting:13259"] == INACCESSIBLE_SETTING
    assert len(ws.sent) == 2
    assert "13259 is not available on this controller (not_accessible); skipping" in caplog.text


def setting_note_frame(text: str) -> str:
    """The envelope every captured ``setting`` error note came in."""
    return json.dumps({"setting": {"note": {"text": text, "type": "danger"}}})


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "note",
    [
        "setting item [13259] is not accessible!",
        "setting item [13259] is not a setting detail item!",
        "no setting item found for setting id [13259]!",
    ],
)
async def test_nav10_skips_every_known_setting_note_for_the_requested_id(note: str) -> None:
    section = json.dumps({"settingDetail": {"id": "4768", "value": NAV10_SENSOR_HTML}})
    ws = FakeWs(['{"authorized":true}', section, setting_note_frame(note)])
    client = IdmNavigator10WebClient("192.0.2.10", "1234", session=FakeSession(ws), request_delay=0)

    data = await client.read_data(("4768", "13259"))

    assert data.simple_values["hotgas_temperature"] == "31.0°C"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "note",
    [
        "setting item [4768] is not accessible!",
        "no setting item found for setting id [4768]!",
        "setting item [13259] is not accessible",
        "data is empty!",
    ],
)
async def test_nav10_does_not_skip_a_note_for_another_or_unknown_setting(note: str) -> None:
    ws = FakeWs(['{"authorized":true}', setting_note_frame(note)])
    client = IdmNavigator10WebClient("192.0.2.10", "1234", session=FakeSession(ws), request_delay=0)

    with pytest.raises(IdmWebResponseError):
        await client.read_data(("13259",))


@pytest.mark.asyncio
@pytest.mark.parametrize("response", [INACCESSIBLE_SETTING, "{}", "[]", "invalid"])
async def test_nav10_does_not_return_empty_success_for_unavailable_or_invalid_sections(
    response: str,
) -> None:
    client = IdmNavigator10WebClient(
        "192.0.2.10",
        "1234",
        session=FakeSession(FakeWs(['{"authorized":true}', response])),
        request_delay=0,
    )
    with pytest.raises(IdmWebResponseError):
        await client.read_data(("13259",))
    assert client.diagnostics().last_success_monotonic is not None
    assert client._cached_data is None


@pytest.mark.asyncio
async def test_nav20_spa_shell_is_detection_error_not_rejected_pin() -> None:
    shell = '<html><script>const words = ["login", "pin", "password", "csrf"];</script><app-root></app-root></html>'
    responses = {
        ("GET", "/"): [FakeHttpResponse(200, shell)],
        ("POST", "/"): [FakeHttpResponse(200, shell)],
    }
    responses.update(
        {("GET", path): [FakeHttpResponse(200, shell)] for path in DEFAULT_NAVIGATOR20_PATHS}
    )
    client = IdmNavigator20WebClient("192.0.2.10", "1234", session=FakeHttpSession(responses))
    with pytest.raises(IdmWebResponseError, match="detection failed"):
        await client.read_data()


def test_flow_pump_rows_do_not_identify_a_station_or_overwrite_each_other() -> None:
    """Both Navigator 10 menus serve M73 even with a hidden station setting."""
    for label in ("[REDACTED]", "Pump"):
        values = {}
        for page, number, unit in (("4775", 1, ""), ("4782", 53, "%"), ("4789", 100, "")):
            row = f"<tr><td>M73</td><td>{label}</td><td>{number}</td><td>{unit}</td></tr>"
            detail = {"id": page, "value": f'<table id="idm_info">{row}</table>'}
            values.update(parse_navigator_setting_response(json.dumps({"settingDetail": detail})))
        assert {k: v.numeric_value for k, v in values.items()} == {
            "flow_pump_on": 1,
            "flow_pump_percentage": 53,
            "flow_pump_output": 100,
        }
        assert values["flow_pump_percentage"].unit == "%"
