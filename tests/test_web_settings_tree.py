"""Tests for the Navigator 10 settings tree: notes, page listings and name lookup.

Every frame shape here is the one a live Navigator 10 answered with on
18 December 2026 (jsonVersion 11, userlevel 0): the three error notes of the
``setting`` controller, the page listing of ``setting/overview`` starting at
the root ``-1`` and the leaf note. IDs, names and types are structural and
reproduce the capture; the values in the parameter definitions are synthetic.
"""

from __future__ import annotations

import json
import time
from typing import Any

import pytest

from idm_heatpump import (
    NAVIGATOR10_DHW_SETPOINT_PARAM,
    NAVIGATOR10_DHW_SETPOINT_SETTING_ID,
    NAVIGATOR10_DHW_SETPOINT_SETTING_NAME,
    NAVIGATOR10_HOT_WATER_STATION_NAME_PREFIX,
    NAVIGATOR10_SETTING_PAGE_TYPES,
    NAVIGATOR10_SETTINGS_ROOT_ID,
    IdmNavigator10WebClient,
    IdmWebResponseError,
    IdmWebSettingItem,
    IdmWebSettingPage,
    IdmWebSettingsTree,
    IdmWebSettingUnavailableError,
    parse_navigator_setting_overview_response,
    parse_navigator_setting_parameter,
)
from idm_heatpump.web import IdmWebWebSocketError

# --- Frames ---------------------------------------------------------------


def setting_note(text: str) -> str:
    """The envelope every captured ``setting`` error note came in."""
    return json.dumps(
        {"remoteSessionId": "x", "setting": {"note": {"text": text, "type": "danger"}}}
    )


NOT_FOUND = setting_note(
    f"no setting item found for setting id [{NAVIGATOR10_DHW_SETPOINT_SETTING_ID}]!"
)
NOT_A_DETAIL_ITEM = setting_note("setting item [4488] is not a setting detail item!")
NOT_ACCESSIBLE = setting_note("setting item [13259] is not accessible!")
# A leaf answers ``overview`` with a note and the page it sits on.
NO_CHILDREN = json.dumps(
    {
        "remoteSessionId": "x",
        "setting": {
            "note": {"text": "no children found for setting id [13256]!", "type": "danger"},
            "redirect": {
                "command": "overview",
                "controller": "setting",
                "data": {"settingId": "13231"},
            },
        },
    }
)

ROOT_ITEMS: list[dict[str, Any]] = [
    {"id": "4488", "idx": 2, "name": "N2_GENERAL_SETTINGS", "type": "sub"},
    {"id": "4747", "idx": 3, "name": "N2_INFORMATIONS", "type": "sub"},
    {"id": "6735", "idx": 7, "name": "N2_HEATING_CIRCUIT", "type": "sub"},
    {"id": "9878", "idx": 8, "name": "N2_BUFFER_MANAGEMENT", "type": "sub"},
    {"id": "10151", "idx": 9, "name": "N2_DHW_HEATING", "type": "sub"},
    {"id": "10256", "idx": 10, "name": "N2_PV", "type": "sub"},
    {"id": "10424", "idx": 13, "name": "N2_SMART_GRID", "type": "sub"},
    {"id": "11040", "idx": 18, "name": "N2_BIVALENCE", "type": "sub"},
    {"id": "12503", "idx": 28, "name": "N2_CODE_ENTRY_EXPERT", "type": "action"},
]

HWS_ITEM: dict[str, Any] = {
    "displayValue": "48.0 <->N2_GRAD<->",
    "id": NAVIGATOR10_DHW_SETPOINT_SETTING_ID,
    "idx": 1,
    "name": NAVIGATOR10_DHW_SETPOINT_SETTING_NAME,
    "type": "hparam",
}


def setting_page(page_id: str, name: str, items: list[dict[str, Any]]) -> str:
    return json.dumps(
        {"remoteSessionId": "x", "setting": {"id": page_id, "items": items, "name": name}}
    )


def setting_detail(setting_id: str, *, param: str = NAVIGATOR10_DHW_SETPOINT_PARAM) -> str:
    return json.dumps(
        {
            "remoteSessionId": "x",
            "settingDetail": {
                "def": 46,
                "description": "N2D_HOT_WATER_DESIRED_TEMP",
                "id": setting_id,
                "increment": "0.5",
                "max": 60,
                "min": 30,
                "name": NAVIGATOR10_DHW_SETPOINT_SETTING_NAME,
                "param": param,
                "redirectId": "13231",
                "type": "float",
                "unit": "N2_GRAD",
                "value": 48,
            },
        }
    )


FRESHWATER_SAVE_SUCCESS = json.dumps(
    {
        "remoteSessionId": "x",
        "freshwaterSave": {
            "note": {"text": "value has been saved successfully!", "type": "success"}
        },
    }
)

# The pages of the captured tree that matter here, keyed by page ID.
Page = tuple[str, list[dict[str, Any]]]

TREE: dict[str, Page] = {
    "-1": ("N2_SETTINGS", ROOT_ITEMS),
    "4488": (
        "N2_GENERAL_SETTINGS",
        [
            {"id": "4537", "idx": 3, "name": "N2_SETDATETIME", "type": "iparam"},
            {"id": "4544", "idx": 5, "name": "N2_HC_ROOM_DESCRIPTION", "type": "sub"},
            {"id": "4614", "idx": 6, "name": "N2_NETWORK_SETTINGS", "type": "sub"},
            {"id": "4740", "idx": 20, "name": "N2_SYSTEM_REBOOT", "type": "action"},
        ],
    ),
    "4544": (
        "N2_HC_ROOM_DESCRIPTION",
        [{"id": "4551", "idx": 1, "name": "N2_HEAT_PUMP", "type": "sub"}],
    ),
    "4551": (
        "N2_HEAT_PUMP",
        [
            {"id": "4558", "idx": 1, "name": "HCA_DESCRIPTION", "type": "iparam"},
            {"id": "4579", "idx": 2, "name": "HCD_DESCRIPTION", "type": "iparam"},
        ],
    ),
    "4614": (
        "N2_NETWORK_SETTINGS",
        [
            {"id": "4621", "idx": 1, "name": "N2_NETWORK_INFORMATIONS", "type": "info"},
            {"id": "4628", "idx": 2, "name": "N2_DHCP", "type": "iparam"},
            {"id": "4635", "idx": 3, "name": "N2_IP_ADDRESS", "type": "action"},
            {"id": "4656", "idx": 5, "name": "N2_MYIDM", "type": "iparam"},
            {"id": "4663", "idx": 7, "name": "N2_NETWORK_LOCAL_CODE", "type": "iparam"},
            {"id": "13351", "idx": 10, "name": "N2_PING", "type": "execute"},
        ],
    ),
    "4845": ("N2_MISC", [{"id": "4852", "idx": 1, "name": "N2_LICENSE", "type": "iparam"}]),
    "4747": (
        "N2_INFORMATIONS",
        [
            {"id": "4754", "idx": 1, "name": "N2_SYSTEM_INFO", "type": "info"},
            {"id": "4761", "idx": 2, "name": "N2_INPUTS_OUTPUTS_INFO", "type": "sub"},
            {"id": "13259", "idx": 3, "name": "N2_HWS_INFO", "type": "info"},
            {"id": "4845", "idx": 14, "name": "N2_MISC", "type": "sub"},
        ],
    ),
    "4761": (
        "N2_INPUTS_OUTPUTS_INFO",
        [{"id": "4768", "idx": 1, "name": "N2_SENSORS", "type": "info"}],
    ),
    "6735": (
        "N2_HEATING_CIRCUIT",
        [{"id": "6742", "idx": 1, "name": "N2_HEATING_CIRCUIT_A", "type": "sub"}],
    ),
    "6742": (
        "N2_HEATING_CIRCUIT_A",
        [{"id": "6805", "idx": 1, "name": "N2_HC_A_MODE", "type": "hparam"}],
    ),
    "9878": (
        "N2_BUFFER_MANAGEMENT",
        [{"id": "9885", "idx": 1, "name": "N2_DHW_BUFFER", "type": "sub"}],
    ),
    "9885": (
        "N2_DHW_BUFFER",
        [{"id": "9941", "idx": 1, "name": "N2_HOTWATER_CHARGE", "type": "sub"}],
    ),
    "9941": (
        "N2_HOTWATER_CHARGE",
        [
            {
                "displayValue": "50 <->N2_GRAD<->",
                "id": "9948",
                "idx": 1,
                "name": "N2_HOTWATER_MAX_TEMP",
                "type": "hparam",
            },
            {
                "displayValue": "46 <->N2_GRAD<->",
                "id": "9955",
                "idx": 2,
                "name": "N2_HOTWATER_MIN_TEMP",
                "type": "hparam",
            },
        ],
    ),
    "10151": (
        "N2_DHW_HEATING",
        [
            {"id": "10207", "idx": 1, "name": "N2_HW_CIRCULATION", "type": "sub"},
            {"id": "13231", "idx": 2, "name": "N2_HWS_3", "type": "sub"},
        ],
    ),
    "10207": (
        "N2_HW_CIRCULATION",
        [{"id": "10221", "idx": 1, "name": "N2_CIRCULATION_RUNTIME", "type": "hparam"}],
    ),
    "10256": ("N2_PV", [{"id": "10263", "idx": 1, "name": "N2_PV_POWER", "type": "info"}]),
    "10424": (
        "N2_SMART_GRID",
        [{"id": "10431", "idx": 1, "name": "N2_EVU_PROGRAM", "type": "hparam"}],
    ),
    "11040": (
        "N2_BIVALENCE",
        [{"id": "11047", "idx": 1, "name": "N2_BIVALENCE_AUXILIARY_HEAT_1", "type": "sub"}],
    ),
    "11047": (
        "N2_BIVALENCE_AUXILIARY_HEAT_1",
        [{"id": "11068", "idx": 1, "name": "N2_BIVALENCE_POINT_1", "type": "hparam"}],
    ),
    "13231": ("N2_HWS_3", [HWS_ITEM]),
}

# A plant that keeps the hot-water setpoint item under another numeric ID.
OTHER_ID = "14001"
OTHER_TREE: dict[str, Page] = {
    **TREE,
    "13231": ("N2_HWS_3", [{**HWS_ITEM, "id": OTHER_ID}]),
}
# A plant without a fresh-water-station page in its end-user settings tree.
TREE_WITHOUT_HWS: dict[str, Page] = {
    **TREE,
    "10151": (
        "N2_DHW_HEATING",
        [{"id": "10207", "idx": 1, "name": "N2_HW_CIRCULATION", "type": "sub"}],
    ),
}

# Breadth-first order of the captured tree: the eight top-level pages, then
# their sub-pages, then the third level.
FULL_TREE_ORDER = [
    "-1",
    "4488",
    "4747",
    "6735",
    "9878",
    "10151",
    "10256",
    "10424",
    "11040",
    "4544",
    "4614",
    "4761",
    "4845",
    "6742",
    "9885",
    "10207",
    "13231",
    "11047",
    "4551",
    "9941",
]


class _TreeClient(IdmNavigator10WebClient):
    """A controller whose settings tree and parameter definitions come from dictionaries.

    ``gated`` pages answer the inaccessible note, pages missing from ``pages``
    the not-found note. ``detail`` answers come from ``details`` by setting ID.
    A freshwater save always succeeds.
    """

    def __init__(
        self,
        pages: dict[str, Page],
        details: dict[str, str],
        *,
        gated: frozenset[str] = frozenset(),
        broken: frozenset[str] = frozenset(),
    ) -> None:
        super().__init__(host="192.0.2.10", pin="1234", request_delay=0)
        self.pages = pages
        self.details = details
        self.gated = gated
        self.broken = broken
        self.captured: list[dict[str, Any]] = []

    async def connect(self) -> None:
        return None

    async def _send_json_and_receive_text(self, payload: dict[str, Any]) -> str:
        self.captured.append(payload)
        if payload["controller"] == "system.freshwater":
            return FRESHWATER_SAVE_SUCCESS
        assert payload["controller"] == "setting"
        setting_id = str(payload["data"]["settingId"])
        if setting_id in self.broken:
            return "<html>not json</html>"
        if payload["command"] == "overview":
            if setting_id in self.gated:
                return setting_note(f"setting item [{setting_id}] is not accessible!")
            page = self.pages.get(setting_id)
            if page is None:
                return setting_note(f"no setting item found for setting id [{setting_id}]!")
            return setting_page(setting_id, *page)
        assert payload["command"] == "detail"
        detail = self.details.get(setting_id)
        if detail is None:
            return setting_note(f"no setting item found for setting id [{setting_id}]!")
        return detail


def _listed_ids(client: _TreeClient) -> list[str]:
    return [str(request["data"]["settingId"]) for request in client.captured]


# --- Error notes ----------------------------------------------------------


class TestSettingNotes:
    @pytest.mark.parametrize(
        ("frame", "setting_id", "reason"),
        [
            (NOT_FOUND, NAVIGATOR10_DHW_SETPOINT_SETTING_ID, "not_found"),
            (NOT_A_DETAIL_ITEM, "4488", "not_a_detail_item"),
            (NOT_ACCESSIBLE, "13259", "not_accessible"),
        ],
    )
    def test_known_note_raises_the_dedicated_error(
        self, frame: str, setting_id: str, reason: str
    ) -> None:
        with pytest.raises(IdmWebSettingUnavailableError) as info:
            parse_navigator_setting_parameter(frame)

        error = info.value
        assert error.setting_id == setting_id
        assert error.reason == reason
        assert setting_id in error.note and error.note in str(error)
        assert isinstance(error, IdmWebResponseError)

    @pytest.mark.parametrize(
        "frame",
        [
            '{"setting": {}}',
            "[]",
            "invalid",
            # A truncated note is not one of the confirmed answers.
            setting_note("setting item [13256] is not accessible"),
            setting_note("data is empty!"),
            setting_note("no setting item found for setting id [13256]"),
            '{"setting": {"note": {"text": ["setting item [13256] is not accessible!"]}}}',
            '{"other": {"note": {"text": "setting item [13256] is not accessible!", "type": "danger"}}}',
        ],
    )
    def test_any_other_answer_stays_the_generic_response_error(self, frame: str) -> None:
        with pytest.raises(IdmWebResponseError) as info:
            parse_navigator_setting_parameter(frame)

        assert type(info.value) is IdmWebResponseError

    @pytest.mark.parametrize("reason_frame", [NOT_FOUND, NOT_ACCESSIBLE, NOT_A_DETAIL_ITEM])
    @pytest.mark.asyncio
    async def test_read_reports_the_note_for_the_requested_setting(self, reason_frame: str) -> None:
        setting_id = json.loads(reason_frame)["setting"]["note"]["text"].split("[")[1].split("]")[0]
        client = _TreeClient(TREE, {}, broken=frozenset())

        async def answer(payload: dict[str, Any]) -> str:
            client.captured.append(payload)
            return reason_frame

        client._send_json_and_receive_text = answer  # type: ignore[method-assign]
        with pytest.raises(IdmWebSettingUnavailableError) as info:
            await client.read_setting_parameter(setting_id)

        assert info.value.setting_id == setting_id
        assert info.value.reason in {"not_found", "not_accessible", "not_a_detail_item"}

    @pytest.mark.parametrize("frame", [NOT_FOUND, NOT_ACCESSIBLE])
    @pytest.mark.asyncio
    async def test_read_rejects_a_note_that_names_another_setting(self, frame: str) -> None:
        client = _TreeClient(TREE, {})

        async def answer(payload: dict[str, Any]) -> str:
            client.captured.append(payload)
            return frame

        client._send_json_and_receive_text = answer  # type: ignore[method-assign]
        with pytest.raises(IdmWebResponseError, match="names setting") as info:
            await client.read_setting_parameter("4768")

        assert type(info.value) is IdmWebResponseError


# --- Page listings --------------------------------------------------------


class TestSettingOverview:
    def test_parses_the_captured_hot_water_page(self) -> None:
        page = parse_navigator_setting_overview_response(
            setting_page("13231", "N2_HWS_3", [HWS_ITEM]), setting_id="13231", include_raw=True
        )

        assert page == IdmWebSettingPage(
            setting_id="13231",
            name="N2_HWS_3",
            items=(
                IdmWebSettingItem(
                    setting_id=NAVIGATOR10_DHW_SETPOINT_SETTING_ID,
                    name=NAVIGATOR10_DHW_SETPOINT_SETTING_NAME,
                    type="hparam",
                    index=1,
                ),
            ),
            raw_response=page.raw_response,
        )
        # The raw frame is opt-in and still carries what the controller sent.
        assert page.raw_response is not None
        assert "displayValue" in page.raw_response

    def test_parses_the_captured_root_listing(self) -> None:
        page = parse_navigator_setting_overview_response(
            setting_page("-1", "N2_SETTINGS", ROOT_ITEMS), setting_id=NAVIGATOR10_SETTINGS_ROOT_ID
        )

        assert page.name == "N2_SETTINGS"
        assert [(item.setting_id, item.index) for item in page.items] == [
            (item["id"], item["idx"]) for item in ROOT_ITEMS
        ]
        assert {item.type for item in page.items} == {"sub", "action"}

    def test_the_listing_carries_structure_but_no_values(self) -> None:
        """Display values stay out of the parsed page.

        The controller shows every item's current value in a listing, and the
        network settings page shows the local network code — the web PIN —
        that way (seen live, December 2026). A consumer that walks the tree
        must not end up holding it by accident.
        """
        frame = setting_page(
            "4614",
            "N2_NETWORK_SETTINGS",
            [
                {
                    "displayValue": False,
                    "id": "4628",
                    "idx": 2,
                    "name": "N2_DHCP",
                    "type": "iparam",
                },
                {
                    "displayValue": 4321,
                    "id": "4663",
                    "idx": 7,
                    "name": "N2_NETWORK_LOCAL_CODE",
                    "type": "iparam",
                },
                {
                    "displayValue": "300 <->N2_SEK<->",
                    "id": "4670",
                    "idx": 9,
                    "name": "N2_DISPLAY_TIMEOUT",
                    "type": "iparam",
                },
            ],
        )

        page = parse_navigator_setting_overview_response(frame, setting_id="4614")

        assert [(item.setting_id, item.name) for item in page.items] == [
            ("4628", "N2_DHCP"),
            ("4663", "N2_NETWORK_LOCAL_CODE"),
            ("4670", "N2_DISPLAY_TIMEOUT"),
        ]
        assert not hasattr(IdmWebSettingItem, "display_value")
        assert "4321" not in repr(page) and "4321" not in str(page)
        assert (
            "4321"
            in parse_navigator_setting_overview_response(
                frame, setting_id="4614", include_raw=True
            ).raw_response
        )

    def test_a_leaf_comes_back_as_a_page_without_items(self) -> None:
        page = parse_navigator_setting_overview_response(NO_CHILDREN, setting_id="13256")

        assert page == IdmWebSettingPage(setting_id="13256")

    def test_the_leaf_note_must_name_the_requested_setting(self) -> None:
        with pytest.raises(IdmWebResponseError) as info:
            parse_navigator_setting_overview_response(NO_CHILDREN, setting_id="13231")

        assert type(info.value) is IdmWebResponseError

    @pytest.mark.parametrize(
        ("frame", "reason"),
        [
            (setting_note("no setting item found for setting id [13000]!"), "not_found"),
            (setting_note("setting item [13000] is not accessible!"), "not_accessible"),
            (
                setting_note("setting item [13000] is not a setting detail item!"),
                "not_a_detail_item",
            ),
        ],
    )
    def test_a_known_note_for_the_requested_setting_raises(self, frame: str, reason: str) -> None:
        with pytest.raises(IdmWebSettingUnavailableError) as info:
            parse_navigator_setting_overview_response(frame, setting_id="13000")

        assert info.value.reason == reason
        assert info.value.setting_id == "13000"

    @pytest.mark.parametrize(
        "frame",
        [
            "{}",
            "[]",
            "invalid",
            setting_note("data is empty!"),
            setting_note("no setting item found for setting id [13001]!"),
            '{"setting": {"id": "13000", "items": "not a list"}}',
        ],
    )
    def test_an_unknown_listing_stays_the_generic_response_error(self, frame: str) -> None:
        with pytest.raises(IdmWebResponseError) as info:
            parse_navigator_setting_overview_response(frame, setting_id="13000")

        assert type(info.value) is IdmWebResponseError

    @pytest.mark.asyncio
    async def test_the_client_lists_the_root_by_default(self) -> None:
        client = _TreeClient(TREE, {})

        page = await client.read_setting_overview()

        assert page.setting_id == "-1"
        assert len(page.items) == len(ROOT_ITEMS)
        assert client.captured == [
            {"controller": "setting", "command": "overview", "data": {"settingId": "-1"}}
        ]

    @pytest.mark.asyncio
    async def test_the_client_rejects_an_empty_setting_id(self) -> None:
        client = _TreeClient(TREE, {})

        with pytest.raises(ValueError, match="setting_id must not be empty"):
            await client.read_setting_overview(" ")

        assert client.captured == []


# --- Lookup by name -------------------------------------------------------


class TestFindSettingItem:
    @pytest.mark.asyncio
    async def test_walks_the_whole_tree_breadth_first(self) -> None:
        client = _TreeClient(TREE, {})

        item = await client.find_setting_item(NAVIGATOR10_DHW_SETPOINT_SETTING_NAME)

        assert item == IdmWebSettingItem(
            setting_id=NAVIGATOR10_DHW_SETPOINT_SETTING_ID,
            name=NAVIGATOR10_DHW_SETPOINT_SETTING_NAME,
            type="hparam",
            index=1,
        )
        assert _listed_ids(client) == FULL_TREE_ORDER
        assert all(request["command"] == "overview" for request in client.captured)

    @pytest.mark.asyncio
    async def test_the_tree_is_read_once_per_client(self) -> None:
        client = _TreeClient(TREE, {})
        first = await client.find_setting_item(NAVIGATOR10_DHW_SETPOINT_SETTING_NAME)
        frames = len(client.captured)

        # A second name, a repeated one and the tree itself cost no frame.
        assert await client.find_setting_item(NAVIGATOR10_DHW_SETPOINT_SETTING_NAME) is first
        assert await client.find_setting_item("N2_HOTWATER_MAX_TEMP") is not None
        assert (await client.read_settings_tree()).find_item("N2_HOTWATER_MIN_TEMP") is not None
        assert len(client.captured) == frames

        # A fresh client sees the tree again.
        again = _TreeClient(TREE, {})
        assert await again.find_setting_item(NAVIGATOR10_DHW_SETPOINT_SETTING_NAME) == first
        assert len(again.captured) == frames

    @pytest.mark.asyncio
    async def test_a_name_no_page_lists_is_none(self) -> None:
        client = _TreeClient(TREE, {})

        assert await client.find_setting_item("N2_NOT_A_PARAMETER") is None
        assert _listed_ids(client) == FULL_TREE_ORDER

    @pytest.mark.asyncio
    async def test_a_refused_page_ends_only_its_own_branch(self) -> None:
        client = _TreeClient(TREE, {}, gated=frozenset({"13231"}))

        assert await client.find_setting_item(NAVIGATOR10_DHW_SETPOINT_SETTING_NAME) is None

        # Every other page was listed; the refused one was asked for once.
        assert _listed_ids(client).count("13231") == 1
        assert set(_listed_ids(client)) == set(FULL_TREE_ORDER)

    @pytest.mark.asyncio
    async def test_a_malformed_page_aborts_the_walk_and_caches_nothing(self) -> None:
        client = _TreeClient(TREE, {}, broken=frozenset({"4747"}))

        with pytest.raises(IdmWebResponseError):
            await client.find_setting_item(NAVIGATOR10_DHW_SETPOINT_SETTING_NAME)

        assert _listed_ids(client) == ["-1", "4488", "4747"]
        client.broken = frozenset()
        assert await client.find_setting_item(NAVIGATOR10_DHW_SETPOINT_SETTING_NAME) is not None

    @pytest.mark.asyncio
    async def test_the_page_budget_bounds_the_walk(self) -> None:
        client = _TreeClient(TREE, {})

        assert (
            await client.find_setting_item(NAVIGATOR10_DHW_SETPOINT_SETTING_NAME, max_pages=3)
            is None
        )
        assert _listed_ids(client) == ["-1", "4488", "4747"]

    @pytest.mark.asyncio
    async def test_rejects_an_empty_name_and_a_budget_below_one(self) -> None:
        client = _TreeClient(TREE, {})

        with pytest.raises(ValueError, match="name must not be empty"):
            await client.find_setting_item(" ")
        with pytest.raises(ValueError, match="max_pages"):
            await client.find_setting_item(NAVIGATOR10_DHW_SETPOINT_SETTING_NAME, max_pages=0)

        assert client.captured == []


class TestSettingsTree:
    @pytest.mark.asyncio
    async def test_lists_every_page_breadth_first_with_its_items(self) -> None:
        client = _TreeClient(TREE, {})

        tree = await client.read_settings_tree()

        assert isinstance(tree, IdmWebSettingsTree)
        assert tree.complete
        assert tree.unreachable == ()
        assert [page.setting_id for page in tree.pages] == FULL_TREE_ORDER
        assert len(tree.items()) == sum(len(items) for _, items in TREE.values())
        assert _listed_ids(client) == FULL_TREE_ORDER
        assert all(request["command"] == "overview" for request in client.captured)

    @pytest.mark.asyncio
    async def test_page_entries_are_items_too(self) -> None:
        """A sub-page is an item of its parent, present even when it cannot be opened."""
        tree = await _TreeClient(TREE, {}).read_settings_tree()

        station_page = tree.find_item("N2_HWS_3")
        assert (
            station_page is not None
            and station_page.type == "sub"
            and station_page.setting_id == "13231"
        )
        assert tree.has_item_named(NAVIGATOR10_HOT_WATER_STATION_NAME_PREFIX)
        assert tree.has_item_named("N2_HWS_INFO")
        assert not tree.has_item_named("N2_HOT_WATER_STATION_")
        setpoint = tree.find_item(NAVIGATOR10_DHW_SETPOINT_SETTING_NAME)
        assert setpoint is not None and setpoint.setting_id == NAVIGATOR10_DHW_SETPOINT_SETTING_ID
        assert tree.find_item(" N2_HOT_WATER_DESIRED_TEMP ") == setpoint
        assert tree.find_item("N2_NOT_A_PARAMETER") is None

    @pytest.mark.asyncio
    async def test_the_hot_water_station_leaves_two_traces_in_the_tree(self) -> None:
        """What tells a station plant from a storage-tank plant on the confirmed firmware."""
        station = await _TreeClient(TREE, {}).read_settings_tree()
        tank_only = await _TreeClient(TREE_WITHOUT_HWS, {}).read_settings_tree()

        def station_pages(tree: IdmWebSettingsTree) -> tuple[str, ...]:
            return tuple(
                item.name
                for item in tree.items()
                if item.name is not None
                and item.name.startswith(NAVIGATOR10_HOT_WATER_STATION_NAME_PREFIX)
                and item.type in NAVIGATOR10_SETTING_PAGE_TYPES
            )

        assert station_pages(station) == ("N2_HWS_3",)
        assert station.find_item(NAVIGATOR10_DHW_SETPOINT_SETTING_NAME) is not None
        # Without a station the settings page and its setpoint are gone. The
        # info entry is still listed here on purpose: whether a plant without
        # a station shows it is not known, so it must not decide anything.
        assert station_pages(tank_only) == ()
        assert tank_only.find_item(NAVIGATOR10_DHW_SETPOINT_SETTING_NAME) is None
        assert tank_only.find_item("N2_HWS_INFO") is not None
        # Both plants charge a storage tank; that alone tells them apart from nothing.
        assert tank_only.find_item("N2_HOTWATER_MAX_TEMP") is not None

    @pytest.mark.asyncio
    async def test_a_complete_walk_is_cached(self) -> None:
        client = _TreeClient(TREE, {})
        first = await client.read_settings_tree()

        assert await client.read_settings_tree() is first
        assert len(_listed_ids(client)) == len(FULL_TREE_ORDER)

    @pytest.mark.asyncio
    async def test_a_refused_page_is_reported_and_the_walk_stays_complete(self) -> None:
        client = _TreeClient(TREE, {}, gated=frozenset({"13231"}))

        tree = await client.read_settings_tree()

        assert tree.complete
        assert tree.unreachable == ("13231",)
        assert [page.setting_id for page in tree.pages] == [
            page for page in FULL_TREE_ORDER if page != "13231"
        ]
        # The station page is closed to this session, but its entry is still listed.
        assert tree.has_item_named(NAVIGATOR10_HOT_WATER_STATION_NAME_PREFIX)
        assert tree.find_item(NAVIGATOR10_DHW_SETPOINT_SETTING_NAME) is None

    @pytest.mark.asyncio
    async def test_a_truncated_walk_is_returned_but_not_cached(self) -> None:
        client = _TreeClient(TREE, {})

        short = await client.read_settings_tree(max_pages=4)

        assert short.truncated and not short.complete
        assert [page.setting_id for page in short.pages] == FULL_TREE_ORDER[:4]
        assert _listed_ids(client) == FULL_TREE_ORDER[:4]

        whole = await client.read_settings_tree()

        assert whole.complete
        assert _listed_ids(client) == FULL_TREE_ORDER[:4] + FULL_TREE_ORDER

    @pytest.mark.asyncio
    async def test_a_malformed_page_raises_and_caches_nothing(self) -> None:
        client = _TreeClient(TREE, {}, broken=frozenset({"4761"}))

        with pytest.raises(IdmWebResponseError):
            await client.read_settings_tree()

        assert _listed_ids(client) == FULL_TREE_ORDER[:11] + ["4761"]
        client.broken = frozenset()
        assert (await client.read_settings_tree()).complete

    @pytest.mark.asyncio
    async def test_rejects_a_budget_below_one(self) -> None:
        client = _TreeClient(TREE, {})

        with pytest.raises(ValueError, match="max_pages"):
            await client.read_settings_tree(max_pages=0)

        assert client.captured == []

    @pytest.mark.asyncio
    async def test_the_walk_keeps_the_request_delay_between_pages(self) -> None:
        client = _TreeClient(TREE, {})
        client._request_delay = 0.01

        started = time.monotonic()
        await client.read_settings_tree()
        elapsed = time.monotonic() - started

        # Twenty of the 21 pages leave another page to list; the last one
        # empties the queue and is not followed by a pause.
        assert elapsed >= 15 * 0.01


class TestReadDhwSetpointSetting:
    @pytest.mark.asyncio
    async def test_the_confirmed_firmware_answers_with_one_request(self) -> None:
        client = _TreeClient(
            TREE,
            {
                NAVIGATOR10_DHW_SETPOINT_SETTING_ID: setting_detail(
                    NAVIGATOR10_DHW_SETPOINT_SETTING_ID
                )
            },
        )

        parameter = await client.read_dhw_setpoint_setting()

        assert parameter.param == NAVIGATOR10_DHW_SETPOINT_PARAM
        assert parameter.setting_id == NAVIGATOR10_DHW_SETPOINT_SETTING_ID
        assert parameter.min_value == 30 and parameter.max_value == 60
        assert client.captured == [
            {
                "controller": "setting",
                "command": "detail",
                "data": {"settingId": NAVIGATOR10_DHW_SETPOINT_SETTING_ID},
            }
        ]

    @pytest.mark.asyncio
    async def test_a_plant_that_keeps_the_item_elsewhere_is_read_by_name(self) -> None:
        client = _TreeClient(OTHER_TREE, {OTHER_ID: setting_detail(OTHER_ID)})

        parameter = await client.read_dhw_setpoint_setting()

        assert parameter.setting_id == OTHER_ID
        assert parameter.param == NAVIGATOR10_DHW_SETPOINT_PARAM
        commands = [request["command"] for request in client.captured]
        assert commands[0] == "detail"
        assert commands[1:-1] == ["overview"] * len(FULL_TREE_ORDER)
        assert commands[-1] == "detail"
        assert client.captured[-1]["data"] == {"settingId": OTHER_ID}

    @pytest.mark.asyncio
    async def test_an_id_that_is_another_parameter_falls_back_to_the_name(self) -> None:
        client = _TreeClient(
            OTHER_TREE,
            {
                NAVIGATOR10_DHW_SETPOINT_SETTING_ID: setting_detail(
                    NAVIGATOR10_DHW_SETPOINT_SETTING_ID, param="FW028"
                ),
                OTHER_ID: setting_detail(OTHER_ID),
            },
        )

        parameter = await client.read_dhw_setpoint_setting()

        assert parameter.setting_id == OTHER_ID
        assert parameter.param == NAVIGATOR10_DHW_SETPOINT_PARAM

    @pytest.mark.asyncio
    async def test_a_plant_without_the_item_reports_not_found_and_asks_once(self) -> None:
        client = _TreeClient(TREE_WITHOUT_HWS, {})

        with pytest.raises(IdmWebSettingUnavailableError) as info:
            await client.read_dhw_setpoint_setting()

        assert info.value.reason == "not_found"
        assert info.value.setting_id == NAVIGATOR10_DHW_SETPOINT_SETTING_ID
        assert NAVIGATOR10_DHW_SETPOINT_SETTING_NAME in info.value.note
        frames = len(client.captured)

        with pytest.raises(IdmWebSettingUnavailableError):
            await client.read_dhw_setpoint_setting()

        # The cached negative lookup leaves the one request for the confirmed ID.
        assert len(client.captured) == frames + 1

    @pytest.mark.asyncio
    async def test_a_namesake_that_is_not_freshwater_is_an_error(self) -> None:
        client = _TreeClient(
            TREE,
            {
                NAVIGATOR10_DHW_SETPOINT_SETTING_ID: setting_detail(
                    NAVIGATOR10_DHW_SETPOINT_SETTING_ID, param="FW999"
                )
            },
        )

        with pytest.raises(IdmWebResponseError, match="is parameter FW999") as info:
            await client.read_dhw_setpoint_setting()

        assert type(info.value) is IdmWebResponseError

    @pytest.mark.asyncio
    async def test_a_transport_failure_is_not_mistaken_for_an_absent_item(self) -> None:
        client = _TreeClient(TREE, {})

        async def fail(payload: dict[str, Any]) -> str:
            client.captured.append(payload)
            raise IdmWebWebSocketError("Navigator 10 websocket was closed by the device")

        client._send_json_and_receive_text = fail  # type: ignore[method-assign]
        with pytest.raises(IdmWebWebSocketError):
            await client.read_dhw_setpoint_setting()

        assert len(client.captured) == 1


class TestSaveDhwSetpoint:
    @pytest.mark.asyncio
    async def test_the_round_trip_on_the_confirmed_firmware_is_unchanged(self) -> None:
        client = _TreeClient(
            TREE,
            {
                NAVIGATOR10_DHW_SETPOINT_SETTING_ID: setting_detail(
                    NAVIGATOR10_DHW_SETPOINT_SETTING_ID
                )
            },
        )

        await client.save_dhw_setpoint(47.5)

        assert client.captured == [
            {
                "controller": "setting",
                "command": "detail",
                "data": {"settingId": NAVIGATOR10_DHW_SETPOINT_SETTING_ID},
            },
            {
                "controller": "system.freshwater",
                "command": "save",
                "data": {"parameterId": NAVIGATOR10_DHW_SETPOINT_PARAM, "value": 47.5},
            },
        ]

    @pytest.mark.asyncio
    async def test_the_write_uses_the_definition_the_tree_found(self) -> None:
        client = _TreeClient(OTHER_TREE, {OTHER_ID: setting_detail(OTHER_ID)})

        await client.save_dhw_setpoint(47.5)

        assert client.captured[-2]["data"] == {"settingId": OTHER_ID}
        assert client.captured[-1] == {
            "controller": "system.freshwater",
            "command": "save",
            "data": {"parameterId": NAVIGATOR10_DHW_SETPOINT_PARAM, "value": 47.5},
        }
        assert all(request["command"] != "save" for request in client.captured[:-1])

    @pytest.mark.asyncio
    async def test_nothing_is_sent_without_a_definition(self) -> None:
        client = _TreeClient(TREE_WITHOUT_HWS, {})

        with pytest.raises(IdmWebSettingUnavailableError):
            await client.save_dhw_setpoint(47.5)

        assert all(request["command"] != "save" for request in client.captured)

    @pytest.mark.parametrize("value", [29.5, 60.5])
    @pytest.mark.asyncio
    async def test_the_found_definition_bounds_the_write(self, value: float) -> None:
        client = _TreeClient(OTHER_TREE, {OTHER_ID: setting_detail(OTHER_ID)})

        with pytest.raises(ValueError, match="device-declared"):
            await client.save_dhw_setpoint(value)

        assert all(request["command"] != "save" for request in client.captured)
