"""Tests for the graph history, graph catalog and statistic series reads.

Fixture frames follow the live shape of a Navigator 10 (jsonVersion 11,
firmware T_NAV10_20.24-1580, captured 2026-12-04); ids, names and point
counts are kept, the values are shortened.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from idm_heatpump import (
    NAVIGATOR10_GRAPH_MAX_FROM_SECONDS,
    NAVIGATOR10_STATISTIC_PERIOD_WEEKLY,
    NAVIGATOR10_STATISTIC_RUNTIME_HEATPUMP,
    IdmNavigator10WebClient,
    IdmWebResponseError,
    parse_navigator_graph_response,
    parse_navigator_graph_traverse_response,
    parse_navigator_statistic_series_response,
)

OUTDOOR_INFO = {
    "bm": "B32",
    "defaultColor": "#000000",
    "defaultWidth": 2,
    "group": 1,
    "id": 1,
    "legend": True,
    "name": "T25x_AIN_TAUS",
    "type": "line",
    "unit": "N2_GRAD",
}

GRAPH_DETAIL = json.dumps(
    {
        "remoteSessionId": "x",
        "graphDetail": {
            "channels": [
                {
                    "data": {"849710000": 1.25, "849720000": -0.5, "bad": 3.0, "849715000": "2.5"},
                    "id": 1,
                    "info": OUTDOOR_INFO,
                    "originalName": "Außentemperatur",
                    "settings": {"color": "#7A838F", "width": 1},
                },
                {
                    "data": {"849710000": 1, "849718000": 0},
                    "id": 10001,
                    "info": {
                        "bm": "",
                        "id": 10001,
                        "name": "N2_HEATING",
                        "type": "binary",
                        "unit": "",
                    },
                    "settings": {},
                },
                "not-a-channel",
            ],
            "graphs": [{"id": 1, "name": "System"}, {"id": 100, "name": "Leistung"}],
            "name": "System",
            "navigation": {"from": 849648000, "step": 0, "to": 849720000},
            "userLevel": 0,
        },
    }
)

GRAPH_OVERVIEW = json.dumps(
    {
        "graph": {
            "channels": [{"data": {"849710000": 1.25}, "id": 1, "info": OUTDOOR_INFO}],
            "graphs": [],
            "name": "System",
            "navigation": {"from": 849712000, "step": 0, "to": 849720000},
            "userLevel": 0,
        }
    }
)

GRAPH_TRAVERSE = json.dumps(
    {
        "remoteSessionId": "x",
        "graphTraverse": {
            "group": [
                {
                    "channels": [
                        {
                            "bm": "B32",
                            "id": 1,
                            "name": "T25x_AIN_TAUS",
                            "type": "line",
                            "unit": "N2_GRAD",
                        },
                        {
                            "bm": "",
                            "group": 1,
                            "id": 36,
                            "name": "T25x_EXT_REQ",
                            "type": "step",
                            "unit": "",
                        },
                    ],
                    "name": "N2_SITE",
                },
                {
                    "channels": [
                        {
                            "bm": "B33",
                            "group": 2,
                            "id": 2,
                            "name": "T25x_AIN_THP_FLOW",
                            "type": "line",
                            "unit": "N2_GRAD",
                        },
                    ],
                    "name": "N2_HEAT_PUMP",
                },
            ]
        },
    }
)

STATISTIC_DAILY = json.dumps(
    {
        "remoteSessionId": "x",
        "statisticDetail": {
            "data": {
                "daily": [
                    {
                        "date": "2026-12-04",
                        "defrost": 0.68,
                        "heating": 14.33,
                        "idx": 1,
                        "priority": 0.45,
                    },
                    {
                        "date": "2026-12-03",
                        "defrost": 1.2,
                        "heating": 20.02,
                        "idx": 2,
                        "priority": 0.4,
                    },
                ],
                "typeDict": {
                    "defrost": "N2_DEFROST",
                    "heating": "N2_HEATING",
                    "priority": "N2_HOTWATER",
                },
            },
            "name": "N2_RUNTIMEHEATPUMP",
            "type": 0,
        },
    }
)

STATISTIC_TODAY = json.dumps(
    {
        "statisticDetail": {
            "data": {"today": {"defrost": 0.68}, "typeDict": {"defrost": "N2_DEFROST"}},
            "name": "N2_RUNTIMEHEATPUMP",
            "type": 0,
        }
    }
)

STATISTIC_NOTE = json.dumps(
    {
        "statisticDetail": {
            "note": {"text": "specified statistic type [1] is not avaiable!", "type": "danger"}
        }
    }
)


class _StubClient(IdmNavigator10WebClient):
    def __init__(self, responses: list[str]) -> None:
        super().__init__(host="192.0.2.10", pin="1234")
        self.responses = list(responses)
        self.captured: list[dict[str, Any]] = []

    async def connect(self) -> None:
        return None

    async def _send_json_and_receive_text(self, payload: dict[str, Any]) -> str:
        self.captured.append(payload)
        return self.responses.pop(0)


class TestGraphParsing:
    def test_extracts_sorted_points_and_metadata(self) -> None:
        graph = parse_navigator_graph_response(GRAPH_DETAIL)

        assert graph.name == "System"
        assert graph.time_from == 849648000
        assert graph.time_to == 849720000
        assert graph.graphs == ((1, "System"), (100, "Leistung"))
        assert graph.raw_response is None
        assert len(graph.channels) == 2
        outdoor = graph.channels[0]
        assert outdoor.id == 1
        assert outdoor.name == "T25x_AIN_TAUS"
        assert outdoor.unit == "N2_GRAD"
        assert outdoor.bm == "B32"
        assert outdoor.group == "1"
        assert outdoor.original_name == "Außentemperatur"
        # a non-numeric key is dropped; quoted numbers are accepted like
        # everywhere else on this interface; the result is in time order
        assert [(point.time, point.value) for point in outdoor.points] == [
            (849710000, 1.25),
            (849715000, 2.5),
            (849720000, -0.5),
        ]
        heating = graph.channels[1]
        assert heating.id == 10001
        assert heating.bm == ""
        assert heating.original_name is None

    def test_accepts_the_overview_key(self) -> None:
        graph = parse_navigator_graph_response(GRAPH_OVERVIEW)

        assert graph.time_from == 849712000
        assert len(graph.channels) == 1
        assert graph.graphs == ()

    def test_include_raw_keeps_the_frame(self) -> None:
        assert parse_navigator_graph_response(GRAPH_OVERVIEW, include_raw=True).raw_response == (
            GRAPH_OVERVIEW
        )

    def test_missing_graph_raises(self) -> None:
        with pytest.raises(IdmWebResponseError):
            parse_navigator_graph_response(json.dumps({"status": {}}))

    def test_invalid_json_raises(self) -> None:
        with pytest.raises(IdmWebResponseError):
            parse_navigator_graph_response("<html>")

    def test_non_object_raises(self) -> None:
        with pytest.raises(IdmWebResponseError):
            parse_navigator_graph_response("[]")

    @pytest.mark.asyncio
    async def test_client_sends_the_documented_frame(self) -> None:
        client = _StubClient([GRAPH_DETAIL])

        graph = await client.read_graph(graph_id=100, from_secs=86400, step_secs=15)

        assert client.captured == [
            {
                "controller": "graph",
                "command": "detail",
                "data": {"id": 100, "fromSecs": 86400, "stepSecs": 15},
            }
        ]
        assert len(graph.channels) == 2

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "from_secs", [0, -1, NAVIGATOR10_GRAPH_MAX_FROM_SECONDS + 1, 3600.0, True]
    )
    async def test_client_rejects_a_window_outside_the_served_range(self, from_secs: Any) -> None:
        client = _StubClient([GRAPH_DETAIL])

        with pytest.raises(ValueError):
            await client.read_graph(from_secs=from_secs)
        assert client.captured == []

    @pytest.mark.asyncio
    @pytest.mark.parametrize("step_secs", [-1, 1.5, False])
    async def test_client_rejects_an_invalid_step(self, step_secs: Any) -> None:
        client = _StubClient([GRAPH_DETAIL])

        with pytest.raises(ValueError):
            await client.read_graph(step_secs=step_secs)
        assert client.captured == []


class TestGraphCatalogParsing:
    def test_lists_every_channel_with_its_group(self) -> None:
        catalog = parse_navigator_graph_traverse_response(GRAPH_TRAVERSE)

        assert [(channel.id, channel.name, channel.bm, channel.group) for channel in catalog] == [
            (1, "T25x_AIN_TAUS", "B32", "N2_SITE"),
            (36, "T25x_EXT_REQ", "", "N2_SITE"),
            (2, "T25x_AIN_THP_FLOW", "B33", "N2_HEAT_PUMP"),
        ]
        assert catalog[1].type == "step"
        assert catalog[1].unit == ""

    def test_missing_group_list_raises(self) -> None:
        with pytest.raises(IdmWebResponseError):
            parse_navigator_graph_traverse_response(json.dumps({"graphTraverse": {}}))

    def test_invalid_json_raises(self) -> None:
        with pytest.raises(IdmWebResponseError):
            parse_navigator_graph_traverse_response("<html>")

    def test_non_object_raises(self) -> None:
        with pytest.raises(IdmWebResponseError):
            parse_navigator_graph_traverse_response("[]")

    @pytest.mark.asyncio
    async def test_client_sends_the_documented_frame(self) -> None:
        client = _StubClient([GRAPH_TRAVERSE])

        catalog = await client.read_graph_catalog()

        assert client.captured == [{"controller": "graph", "command": "traverse"}]
        assert len(catalog) == 3


class TestStatisticSeriesParsing:
    def test_returns_the_daily_rows_oldest_first(self) -> None:
        series = parse_navigator_statistic_series_response(
            STATISTIC_DAILY, period_type=NAVIGATOR10_STATISTIC_PERIOD_WEEKLY
        )

        assert series.name == "N2_RUNTIMEHEATPUMP"
        assert series.statistic_type == 0
        assert series.period_type == NAVIGATOR10_STATISTIC_PERIOD_WEEKLY
        assert [row.date for row in series.rows] == ["2026-12-03", "2026-12-04"]
        assert series.rows[1].values == {"defrost": 0.68, "heating": 14.33, "priority": 0.45}
        assert series.type_dict == {
            "defrost": "N2_DEFROST",
            "heating": "N2_HEATING",
            "priority": "N2_HOTWATER",
        }
        assert series.raw_response is None

    def test_a_frame_without_history_rows_is_empty(self) -> None:
        series = parse_navigator_statistic_series_response(STATISTIC_TODAY, period_type=1)

        assert series.rows == ()
        assert series.type_dict == {"defrost": "N2_DEFROST"}

    def test_a_danger_note_raises_with_the_controller_text(self) -> None:
        with pytest.raises(
            IdmWebResponseError, match="specified statistic type \\[1\\] is not avaiable!"
        ):
            parse_navigator_statistic_series_response(STATISTIC_NOTE, period_type=0)

    def test_missing_detail_raises(self) -> None:
        with pytest.raises(IdmWebResponseError, match="does not contain statisticDetail"):
            parse_navigator_statistic_series_response("{}", period_type=0)

    def test_invalid_json_raises(self) -> None:
        with pytest.raises(IdmWebResponseError):
            parse_navigator_statistic_series_response("<html>", period_type=0)

    @pytest.mark.asyncio
    async def test_client_sends_the_documented_frame(self) -> None:
        client = _StubClient([STATISTIC_DAILY])

        series = await client.read_statistic_series(
            NAVIGATOR10_STATISTIC_RUNTIME_HEATPUMP, NAVIGATOR10_STATISTIC_PERIOD_WEEKLY
        )

        assert client.captured == [
            {
                "controller": "statistic",
                "command": "detail",
                "data": {"statisticType": 0, "periodType": 3, "statisticSubType": None},
            }
        ]
        assert len(series.rows) == 2
        assert series.period_type == NAVIGATOR10_STATISTIC_PERIOD_WEEKLY

    @pytest.mark.asyncio
    async def test_the_type_the_firmware_lacks_raises(self) -> None:
        client = _StubClient([STATISTIC_NOTE])

        with pytest.raises(IdmWebResponseError):
            await client.read_statistic_series(1, include_raw=True)


class TestFloat32Remainder:
    """The controller writes 32-bit floats out in full; only the binary remainder goes."""

    def test_shortest_decimal_of_the_same_float32(self) -> None:
        from idm_heatpump.web import _float32_value

        # values as the owner's controller answered them on 2026-12-04
        assert _float32_value(95.96000000000001) == 95.96
        assert _float32_value(0.35000000000000003) == 0.35
        assert _float32_value(424.07000000000005) == 424.07
        assert _float32_value(673.74000000000001) == 673.74
        assert _float32_value(-0.059675805270671844) == -0.059675805
        assert _float32_value(0.027489008381962776) == 0.027489008

    def test_clean_values_pass_through(self) -> None:
        from idm_heatpump.web import _float32_value

        assert _float32_value(1.25) == 1.25
        assert _float32_value(-0.5) == -0.5
        assert _float32_value(0.0) == 0.0
        assert _float32_value(7.0) == 7.0
        assert _float32_value(float("nan")) != _float32_value(float("nan"))
        assert _float32_value(1e300) == 1e300

    def test_every_rounded_value_is_the_same_float32(self) -> None:
        import struct

        from idm_heatpump.web import _float32_value

        for raw in (
            95.96000000000001,
            0.35000000000000003,
            134.83999999999999,
            0.027489008381962776,
        ):
            assert struct.pack("<f", _float32_value(raw)) == struct.pack("<f", raw)

    def test_graph_points_arrive_without_the_remainder(self) -> None:
        frame = json.loads(GRAPH_DETAIL)
        frame["graphDetail"]["channels"][0]["data"]["849710000"] = 0.027489008381962776
        frame["graphDetail"]["channels"][0]["data"]["849715000"] = 95.96000000000001

        graph = parse_navigator_graph_response(json.dumps(frame))

        assert [(point.time, point.value) for point in graph.channels[0].points] == [
            (849710000, 0.027489008),
            (849715000, 95.96),
            (849720000, -0.5),
        ]

    def test_statistic_rows_arrive_without_the_remainder(self) -> None:
        frame = json.loads(STATISTIC_DAILY)
        first = frame["statisticDetail"]["data"]["daily"][0]
        first[next(key for key in first if key not in {"date", "idx"})] = 95.96000000000001

        series = parse_navigator_statistic_series_response(json.dumps(frame), period_type=0)

        assert 95.96000000000001 not in [
            value for row in series.rows for value in row.values.values()
        ]
        assert 95.96 in [value for row in series.rows for value in row.values.values()]
