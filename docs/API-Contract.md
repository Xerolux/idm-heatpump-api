# API Contract

This document defines the public compatibility contract for
`idm-heatpump-api`. It is intended for consumers such as the IDM Heatpump Home
Assistant custom integration and for maintainers preparing releases.

## Public Import Surface

Supported consumers should import from the package root:

```python
from idm_heatpump import IdmModbusClient, build_register_map
```

Optional local web supplement consumers should also import from the package root:

```python
from idm_heatpump import create_optional_navigator10_web_client
```

Consumers that create entities from local web supplement values can use
`WEB_VALUE_DESCRIPTIONS` for stable key metadata and `IdmWebData.get_value()` /
`IdmWebData.get_numeric()` for defensive value access.

### Navigator 10 home screen (demand reason)

`IdmNavigator10WebClient.read_home_detail()` returns an `IdmWebHomeDetail`:
the decoded demand reason of every home-screen widget (`IdmWebDemandReason`
with `operation_mode`, the `info` bitmask and the decoded `reason` slug), the
energy-flow `pv_power` / `grid_power` values, and the convenience flag
`pv_demand_active`. The decode is exported as
`decode_navigator10_demand_reason()` with the bit tables
`NAVIGATOR10_HEATING_DEMAND_REASON_BITS` /
`NAVIGATOR10_DHW_DEMAND_REASON_BITS`; `parse_navigator_home_response()` parses
a raw frame without a client. Navigator 10 only — the Navigator 2.0 HTTP
interface has no home controller. Reason slugs are stable API strings;
presentation labels belong to the consumer.

### Navigator 10 status and freshwater frames (2.7.0)

`IdmNavigator10WebClient.read_status_overview()` returns an `IdmWebStatus`
(`json_version`, `userlevel`, `language`, `notification_count`,
`timestamp_ms` — the controller clock in epoch milliseconds —,
`frost_protection_active`, `network`, `authentication_enabled`).
`IdmNavigator10WebClient.read_freshwater_overview()` returns an
`IdmWebFreshwater` (`circulation_active`, `status`, `system_mode`,
`temperature_top` / `temperature_bottom` as `IdmWebValue` in `°C`). Both are
backed by exported parsers (`parse_navigator_status_response` /
`parse_navigator_freshwater_response`) and parse defensively: keys the
firmware omits stay `None` instead of failing the snapshot. Navigator 10
only. The `statistic/detail` selectors are exported as
`NAVIGATOR10_STATISTIC_*` constants (statistic type and period), verified
frame by frame on a live controller; `read_statistics()` keeps its generic
`(statistic_type, period_type, prefix)` signature.

### Navigator 10 logged history and statistic series

`read_graph()` returns an `IdmWebGraph` from the `graph/detail` frame: the window
always ends at the controller's now, `from_secs` is its length and is capped at
`NAVIGATOR10_GRAPH_MAX_FROM_SECONDS` (1,000,000 seconds, about 11.6 days — the
controller serves the same shortened window for anything longer, so a longer
request raises `ValueError` instead of returning a misleading `time_from`). The
controller decimates the window to roughly 100-120 points per channel; `step_secs`
made no visible difference live. Points are keyed by controller-clock seconds
since 2000-01-01, the epoch of the SD-card raw log. `read_graph_catalog()` returns
the `graph/traverse` catalog: `IdmWebGraphCatalogChannel.id` is the raw-log
channel number (ids from 10000 on are virtual graph channels), `bm` the
`B…`/`M…` web sensor code where one exists. `read_statistic_series()` returns
dated rows oldest first and raises `IdmWebResponseError` carrying the
controller's note for a statistic type the firmware does not serve. All three
were verified live on one controller (jsonVersion 11, firmware
`T_NAV10_20.24-1580`, 2026-12-04) and are strictly read-only.

### Navigator 10 complete-plant system overview

`IdmNavigator10WebClient.read_system_overview()` returns an
`IdmWebSystemOverview` from the `system/overview` frame the shipped frontend
renders its system page from: the buffer block (`buffer_system_mode`,
`buffer_heating_temperature`), the energy-flow widget (`grid_power`,
`energyflow_signal`, `energyflow_type`), the domestic-hot-water summary
(`freshwater_*`), the heat-pump block (`heatpump_*` including the source
side) and `heating_circuits` — one `IdmWebSystemCircuit` per configured
circuit with `circuit_id`, `display_name`, temperatures, pump state and
`type`, the circuit's regulation type. The numbering of `type` is
firmware-defined and deliberately not decoded into labels here (a normally
regulated circuit reports `2`); the level-2 Heizsystem setting page
(`HS<x>01`) that exposes the labelled dropdown is display-level gated, while
this frame answers on a plain PIN session at userlevel 0 — the level-0
source for heating-circuit-type detection. The iON sub-block is owned by
`read_ion()` and not repeated. Exported parser:
`parse_navigator_system_overview_response()`. Every field parses
defensively; missing blocks stay `None`. Navigator 10 only; strictly
read-only for this overview endpoint.

### Navigator 10 settings tree (2.21.0)

A numeric settings-tree ID belongs to one firmware and plant; the item *name*
the controller lists (`N2_HOT_WATER_DESIRED_TEMP`) is what identifies a
parameter. `IdmNavigator10WebClient.read_setting_overview()` lists one page of
the end-user settings tree with `setting/overview` and returns an
`IdmWebSettingPage`: the page `name` and one `IdmWebSettingItem` (`setting_id`,
`name`, `type`, `index`) per entry. A listing carries no values on purpose: the
controller shows each item's value as a display value, and the network settings
page shows the local network code — the web PIN — that way, so a parsed item is
structure only and `include_raw=True` returns the frame as it was sent. The walk
starts at `NAVIGATOR10_SETTINGS_ROOT_ID` (`-1`), where the shipped frontend starts;
items of a type in `NAVIGATOR10_SETTING_PAGE_TYPES` are pages.
`find_setting_item(name)` reads the tree breadth first, descends into pages
only and returns the item with that name or `None`; the result is cached for
the lifetime of the client. `parse_navigator_setting_overview_response()`
parses a raw frame.

### One-shot local inspection

From a checkout with the web extra installed, run `python -m idm_heatpump.inspect_session <private-IPv4>` in an interactive terminal on a trusted LAN. The local WebSocket is unencrypted. Enter only the local network PIN at the hidden prompt. The command reports user level, presence of active notification 20005 and root item count. At level 0 without that message it also reports tree truncation and refused pages. When the walk finishes it includes matching numeric bivalence points and tap temperature if available. Missing keys mean unknown. This default mode never submits a technician code, acknowledges a message or writes a setting.

Only with permission and during your own manually opened local technician session, add `--service`. This asks for the network PIN only and requires both level 2 and active message 20005. It reads a fixed selection of compressor and second-stage timers, modulation limits, utility lock and temperature settings. It checks the session again before returning values. Never run this on a schedule. Sign out in the local Navigator under Info system using the trash icon next to 20005 and confirm that entry alone. Run the normal inspection again to check the original level and menu count. The CLI cannot establish who opened the session.

#### Sign in once for a technician snapshot

Only use this on your own trusted LAN with authorization and immediate access to the local Navigator. The login may grant technician access to other clients. Keep the controller supervised. Do not schedule this call, store the codes, pass them as command-line arguments or send the result to telemetry. The result can reveal household schedules.

Run `python -m idm_heatpump.inspect_session <private-IPv4> --technician`. Enter the network PIN followed by the current technician code at the hidden prompts. Both are strings. An operator application can instead call the following coroutine with secrets obtained interactively.

```python
from idm_heatpump.technician import read_technician_snapshot

async def inspect_plant(host: str, network_pin: str, current_code: str) -> dict[str, object]:
    return await read_technician_snapshot(
        host, network_pin, technician_code=current_code
    )
```

The client starts at level 0 and refuses a pre-existing technician session. The only save is the controller's named sign-in action. It sends the code once and checks level 2 and notification 20005. It reads a bounded set of known page and parameter names, ignores free text and action items, and checks session status during and after collection. There is no plant-setting write or notification acknowledgement. Unrecognized firmware may return fewer values. Stop on failure and check the local screen before doing anything else.

**After every attempt**, including timeout or cancellation, check the local Navigator. Sign out via Info system using the trash icon on active 20005 only. Verify the SERVICE label and extra menus disappear. Check the original level and menu count using the default command. If the message is missing while access remains elevated, keep the controller supervised and contact an authorized technician. Do not clear other notifications.

The result groups `readings` by controller page and parameter identifier. Numbers may be option indices. Booleans remain switches. Supported schedules contain 48 half-hour flags for one day or seven comma-separated days. `truncated`, `refused_pages` and `skipped_details` describe incomplete reads within the supported scope. Never assume a missing reading means zero. `manual_sign_out_required` is a reminder, not proof of logout.

A separate field inventory covered 41 pages with 238 selected entries. It returned 219 numeric values or option indices, seven switches, six schedules and one language value. Clock, history, licence and two circuit labels were omitted or had no scalar reading. Credentials, identifying data and action items were outside the inventory. This CLI intentionally reports a smaller set.

On one AERO ALM 6–15 (2026-12-25), the ordinary connection showed level 0 and nine root entries. Direct level 4 authentication was rejected. Authorized use of the local technician menu over WebSocket showed level 2 and 16 entries across connections. Acknowledging 20005 via the API removed the notification while elevated access persisted. Closing the socket was insufficient. The normal view was restored through the local Info system by acknowledging only 20005 and verifying level and menu count from a new connection. Neither the message nor an access level by itself proves write permission.

### Settings tree traversal

`read_settings_tree()` is the walk itself: one `setting/overview` frame per
page, breadth first from the root, returned as an `IdmWebSettingsTree` with
every listed page (`pages`, each with its items), the page IDs the controller
refused (`unreachable`) and `truncated` when the page budget ended the walk
early. `complete` says whether the walk reached every page it could;
`items()` flattens the tree, page entries included, so a page this access
level cannot open is still present by name in its parent's items;
`find_item(name)` and `has_item_named(prefix)` read it. A complete walk is
cached for the lifetime of the client and shared with `find_setting_item()`;
anything that concludes from the *absence* of an item has to check
`complete` first. No value is part of the tree (see above).

`NAVIGATOR10_HOT_WATER_STATION_NAME_PREFIX` (`N2_HWS_`) names the hot water
station as the tree lists it: the page entry `N2_HWS_3` below
`N2_DHW_HEATING` on a station plant, and the tapping setpoint
`NAVIGATOR10_DHW_SETPOINT_SETTING_NAME`, which the controller's own interface
dictionary defines "in systems with an iDM hot water station". The station's
flow, flow switch and pump rows (B108, B1, M22) are listed whether or not a
station is installed, and an idle station reads like a missing one, so values
cannot tell the two plants apart. Whether a plant without a station still
lists the information entry `N2_HWS_INFO` is not known; match page entries or
the setpoint item instead.

`read_dhw_setpoint_setting()` returns the `IdmWebSettingParameter` of the
hot-water setpoint (parameter `FW030`) wherever the controller keeps it. It
tries `NAVIGATOR10_DHW_SETPOINT_SETTING_ID` first and accepts it only when it
is `FW030`; otherwise it reads the item the tree lists under
`NAVIGATOR10_DHW_SETPOINT_SETTING_NAME`. `save_dhw_setpoint()` validates
against exactly that definition and sends nothing without one.

When the controller answers a `setting` request with one of its known error
notes — the item does not exist (`not_found`), is a page (`not_a_detail_item`)
or is level-gated (`not_accessible`) — the parsers raise
`IdmWebSettingUnavailableError`, an `IdmWebResponseError` that existing
handlers keep catching, with `setting_id`, `reason` and the controller's
`note`. `read_data()` skips a section for each of the three notes when the
note names the requested ID; a note naming another ID and every unknown shape
stay `IdmWebResponseError`. Navigator 10 only, strictly read-only, and
verified live on one controller (jsonVersion 11, userlevel 0, 2026-12-18).

### Error-code database

`get_error_code_info(code)` returns an `ErrorCodeInfo` for the vendor's
controller error numbering, or `None` for codes outside the database. The
data is read-only metadata decoded from the Windows service tool
configuration (NAV10 protocol session, 2026-09-27) and packaged as
`error_codes.json`; `scripts/generate_error_codes.py` regenerates it from a
capture that is deliberately not committed. `ErrorCodeInfo.display_text`
joins the affected component and the error kind exactly as the controller
display does (for example "Wärmepumpenvorlauf Maximaltemperatur");
`is_warning` marks warnings, and `user_description` / `service_description`
carry the vendor's German remediation texts where available. Codes 20–999 are
the controller message range the Modbus `internal_message` register reports;
the 10000+ blocks belong to attached devices. Texts are German only — the
vendor ships no English translations for these enums.

The package root `__all__` list is the public import contract. It is protected
by `tests/test_public_api.py`.

### Unsupported-register query

`IdmModbusClient.get_unsupported_registers()` is a supported public method for
polling consumers. It returns a sorted tuple of register names for which the
controller returned Modbus exception code 2 ("Illegal Data Address") during a
batch fallback. It excludes registers that became permanently failed only after
repeated register-specific errors. The result is retained for the lifetime of
the client and is cleared by `reset_failed_registers()`.

### Device answers that concern the whole endpoint

Acknowledge (5), Server Device Busy (6) and the gateway exceptions (10 and 11)
are never treated as a statement about the register that was asked for. Since
2.26.0 a group read answered this way is retried in place and then raised once
the retries are exhausted; it does not trigger the per-register fallback, and
it never counts toward a register's permanent failure. The same answer during
an individual fallback read aborts that read, and a model-detection probe
answered this way fails detection instead of reporting the register as not
implemented. Consumers that keep the code in the message rather than in
`IdmDeviceError.exception_code` are recognised through the rendered
`exception_code=<N>` marker.

### Batch-read safety query

`IdmModbusClient.get_batch_unsafe_registers()` returns a sorted tuple of
register names whose grouped response violated declared enum or numeric-range
metadata. Those registers remain readable, but the client fetches them
individually for the rest of its lifetime. `IdmClientDiagnostics` exposes the
same names as `batch_unsafe_registers`.

`IdmModbusClient.mark_batch_unsafe(*registers)` provides the corresponding
consumer-driven quarantine path. It accepts `RegisterDef` objects or canonical
register names. This is intended for device-specific validation where a
grouped value is syntactically valid but differs from a verified individual
read; it does not persist across client instances.

Grouped reads only combine register definitions whose address ranges touch;
they never span unrequested address gaps. A suspect grouped value is recovered
with an individual read, and that recovery value is validated again before it
is returned to the consumer. Documented `sentinel_values` remain valid during
both checks.

### Explicit custom-register writes

`simulate_write()` and `write_register()` reject ad-hoc `RegisterDef` objects
that are absent from the detected model map by default. Advanced consumers may
pass `allow_custom_register=True` only after an explicit user risk
acknowledgement. This bypasses model-map membership alone; writable state,
datatype, finite/integer rules, ranges, enums and excluded values remain
validated. Normal entity writes must never enable this flag.

### Declared sentinel writes (2.24.0)

A register's `sentinel_values` are the values the device answers for "unused /
not configured". On a writable input that state lies outside the range of
valid values: the Navigator 10 external room temperature at 1650 answers
`-1.0` when nothing is supplied, while valid values are 15-30 °C. The default
range check refuses the sentinel as it refuses any other out-of-range value.

A consumer that deliberately returns such an input to "no value" — for
example when every source of a forwarded room temperature is unavailable —
passes `allow_sentinel=True` to `simulate_write()` or `write_register()`. The
flag relaxes exactly two checks for exactly one value: the register's own
declared sentinel passes the min/max range and the enum membership. The
datatype default behind `effective_sentinel_values` is not a declared
sentinel and never becomes writable this way. Writable state, datatype,
finite/integer rules, `exclude_from_write` and the EEPROM write pacing all
still apply, so the flag never turns an EEPROM-sensitive register into a
freely writable one. A refused declared sentinel names the flag in its error
message.

Normal value writes must never enable this flag; use it only for a documented
"back to no value" action on a writable input.

Imports from implementation modules such as `idm_heatpump.client` and
`idm_heatpump.registers` are tolerated for internal tests and local debugging,
but they are not the preferred consumer contract.

Both local web clients support clock setting through `set_datetime()`. Navigator 10 also supports selected system, heating circuit, hot water and notification commands. Check the controller state after an uncertain write outcome before sending another command. For Modbus applications, treat web readings as optional enrichment. If no
local network PIN is configured, consumers should not create a web client and
must continue Modbus-only operation without surfacing a web error.

## Versioning Rules

### Patch Releases

Patch releases may include:

- bug fixes that preserve public imports and call signatures;
- register corrections that make metadata match documented or verified device
  behavior;
- model gates that remove unsupported registers from affected models;
- stricter validation when it prevents unsafe writes or protocol misuse;
- documentation and test updates.

Patch releases must not silently rename public symbols or change the meaning of
existing public option values.

### Minor Releases

Minor releases may include:

- new public symbols;
- additive registers, metadata fields, model capabilities, or helper APIs;
- new optional validation helpers;
- deprecation warnings for APIs planned for removal or behavioral change.

Minor releases must remain compatible for existing correct consumer code.

### Major Releases

Major releases are required for:

- removing public symbols from package root `__all__`;
- changing public function signatures in incompatible ways;
- renaming register keys without a compatibility alias;
- changing encode/decode behavior in a way that alters existing valid values;
- changing write-safety behavior that requires consumer migration.

Major releases must include migration notes in the changelog.

## Deprecation Policy

When a public symbol, register key, or behavior needs to be replaced:

1. Add the replacement first.
2. Keep the old path working for at least one minor release.
3. Emit a `DeprecationWarning` when practical and safe for consumers.
4. Document the old path, replacement path, and earliest removal version in the
   changelog.
5. Remove only in a major release unless the old behavior is unsafe.

Unsafe write behavior can be blocked sooner, but the changelog must explain the
reason and the safe replacement.

## Register Compatibility Rules

The protocol rules, reviewed source documents, documented logical overlaps,
and model-family boundaries in
[`Register-Map-Invariants.md`](Register-Map-Invariants.md) are mandatory for all
register-map changes.

Register changes must include:

- source or verification note;
- model availability gate when the register is not universal;
- datatype, size, unit, min/max, writable, write-only, and sentinel behavior;
- test coverage for address, datatype, and model inclusion/exclusion.

Every `RegisterDef` exposes machine-readable quality metadata:

- `source`: source family for the register definition;
- `source_version`: document or verification version;
- `supported_models`: controller models where the register is expected;
- `sentinel_values`: values that need context-specific unavailable handling;
- `last_verified`: optional date or verification label for hardware checks.

The versioned schema snapshot in `tests/fixtures/register_schema_v1.json`
serializes these fields for every generated register map.

Registers observed in a device UI but not confirmed over Modbus must not be
added as supported Modbus registers.

## Runtime Dependency Compatibility

The package supports `pymodbus>=3.12.1,<4.0`. CI tests the version pinned by
the Home Assistant integration and the latest installable 3.x release. A future
`pymodbus` major version must be validated before the upper bound is raised.

## Home Assistant Compatibility

Each API release consumed by the Home Assistant custom integration should have
an explicit integration compatibility entry in
`docs/compatibility-matrix.json`.

| API version | HASS integration version | Compatibility |
|-------------|--------------------------|---------------|
| 0.5.1 | 0.8.0-beta.11 | Fixes Navigator 2.0 misdetection caused by address 1072; first-setup stable on Terra SWM / Navigator 2.0 |
| 0.5.0 | pending | Adds stable web supplement metadata/helpers, optional firmware probing and Navigator 10 WebSocket reconnect hardening |
| 0.4.0 | pending | API prepared with optional local web supplement and default-safe Navigator 10 firmware register polling |
| 0.4.1 | 0.8.0-beta.7 | Beta integration line consumes optional web supplement and faster model detection |
| 0.3.7 | 0.7.3 | Tested baseline for Navigator 2.0 filtering and Navigator 10 register map |
| 0.7.0 | pending | Adds the stable unsupported-register query for consumers that maintain their own polling skip-list. |
| 0.7.2 | 0.8.1-beta.23 | Hardens batch reads and validates suspect register values. |
| 0.7.3 | 0.8.1-beta.23 | Ignores unavailable heating-circuit slot sentinels during model detection. |
| 0.7.4 | 0.8.1-beta.26 | Restores documented Navigator register addresses and reconnects after pymodbus no-response errors. |
| 0.7.5 | 0.8.1-beta.27 | Adds hardware-verified unavailable sentinels for optional Navigator 10 values. |
| 0.8.1 | 0.8.4 | Marks zone-module room relays as binary so the integration exposes them as `binary_sensor` (on/off) instead of numeric sensors. Closes Xerolux/idm-heatpump-hass#128. |

## Optional numeric step (2.2.0)

`RegisterDef.step` and registry schema `step` expose an optional physical-unit
increment for consumer controls. Existing constructors remain compatible.
Unknown steps and ranges stay `None`; the API does not infer bounds, quantize
writes, or alter Modbus requests. See [Register Metadata](Register-Metadata.md)
for the source and scope of the heating-curve and zone-setpoint hints.
