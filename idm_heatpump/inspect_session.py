"""One-shot Navigator 10 inspection using the normal local network PIN."""

from __future__ import annotations

import argparse
import asyncio
import getpass
import ipaddress
import json
import math
import sys
import warnings

from idm_heatpump.technician import LAN, SIGN_OUT, read_technician_snapshot
from idm_heatpump.web import IdmNavigator10WebClient, IdmWebSettingUnavailableError

NAMES = ("N2_BIVALENCE_POINT_1", "N2_BIVALENCE_POINT_2", "N2_HOT_WATER_DESIRED_TEMP")


SERVICE_NAMES = (
    "N2_MIN_RUNTIME_COMPRESSOR",
    "N2_MIN_DWELL_TIME_COMPRESSOR",
    "N2_MOD_MIN_POWER_HEATING",
    "N2_MOD_MAX_POWER_HEATING",
    "N2_MOD_HOTWATER_POWER_MIN",
    "N2_MOD_HOTWATER_POWER_MAX",
    "N2_BIVALENCE_MIN_DWELL_TIME",
    "N2_BIVALENCE_MIN_RUNTIME",
    "N2_BIVALENCE_EVU",
)


async def snapshot(client: IdmNavigator10WebClient, *, service: bool = False) -> dict[str, object]:
    """Report only fixed numeric fields, never device strings or raw frames."""
    status = await client.read_status_overview()
    notifications = await client.read_notifications()
    report: dict[str, object] = {
        "userlevel": status.userlevel,
        "message_20005": any(item.code == "20005" for item in notifications.current),
        "root_items": len((await client.read_setting_overview()).items),
    }
    expected = 2 if service else 0
    if status.userlevel != expected or report["message_20005"] != service:
        return report
    tree = await client.read_settings_tree()
    report.update(truncated=tree.truncated, refused_pages=len(tree.unreachable))
    if tree.truncated:
        return report
    all_items = tree.items()
    values: dict[str, float | int] = {}
    for name in NAMES + SERVICE_NAMES if service else NAMES:
        matches = [item for item in all_items if item.name == name]
        if len(matches) != 1 or matches[0].type not in ("hparam", "iparam"):
            continue
        key = matches[0].setting_id
        try:
            detail = await client.read_setting_parameter(key)
        except IdmWebSettingUnavailableError:
            continue
        value = detail.value
        if (
            detail.setting_id == key
            and detail.name == name
            and isinstance(value, (float, int))
            and not isinstance(value, bool)
            and math.isfinite(value)
        ):
            values[name] = value
    if service:
        final = await client.read_status_overview()
        notes = await client.read_notifications()
        if final.userlevel != expected or not any(item.code == "20005" for item in notes.current):
            return {"session_changed": True}
    report["numeric_values"] = values
    return report


async def inspect_once(host: str, pin: str, *, service: bool = False) -> dict[str, object]:
    """Use a fresh session with no cache shared with the integration."""
    client = IdmNavigator10WebClient(host, pin)
    try:
        async with asyncio.timeout(60):
            return await snapshot(client, service=service)
    finally:
        await client.close()


def main() -> int:
    """Keep the network PIN out of arguments and exception output."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("host", type=ipaddress.IPv4Address)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument(
        "--service",
        action="store_true",
        help="Inspect selected fields during your manually opened session",
    )
    modes.add_argument(
        "--technician",
        action="store_true",
        help="Sign in once for a full allowlisted inspection. Manual sign-out required.",
    )
    args = parser.parse_args()
    host = args.host
    if not any(host in net for net in LAN):
        parser.error("Use a private LAN IPv4 address")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            pin = getpass.getpass("Local network PIN (not technician code): ")
            if args.technician:
                print("Technician access can affect other clients. " + SIGN_OUT, file=sys.stderr)
                code = getpass.getpass("Current technician code (one attempt): ")
        if args.technician:
            try:
                result = asyncio.run(read_technician_snapshot(str(host), pin, technician_code=code))
            finally:
                print(SIGN_OUT, file=sys.stderr)
        else:
            result = asyncio.run(inspect_once(str(host), pin, service=args.service))
    except (Exception, KeyboardInterrupt):
        print("Inspection stopped. Check local access and controller status.", file=sys.stderr)
        return 1
    print(json.dumps(result, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
