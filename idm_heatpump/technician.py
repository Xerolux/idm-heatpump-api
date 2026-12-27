"""Bounded local Navigator 10 technician inspection. No plant control operations."""

from __future__ import annotations

import asyncio
import ipaddress
import json
import math
import re

from .inspection_fields import ALLOWED_FIELDS
from .web import IdmNavigator10WebClient, parse_navigator_save_response

LAN = tuple(ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))
SIGN_OUT = (
    "Check the local Navigator. Sign out via Info system, trash icon on active 20005 only. "
    "Check that SERVICE disappears and recheck the original level and menu count."
)


class InspectionError(RuntimeError):
    """The result is uncertain. Check the controller before any further use."""


async def _level(client: IdmNavigator10WebClient, expected: int) -> bool:
    status = await client.read_status_overview()
    notes = await client.read_notifications()
    return status.userlevel == expected and (
        any(item.code == "20005" for item in notes.current) == (expected == 2)
    )


async def _sign_in(client: IdmNavigator10WebClient, code: str) -> None:
    if not await _level(client, 0):
        raise InspectionError("Controller is not at ordinary access level.")
    root = await client.read_setting_overview()
    actions = [x for x in root.items if x.name == "N2_CODE_ENTRY_EXPERT"]
    if len(actions) != 1 or actions[0].type != "action":
        raise InspectionError("No unique local technician sign-in.")
    key = actions[0].setting_id
    if not re.fullmatch(r"[0-9]+", key) or sum(x.setting_id == key for x in root.items) != 1:
        raise InspectionError("Ambiguous sign-in identifier.")
    # Authentication only. Never replay a save, even on a lost response.
    raw = await client._send_json_and_receive_text(
        {
            "controller": "setting",
            "command": "save",
            "data": {"settingId": key, "value": code},
        }
    )
    parse_navigator_save_response(raw, "settingSave")
    await asyncio.sleep(1.5)
    if not await _level(client, 2):
        raise InspectionError("Technician session not confirmed.")


def _filtered_value(name: str, value: object) -> float | int | str | None:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and math.isfinite(value):
        return value
    if not isinstance(value, str):
        return None
    if name == "N2_LANGUAGE" and re.fullmatch(r"[a-zA-Z_-]{1,14}", value):
        return value
    if "PROGRAM" in name and re.fullmatch(r"[01]{48}(?:(?:,[01]{48}){6})?", value):
        return value
    if re.fullmatch(r"-?[0-9]{1,5}(?:\.[0-9]{1,12})?", value):
        return float(value)
    return None


async def _inventory(client: IdmNavigator10WebClient) -> dict[str, object]:
    tree = await client.read_settings_tree(max_pages=100)
    values: dict[str, dict[str, object]] = {}
    seen: set[str] = set()
    skipped = 0
    for page in tree.pages:
        if page.name not in ALLOWED_FIELDS:
            continue
        for item in page.items:
            if not item.name or item.name not in ALLOWED_FIELDS[page.name]:
                continue
            key = item.setting_id
            if (
                item.type not in ("hparam", "iparam", "frwaparam", "vparam")
                or not re.fullmatch("[0-9]+", key)
                or key in seen
            ):
                continue
            if len(seen) >= 300:
                raise InspectionError("Inventory budget exceeded.")
            if len(seen) % 25 == 0 and not await _level(client, 2):
                raise InspectionError("User level changed.")
            seen.add(key)
            await asyncio.sleep(0.22)
            # Preserve switches and schedules that the numeric parameter parser omits.
            raw = await client._send_json_and_receive_text(
                {"controller": "setting", "command": "detail", "data": {"settingId": key}}
            )
            payload = json.loads(raw)
            detail = payload.get("settingDetail") if isinstance(payload, dict) else None
            if (
                not isinstance(detail, dict)
                or detail.get("id") != key
                or detail.get("name") != item.name
            ):
                skipped += 1
                continue
            value = _filtered_value(item.name, detail.get("value"))
            if value is None:
                skipped += 1
                continue
            fields = values.setdefault(page.name, {})
            if item.name in fields:
                raise InspectionError("Ambiguous parameter within page.")
            fields[item.name] = value
    if not await _level(client, 2):
        raise InspectionError("User level changed.")
    return {
        "readings": values,
        "truncated": tree.truncated,
        "refused_pages": len(tree.unreachable),
        "skipped_details": skipped,
        "manual_sign_out_required": True,
    }


async def read_technician_snapshot(
    host: str, network_pin: str, *, technician_code: str
) -> dict[str, object]:
    """Authorize once on a trusted LAN. The operator must sign out locally even on errors.

    Access can affect other clients. Never schedule this call, log credentials,
    or retry it automatically. Closing the socket does not end technician access.
    """
    address = ipaddress.IPv4Address(host)
    if not any(address in net for net in LAN) or not re.fullmatch("[0-9]+", technician_code):
        raise ValueError("A private LAN address and current numeric technician code are required.")
    try:
        client = IdmNavigator10WebClient(str(address), network_pin)
        try:
            async with asyncio.timeout(240):
                await _sign_in(client, technician_code)
                return await _inventory(client)
        finally:
            await client.close()
    except Exception:
        # Remote notes and transport errors may include application secrets.
        pass
    raise InspectionError("No verified snapshot. Do not retry automatically. " + SIGN_OUT)
