# Changelog

> **This project makes your life with an IDM heat pump easier — completely free of charge.**
> If you like it and want to support the development, a small token of
> appreciation is hugely motivating. No obligation — every coffee counts! ☕

[![GitHub Sponsors](https://img.shields.io/github/sponsors/xerolux?logo=github&style=for-the-badge&color=blue)](https://github.com/sponsors/xerolux)
[![Ko-Fi](https://img.shields.io/badge/Ko--fi-xerolux-blue?logo=ko-fi&style=for-the-badge)](https://ko-fi.com/xerolux)
[![Buy Me A Coffee](https://img.shields.io/badge/Buy%20Me%20A%20Coffee-xerolux-yellow?logo=buy-me-a-coffee&style=for-the-badge)](https://www.buymeacoffee.com/xerolux)
[![PayPal](https://img.shields.io/badge/PayPal-xerolux-blue?logo=paypal&style=for-the-badge)](https://paypal.me/xerolux)
[Tesla Referral](https://ts.la/sebastian564489)

---

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).
Versions are written in [PEP 440](https://peps.python.org/pep-0440/) form, so a
prerelease is `2.0.0b1`, not `2.0.0-beta.1` — see `docs/RELEASE_PROCESS.md`.

Sections up to `1.0.3` are German; they stay as published, because a released
changelog is history. Everything from `2.0.0b1` on is English.

## [2.29.1] - 2026-12-30

### Fixed

- Separate heating counter offsets from interval gains in the new optional heat_comparison.compare_heat diagnostic helper. Skip reset counters and undefined percentages. Keep all original readings unchanged.
- Cover Navigator 2.0 with eleven Pro room records and mixed numeric and text limits.

## [2.29.0] - 2026-12-30

### Added

- Navigator 10 read_observed_settings() returns FW027/FW028, HKC01/04/05 and four equipment codes when the connected session advertises verified matching parameters. No service login or write is performed.
- Extend the inspection inventory for circuits B, C, E, F and G only where observed. Cooling additions apply to E.
- Cover the Navigator 1.7 cascade-mode raw word 256 (#139) without silently changing the decoded byte order.

## [2.28.2] - 2026-12-28

### Fixed

- Register 90 `smart_grid_status` declares `255` as its no-value sentinel. A Navigator 10 with the utility lock program EVU002 enabled answers 255 on every poll; the validated poll rejected it as not_in_enum and dropped the register from each update (idm-heatpump-hass#894). The sentinel now passes like `variable_input`'s, consumers classify it as unused through `effective_sentinel_values`, and every other undocumented value stays rejected. Navigator 1.7's register 1523 is unchanged.

## [2.28.1] - 2026-12-27

### Fixed

- Move the coil connection check (`_require_coil_transport()`) inside `_retry_command()` under `self._lock` for both `_read_registers()` and `_write_coil()`, keeping only the capability check outside the retry loop so transient disconnects retry and reconnect cleanly.
- Guard `self._transport` and catch all `_TRANSPORT_ERRORS` in `_try_reconnect()` so transport errors during reconnect do not abort retries prematurely.
- Handle `struct.error` as a decode error in `_read_group()` and `_read_individual_fallback()` so an out-of-range 16-bit word does not abort a batch poll.
- Validate `timeout` in `IdmModbusClient.__init__()` (reject non-positive or non-finite values), allow fractional values on scaled integer registers (`multiplier != 1.0`) in `_validate_write_allowed()`, and raise `ValueError` instead of `OverflowError` for non-finite values in integer encoders.
- Close the Navigator 10 WebSocket when `asyncio.CancelledError` interrupts a receive in `_send_json_and_receive_text_once()`, and capture a local `ws` reference in `_receive_text()` to avoid an `AttributeError` when racing with `close()`.
- Reject `NaN`/`Inf` in `_optional_float()`, reject `bool` for `def` in `parse_navigator_setting_parameter()`, and remove a duplicate CSRF check outside the retry block in `IdmNavigator20WebClient.read_data()`.
- Guard `json.loads()` in `technician._inventory()` against non-object JSON payloads and validate `YYMMDD` filenames in `sdlog._day_from_name()`.

### Changed

- Pre-compile `struct.Struct` formats in `ModbusCodec`, cache `_slave_kwargs` and centralize pymodbus error translation in `_PymodbusTransport`, and reuse slot 0 gate probes in `detect_model()` fallbacks.
- Optimize `sdlog` dump backtracking (`append`/`pop` and `struct.unpack_from`), hoist `block_time` per block in `_parse_day()`, format only changed cells in `day_to_csv()`, and cache `tree.items()` in `inspect_session`.

### Tests

- Added regression tests in `tests/test_audit_regressions.py` covering client, web, and sdlog fixes.

## [2.28.0] - 2026-12-25

### Added

- Navigator 10 operators can use `python -m idm_heatpump.inspect_session` with the web extra. The default checks ordinary access. The optional `--technician` mode and `read_technician_snapshot` sign in once and read selected settings without changing plant parameters. A supervised test returned 233 readings in 27 groups on one AERO ALM 6–15.
- **Manual sign-out required.** Technician access can extend to other clients and outlive the socket. Use a trusted local network. In the Navigator Info system acknowledge only 20005, then verify the original level and menu count. See the [operator guide](https://github.com/Xerolux/idm-heatpump-api/wiki/API-Contract#one-shot-local-inspection).

### Tests

- Added coverage for rejected or interrupted sign-in, session changes, redaction, field selection and schedule decoding.

## [2.27.0] - 2026-12-24

### Added

- Navigator 1.0/1.7: the read-only power measurement at 4122 (`power_consumption_hp`) is detected independently of the PV block at 74, as an input (FC04) or holding register (FC03). A unit with firmware N1.7Z72 serves it only through FC03 and without the PV block, so the register was missing there. The detected form is available as `IdmModelInfo.power_meter_register_type` (Xerolux/idm-heatpump-hass#838).
- `probe_register` takes an optional `register_type`, so a holding register (FC03) can be probed as well. The 1.x power-meter probe reads both function codes through it: a rejected address still means "not available", while an answer for the whole endpoint (busy, a gateway code, a transport failure) fails the detection as it does for every other probe, instead of returning a confident result without the measurement.

### Tests

- Tests cover how a Navigator 1.7 may serve 4122: only FC03 answering (the form seen on an N1.7Z72 unit), a zero on one function code beside a measurement on the other, idle on both, neither answering; the read with the detected function code; the register-map cache keeping the two forms apart; and a busy or gateway answer (codes 5, 6, 10 and 11) on the FC03 probe failing the detection.

## [2.26.0] - 2026-12-23

### Changed

- A group read that the device answers with Acknowledge, Server Device Busy or a gateway exception (Modbus codes 5, 6, 10 and 11) no longer falls back to individual reads. These answers concern the whole endpoint, not one register; the fallback asked every register of the group separately, counted each failure against it and marked the registers as permanently failed after three polls, so behind a proxy with an open circuit breaker the entities of the first poll group went unavailable for the rest of the session (Xerolux/modbridge#278). The error is now raised once the retries are exhausted, as a transport failure is. The same answer during an individual fallback read aborts that read instead of counting against the register, and a model-detection probe answered this way fails detection instead of reporting a register as not implemented. Server Device Failure and other register-specific answers are isolated and tracked as before.

### Tests

- Synthetic regressions cover each transient code on a group read, a transient answer during an individual fallback read, an unchanged register-specific failure and a busy answer during model detection.

## [2.25.0] - 2026-12-21

### Added

- Read Navigator 2.0 DHW charge thresholds FW027/FW028 separately from the tapping setpoint. Read solar settings SC002/006/007/020/133/134 by parameter and ID.
- Read source inlet B43 and outlet B36, solar temperatures B73/B75/B74 intern/B127/B128 and digital pump outputs M15/M16 from scoped settings tables. Ignore ambiguous source aliases and fault inputs. No register or write changes.

## [2.24.0] - 2026-12-20

### Added

- `simulate_write()` and `write_register()` accept `allow_sentinel=True`, which lets a register's own declared `sentinel_values` pass the min/max range and enum checks. The sentinel of a writable input is the device's documented "unused / not configured" answer and lies outside the valid range (the Navigator 10 external room temperature at 1650 answers -1.0, valid values are 15-30 °C), so the range check refused it. idm-heatpump-hass writes that sentinel when every source of a forwarded room temperature is unavailable, and the write was blocked on every forwarding interval since that feature existed (idm-heatpump-hass issue #819). The flag relaxes nothing else: the datatype default behind `effective_sentinel_values` is not a declared sentinel, and writable state, datatype, finite and integer rules, `exclude_from_write` and the EEPROM write pacing still apply. A refused declared sentinel now names the flag in its error message. No register map or wire-format change.

## [2.23.0] - 2026-12-19

### Added

- Navigator 2.0 HTTP snapshots now report the flow target per circuit letter, the domestic hot water target (FW030) and the normal and eco heating targets for circuit A (HKA04 and HKA05). Duplicate circuit entries are ignored. These readings were cross-checked against Modbus.
- `IdmWebData.navigator_pro_zones_observed` records structured Pro room entries without retaining room names. A missing observation cannot establish that zoning is absent. Branding alone does not identify a firmware family.

### Tests

- Synthetic regressions cover three donated response shapes, including Navigator 10 installations with and without a visible hot water station setting. The same pump code on three output pages retains three separate meanings. No register map or write behavior changed.

## [2.22.0] - 2026-12-19

The settings-tree walk is now a public read that returns every page at once, and the tree tells a hot water station apart from a storage-tank plant: the answer a consumer needs to stop exposing station values on plants that have no station (idm-heatpump-hass issue #809).

### Added

- `IdmNavigator10WebClient.read_settings_tree()` walks the end-user settings tree once, breadth first from the root, and returns an `IdmWebSettingsTree`: every listed page with its items, the page IDs the controller refused in `unreachable`, and `truncated` when the page budget ended the walk early. `complete`, `items()`, `find_item(name)` and `has_item_named(prefix)` read it. A complete walk is cached for the lifetime of the client, so every later lookup costs no frame; a truncated, failed or malformed walk caches nothing.
- `NAVIGATOR10_HOT_WATER_STATION_NAME_PREFIX` (`N2_HWS_`). The controller's own interface dictionary, read from a live Navigator 10 in December 2026, names the page `N2_HWS_3` "Warmwasserstation 3.0", defines `NAVIGATOR10_DHW_SETPOINT_SETTING_NAME` as the tapping setpoint "in systems with an iDM hot water station", and describes the installer-level parameter `N2_HOT_WATER_STATION` as remaining on "No" for applications without a station. That parameter is not readable with the web PIN alone. The station's flow, flow switch and pump rows (B108, B1, M22) are listed whether or not a station is installed, and an idle station reads like a missing one (0.0 l/min, switch off, output off).

### Changed

- `find_setting_item()` takes the item from `read_settings_tree()`. The lookup lists the whole tree instead of stopping at the found item (21 pages instead of 18 on the confirmed controller) and, like every other lookup, costs frames only once per client.

No register, frame or write change. The previous stable package is 2.21.0 for consumers that need to roll back.

## [2.21.0] - 2026-12-18

The Navigator 10 web client now tells the controller's own "not found", "not a parameter" and "not accessible" answers apart from malformed responses, lists the end-user settings tree, and finds the hot-water setpoint by name when a plant does not serve it under the confirmed numeric ID.

### Added

- `IdmWebSettingUnavailableError` — an `IdmWebResponseError`, so existing handlers keep catching it — with `setting_id`, `reason` (`not_found`, `not_a_detail_item`, `not_accessible`, `no_children`) and the controller's `note`. `parse_navigator_setting_parameter()` raises it for the three notes a controller answers a `setting/detail` request with, each naming the requested ID. Reported through idm-heatpump-hass issue #804, where one installation answered every poll with the generic "does not contain settingDetail".
- `IdmNavigator10WebClient.read_setting_overview()` lists one page of the end-user settings tree with `setting/overview` and returns an `IdmWebSettingPage` of `IdmWebSettingItem`s (`setting_id`, `name`, `type`, `index`); the shipped frontend starts at `NAVIGATOR10_SETTINGS_ROOT_ID` (`-1`). `parse_navigator_setting_overview_response()` parses a raw frame. A parsed listing carries no values: the controller shows the local network code — the web PIN — as a display value on its network settings page, so that stays in the raw frame (`include_raw=True`) only. Read-only, verified live on one Navigator 10 (jsonVersion 11, userlevel 0, 2026-12-18): 21 pages, none level-gated.
- `IdmNavigator10WebClient.find_setting_item(name)` walks that tree breadth first and returns the item with that parameter name, or `None`; the result is cached for the lifetime of the client. `NAVIGATOR10_SETTING_PAGE_TYPES` names the item types that are pages.
- `IdmNavigator10WebClient.read_dhw_setpoint_setting()` reads the hot-water setpoint definition (parameter `FW030`) from wherever the controller keeps it: under `NAVIGATOR10_DHW_SETPOINT_SETTING_ID` first, otherwise under the ID the tree lists for `NAVIGATOR10_DHW_SETPOINT_SETTING_NAME`. A plant that lists neither raises `IdmWebSettingUnavailableError` with the reason `not_found`. Numeric settings-tree IDs are specific to one firmware and plant.

### Fixed

- `read_data()` skips a setting section for each of the three error notes when the note names the requested ID, not only for "not accessible". A note naming another ID and every unknown shape still raise `IdmWebResponseError`, and `read_setting_parameter()` rejects a note that names another setting.
- `save_dhw_setpoint()` validates against the definition `read_dhw_setpoint_setting()` found and sends nothing when the controller has none. The frame sequence on the confirmed firmware is unchanged.

No Modbus map, register or write-frame change. The previous stable package is 2.20.0 for consumers that need to roll back.

## [2.20.0] - 2026-12-15

Navigator 2.0 local HTTP reads now expose additional read-only temperature setpoints, and transport cleanup and SD-card log decoding are hardened against edge-case failures.

### Added

- Read the Navigator 2.0 domestic hot water boost target and heating circuit A normal/eco cooling setpoints from the local HTTP response. The parser checks the confirmed parameter IDs and rejects unavailable or out-of-range values. These are read-only observations.

### Fixed

- `_PymodbusTransport.connect()` now closes and releases the underlying pymodbus client on any failed connection attempt (including `OSError`, `TimeoutError`, and cancellation), preventing leaked client instances and background reconnect tasks.
- `IdmModbusClient.disconnect()` and `force_reconnect()` guard against a `None` transport instead of raising `AttributeError`.
- `idm_heatpump.sdlog`: guard 16-bit header reads against a single trailing byte before EOF to avoid `struct.error`, and render `day_to_csv()` with `csv.writer` and linear-time channel-format counting so aliases containing commas or quotes produce valid CSV.

The previous stable package is 2.19.1 for consumers that need to roll back.

## [2.19.1] - 2026-12-05

The history reads no longer pass on the binary remainder of the controller's 32-bit floats.

### Fixed

- `read_graph()` and `read_statistic_series()` return each value as the shortest decimal that is the same 32-bit float the controller sent: `95.96000000000001` kWh becomes `95.96`, `0.35000000000000003` h becomes `0.35`. Only that remainder goes — a value such as `0.027489008` keeps its digits, because rounding to a fixed number of places would cut real information. Seen on the owner's controller through the first live call of integration 0.31.0-b1.

The previous stable package is 2.19.0 for consumers that need to roll back.

## [2.19.0] - 2026-12-04

The controller's own 16-second history from the Navigator 10 SD card is now readable offline, and the Navigator 10 web client can read the logged history and the statistic history series without the card.

### Added

- `idm_heatpump.sdlog`: a read-only decoder for the raw daily logs under `log/raw/<controller>/<YYMMDD>.mal`. `parse_raw_logs()` decodes day files in order, `learn_channel_widths()` bootstraps the per-id value widths from the full dumps of a card, `decode_value()` turns one record into a number, `day_to_csv()` renders a forward-filled table and `load_channel_names()` reads the controller's `channels.json` for column names. `python -m idm_heatpump.sdlog <path> [--csv DIR]` does the same from the command line and never writes to the card's content beyond the chosen CSV directory. The format was reverse-engineered from one card (firmware `NAV10_20.24-880`, 327 day files, 67.2 million records, every file decoded end to end) and is not documented by IDM; other firmware may log other channels or codes. `RawLogDay.issues` reports a file the decoder could not finish, a controller clock that runs backwards and widths it had to learn mid-file.
- `IdmNavigator10WebClient.read_graph()` reads the graph page's history (`graph/detail`) as an `IdmWebGraph`: one `IdmWebGraphChannel` per channel with `IdmWebGraphPoint` rows keyed by controller-clock seconds. The window ends at the controller's now and is `from_secs` long, at most `NAVIGATOR10_GRAPH_MAX_FROM_SECONDS` (1,000,000, about 11.6 days — a longer request raises `ValueError`); the controller decimates it to roughly 100-120 points per channel, so it is an excerpt of the 16-second log, not the log itself. `read_graph_catalog()` returns the `graph/traverse` channel catalog (39 channels on the reference plant) with name, chart type, unit and the `B…`/`M…` web sensor code where one exists — the link between raw-log channel numbers and web sensor codes. Both answer at userlevel 0 with only the web PIN. Verified live on one controller (firmware `T_NAV10_20.24-1580`, 2026-12-04).
- `read_statistic_series()` returns an `IdmWebStatisticSeries` of dated `IdmWebStatisticRow`s from `statistic/detail` (31 daily rows, weekly rows back to the first recorded week) with the controller's key dictionary; `NAVIGATOR10_STATISTIC_PERIOD_WEEKLY` names the weekly period. Only flat numeric keys become values; the nested energy-flow block yields rows without values. A statistic type the firmware does not serve raises `IdmWebResponseError` with the controller's note.

## [2.18.0] - 2026-11-27

The Navigator 10 web supplement now carries the differential-temperature control block and three previously unmapped hydraulic outputs, so consumers can visualize the plant's hydraulics without new requests.

### Added

- `IdmWebSystemOverview` exposes the `system.diffTempControl` block as `diff_temp_buffer_temperature` (the B84 sensor), `diff_temp_reference_temperature` and `diff_temp_pump_active`. Every field stays `None` on firmwares that do not deliver the block (issue #750 capture: SLM 6-17, NAV10_20.24-1124).
- The Navigator 10 setting-section map gains three read-only rows from the analogue and digital output tables: `hgl_mixer_signal` (M71, V), `diff_temp_pump_signal` (M88, %, `-1` off sentinel) and `valve_heating_cooling` (M61, display text like the existing M63 value). All three ride the `setting/detail` requests `read_data()` already issues.
- `WEB_VALUE_DESCRIPTIONS` catalogs the new value names with their preferred units, including the two diff-temp temperatures consumers inject from the overview object.

The previous stable package is 2.17.0 for consumers that need to roll back.

## [2.17.0] - 2026-11-23

Model detection now preserves the last known model when the controller misses a probe. Concurrent requests share the EEPROM write throttle, and Navigator statistics validate the units of runtime and energy totals.

### Fixed

- Model detection raises `IdmConnectionError` after a transport failure anywhere in the probe sequence, including when later reads succeed. Consumers can retry without losing the previous model and its capabilities. An Illegal Data Address reply still identifies an unsupported register.
- A heating circuit with NaN or infinity for flow temperature and an unconfigured active mode is now classified as absent. A configured active mode or a finite, non-sentinel reading still counts as evidence of an installed circuit.
- A pending EEPROM write reserves its register across both `set_value()` and `write_register()`. A concurrent request for that register raises `ValueError`. Failure or cancellation releases the reservation. A successful write starts the cooldown.
- Writes through a detected model check the register name, address, register type and datatype. Callers can opt into a custom definition with `allow_custom_register=True`.
- Closing a Navigator 10 client during its WebSocket handshake releases the connection and reports `IdmWebConnectionError`.
- Navigator 2.0 statistics accept hours or minutes for runtime and Wh through GWh for energy, case-insensitively. An absent unit defaults to hours or kWh. An explicit malformed, unknown or incompatible unit skips that page. A category whose total overflows during conversion or scaling is skipped individually so other readings remain available.

### Tooling and documentation

- Dependabot auto-merge excludes its own workflow run when waiting for checks. Repository settings now delete merged branches and supply the dependency, CI and Python labels.
- Changelog consolidation preserves unrelated releases published between two prereleases. Release and publish workflows pass dispatch inputs through the environment.
- CI and release validation include maintainer scripts in Ruff and strict mypy checks. The WebSocket probe and capture scripts pass these checks. Updated development and test tooling includes packaging, pytest, pytest-asyncio, build, Twine, Ruff and mypy. Async tests explicitly use a function-scoped event loop. CodeQL moved to 4.39.4. The supported runtime dependency ranges are unchanged.
- The contributing guide, setup guide and release instructions document the quality checks and single-dispatch release process. The wiki links the new CI and Automation guide covering branch protection, Dependabot, Pages and wiki publishing. Pages and wiki publication exclude the register audit source directory. Removed two stray documentation files and corrected the README contributing link.
- The README documents the public uninitialized-temperature helpers. The protocol and service guides describe the separate Navigator 1.x map and its two write-only coils, the 88 EEPROM-sensitive addresses, concurrent write protection, model detection failures and write validation. The Navigator 10 clock-setting documentation now describes the actual ISO timestamp sent, including timezone handling.

The previous stable package is 2.16.2 for consumers that need to roll back.

## [2.16.2] - 2026-11-09

<!-- consolidation draft: fold complete. Rework the prose, remove the
     per-beta markers, add the lead paragraph and the rollback note, then
     replace UNRELEASED DRAFT with the release date. -->

### Fixed

- Distinguish capture-confirmed Navigator 10 unavailable-circuit notes from malformed responses. Existing response-error handlers remain compatible; a note for a different requested circuit remains an error. This allows consumers to retain successful circuit reads without treating missing circuits as valid zero states. No Modbus map or write behavior changes.

### Documentation

- Record the reviewed donation evidence and unresolved Pro authentication, register attribution and #577 questions in Known Limitations. Retain numeric-parameter versus HTML-section parser separation and firmware-channel boundaries.

## [2.16.1] - 2026-11-08

### Added

- Publish the uninitialized-temperature band as library knowledge: a temperature input whose sensor is not wired answers with uninitialized controller memory instead of a declared sentinel — observed as about -327 °C on Navigator 2.0 register 1364 (idm-heatpump-hass issues #504 and #668). `is_uninitialized_temperature()` and `UNINITIALIZED_TEMPERATURE_C` (-300 °C) classify that band. Decoding is unchanged: values still flow through faithfully and consumers decide what to publish, the same contract as the declared sentinel sets.

## [2.16.0] - 2026-11-05

### Added

- Surface documented value semantics for two Navigator 10/2.0 status words: the heating-circuit changeover valve (1110) now reports the official Heating/Cooling positions as an enum, and the heat-source circuit fault (1680) becomes a binary status with its documented inverted polarity (0 = fault). Both survive validated polls; the fix keeps Navigator 1.7's separate map untouched.

### Changed

- Reuse the authenticated Navigator 2.0 session for statistics polls instead of repeating login and endpoint discovery on every call. Renew expired authentication once and surface repeated authentication failures.

### Fixed

- The Navigator 10/2.0 changeover valve (1110) accepts its "not configured" answer: plants without the heating/cooling function return the UINT16 sentinel 65535 although the official table documents only 0 and 1, and the new enum rejected it as not_in_enum, dropping the entity from every update. The register now declares the sentinel (same shape as `variable_input`'s 255), so the value passes validated polls and consumers keep treating it as unused; genuine out-of-table states stay rejected.
- Do not replay Navigator 10 web saves after a transport failure: the controller may already have executed the write. Close the uncertain connection and report the unknown outcome instead; read requests retain reconnect retries.
- Reject NaN and infinite freshwater and heating-circuit parameter values before any network request, including device-range lookups.
- Release owned HTTP sessions and WebSockets when Navigator 10 or Navigator 2.0 connection setup is cancelled.
- Honor `include_raw=True` for Navigator 2.0 statistics responses.

## [2.15.1] - 2026-10-28

### Fixed

- Read the Navigator 2.0 structured JSON temperature schema alongside legacy HTML tables; preserve existing sensor names and ignore ambiguous circuit IDs or missing readings. Accept version-2 statistics totals nested in `data` with the existing hours/kWh scaling. Evidence: [synthetic schema regressions](docs/Nav20-JSON-Evidence.md).

## [2.15.0] - Unreleased

### Added

- Optional ``connects_lazily`` attribute on injected transports: a transport
  that holds a claim on a shared connection (Home Assistant 2026.10+
  ``modbus.async_get_unit``) establishes the wire on the first request, so it
  may report ``connected == False`` right after ``connect()``. The client's
  connected-gate honours the attribute and lets the request open the link;
  transports without it keep the pre-2.15 behaviour (a request on a closed
  socket still raises ``IdmConnectionError``). The transport protocol
  documentation now spells out the shared-hold contract: ``close()`` releases
  the transport's claim without tearing down a link other consumers use.

## [2.14.5] - 2026-10-27

### Added

- Test coverage for the key-based public API (`set_value()`,
  `read_value()`): dry run, holding and coil writes, EEPROM throttle
  enforcement, cyclic write deadline recording, and the read-only and
  unknown-key error paths.
- Test coverage for the built-in Pymodbus adapter's coil extension
  (FC01/FC05): byte-padding truncation, short-answer classification,
  exception-code mapping (code 2 to `IllegalAddressError`, others to
  `IdmDeviceError`), raised backend error translation, connection guards,
  and the client-side 0/1 word normalisation.

### Changed

- `write_register()` now labels its internal write-safety plan as a real
  write (`dry_run=False`) instead of inheriting the `simulate_write()`
  dry-run default. The plan never leaves the method, so observable behaviour
  is unchanged; the mislabel only affected future debugging.

### Fixed

- Accept **Holiday (3)** in the shared Navigator 2.0/10/Pro system-mode enum
  and public `SystemMode`. The missing option caused validated Modbus polls
  to discard register 1005 while the controller was on holiday, even though
  the web protocol and Home Assistant selector already supported that mode
  (idm-heatpump-hass#596). Unknown modes remain rejected and EEPROM write
  protection is unchanged. Navigator 1.7 keeps its separate mode meanings.
- Map the Navigator 10 intermediate-circuit pump control signal from
  **M125**: `settingId 4782` carries it as *Ladepumpe 1 Zwischenkreis
  Steuersignal* (verified live on an AERO ALM 6-15, `T_NAV10_20.24`), but
  the setting-name map only knew M124, so the web value stayed unavailable
  although the WebSocket delivered it (#151). M124 is kept as an alias for
  plants whose firmware still labels the output that way.
- `_validate_write_allowed()` no longer truncates FLOAT values to integers
  before checking `exclude_from_write`. No register currently uses that
  metadata, so this is a latent correctness fix only.

### Optimized

- `detect_model()` fetches the seven heating-circuit flow-temperature and
  active-mode slots with one adjacent batch per signal (1350-1363 and
  1498-1504) once the first slot of each signal answered individually,
  cutting the heating-circuit probe round trips from 14 to 4. The gate
  slots keep their individual request shape because their
  Illegal-Data-Address rejection feeds the Navigator 1.7 family signature;
  any batch failure or wrong-length answer falls back to the previous
  per-slot probing. Adjacent batching follows the register-map invariant
  (`docs/Register-Map-Invariants.md`), whose 2026-07-10 capture verified
  identical batch/individual words for these addresses.
- `check_transport_response()` and `check_coil_response()` now share one
  `_raise_device_error_from_response()` mapper instead of duplicating the
  exception-code classification.
- Collapsed the three nearly identical read paths in `_read_registers()`
  (COIL/HOLDING/INPUT) around a shared `_await_with_optional_timeout()`
  helper using `asyncio.timeout`, removing duplicated `wait_for` ternaries.
- Tightened `PollRateLimiter._clock` from `Any` to `Callable[[], float]`,
  removing the redundant runtime `float()` cast and improving static type
  safety.

## [2.14.4] - 2026-10-18

### Fixed

- **`heat_sink_flow_rate` (address 1072) re-typed from UCHAR to word-swapped
  FLOAT32** (idm-heatpump-hass discussion #516): the official IDM register
  doc lists UCHAR, but two independent field reads prove the controller
  serves a 32-bit word-swapped float here like its siblings 1068/1070 — a
  direct Home Assistant modbus `float32` read with word swap returns
  plausible L/min values on a plant with a live flow signal, and plants
  without a plate heat exchanger answer the −1.0 float pattern (raw
  `[0, 49024]`). The UCHAR decode read one byte of the float's low word,
  which produced jumping, far-too-high flow readings whenever the charging
  pump ran. The FLOAT datatype default sentinel (−1.0) covers not-present
  plants, so consumers keep classifying them as *not present*. The versioned
  register-schema fixture and the register reference are updated accordingly.

## [2.14.3] - 2026-10-17

### Fixed

- **"Not present" fills no longer warn as invalid values on unconfigured
  features** (idm-heatpump-hass issue #532, Navigator 2.0 diagnostics):
  `bivalence_state` (1124) and `solar_mode` (1856) read the one-byte fill
  255 on plants without bivalence or solar — `compressor_status_*` already
  stayed silent on the identical raw `0xFFFF`, but the enum registers
  warned on every Home Assistant restart. Both registers now declare
  `sentinel_values=(255,)`, so the values publish as *not present* (the
  integration's unused classification makes the entities unavailable)
  instead of tripping the per-register validation. The sentinels are
  declared per register, deliberately not validator-wide: the corrupt-batch
  re-read recovery of issue #69 must keep flagging unexpected 255s on every
  other enum register.
- **Cooling setpoints and external demand temperatures read 0 when the
  feature is unconfigured**: `hc_*_room_setpoint_cool_normal` (1457+),
  `hc_*_room_setpoint_cool_eco` (1471+), `ext_demand_temp_heating` (1694)
  and `ext_demand_temp_cooling` (1695) now declare their zero fill as a
  sentinel (0 is never inside the documented ranges 15..30, 20..65 and
  10..25), from the same issue #532 diagnostics. The Navigator 1.7 map is
  untouched — separate protocol family, no capture.
- The versioned register-schema fixture is regenerated accordingly.

## [2.14.2] - 2026-10-09

### Fixed

- **`dhw_charge_off_temp` (address 1034): validation range widened to
  46..67 °C** (was 46..53 from the official map). The controller's own web
  interface (`system/detail/freshwater`) accepts 50..67 on current firmware
  and stores real values there — idm-heatpump-hass issue #460 measured 63 °C
  on an AEOR ALM 4-12 (Navigator 10, firmware NAV10_20.23-903), a value the
  documented maximum rejected on every poll. The lower bound keeps the
  documented 46 so devices that follow the official map validate unchanged;
  reads of previously rejected values now pass, and writes can use the full
  window the controller itself offers. Register annotated with
  `last_verified=2026-10-09`; register-reference docs and the versioned
  schema fixture regenerated.

## [2.14.1] - 2026-10-09

### Fixed

- A register that persistently returns an invalid value no longer floods the
  consumer's log with one WARNING per poll (idm-heatpump-hass issue #460:
  `dhw_charge_off_temp`, address 1034, read outside its documented 46..53 °C
  range on an AEOR ALM 4-12 — one warning every 12 s, 6600+ log entries per
  day). The individual-validation WARNING is now logged once per register and
  episode; further occurrences of the same rejection log at DEBUG level, and
  a clean read re-arms the warning. The register keeps being re-read (unlike
  an `Illegal Data Address` rejection the value can come back into range),
  it just stops shouting about it. The same once-per-episode calibration
  applies to the "Decoding failed for register" WARNING from the individual
  fallback. The first-occurrence message now carries the offending value,
  the rejection reason (`below_min`/`above_max`/`not_in_enum`) and the
  documented range, so a log excerpt alone is enough to file a precise
  register report; `reset_failed_registers()` also clears the warn-once
  memory.

## [2.14.0] - 2026-10-01

### Added

- **`IdmNavigator10WebClient.read_system_overview()`**: the complete-plant
  `system/overview` frame the shipped frontend renders its system page from —
  buffer, energy-flow widget, domestic hot water, every configured heating
  circuit and the heat-pump block, parsed defensively into the new exported
  `IdmWebSystemOverview` / `IdmWebSystemCircuit` types and
  `parse_navigator_system_overview_response()`. Each circuit carries its
  regulation `type` (the value the display-level-gated Heizsystem setting page
  exposes as `HS<x>01`); the numbering is firmware-defined and stays raw — a
  normally regulated circuit reports `2`. Live-verified on a Navigator 10
  (jsonVersion 11, firmware T_NAV10_20.24-1580, 2026-10-01) that the frame,
  unlike the setting page, answers on a plain PIN session at userlevel 0 — the
  level-0 source for heating-circuit-type detection
  (idm-heatpump-hass issue #429). Strictly read-only; the controller has no
  `save` command for this frame.

## [2.13.0] - 2026-09-29

### Changed

- **Navigator 1.0/1.7 coil block: the Anforderung coils are momentary command
  bits, not status signals** (idm-heatpump-hass issue #319, verified on real
  1.7 hardware): the controller executes a request the moment the bit is set
  and the bit immediately falls back to 0, so the read-only binary registers
  `demand_heating_17` (c3001) and `demand_cooling_17` (c3002) are removed
  from the 1.x map. Requesting heating or cooling is what the operating-mode
  holding registers are for; the operating state is input register 1501
  (`hp_operating_mode`).

### Added

- **`demand_dhw_17` (c3003, Anforderung Vorrangladung) becomes a write-only
  command register.** The official table (ma_de_812049 Rev.1) documents it
  read/write as the 1.x DHW priority-charge request, and a working FHEM
  configuration writes it daily. It is now writable and write-only like the
  acknowledge coil c3000: boolean values are validated as before and reads
  are rejected like every write-only register. The Home Assistant
  integration exposes it as a button writing ON exactly once.

## [2.12.1] - 2026-09-29

### Fixed

- Test fixtures and tool examples no longer contain real plant values: the
  live host address and web PIN used by the ws-capture tool and its tests,
  the live host in the home-detail fixture and a captured WebSocket session
  id in the system-read fixtures are replaced with documentation addresses
  and placeholder credentials. No functional change.

## [2.12.0] - 2026-09-29

### Added

- **Navigator 10 performance detail**: `read_performance()` /
  `parse_navigator_performance_response()` expose the live power figures of
  `system.heatpump.performance/detail` — electrical consumption power,
  source-side (environment) power and temperatures, the production flow
  temperature, the heating-rod flag and the performance mode.
- **Navigator 10 weather forecast**: `read_weather()` /
  `parse_navigator_weather_response()` expose the controller-side forecast
  (myiDM service) — today plus up to six forecast days with temperature
  min/max/act, cloud cover, rain probability, sunshine seconds, weather
  symbol and wind speed.
- **Navigator 10 iON status**: `read_ion()` /
  `parse_navigator_ion_response()` expose the cloud energy-optimization
  state — active flag, enable setting (`CE001` chooselist) and subscription
  status. Read-only; the `ion/save` write side is deliberately not wrapped.
- **Navigator 10 energy flow**: `read_energyflow()` /
  `parse_navigator_energyflow_response()` expose the energy-flow widget
  state — grid and PV power plus the signal/type codes. Firmware
  `T_NAV10_20.24-1580` removed the `house` channel; the field stays `None`
  there and keeps working on older firmwares.

All controller/command pairs and frame shapes were capture-confirmed on a
live Navigator 10 (jsonVersion 11, firmware `T_NAV10_20.24-1580`,
September 2026); the shipped frontend was the source of the protocol map.

## [2.11.0] - 2026-09-29

### Added

- **Navigator 2.0 statistics pages**: `read_statistics()` /
  `parse_navigator20_statistics_response()` read
  `/data/statistics.php` for the three statistics types (runtime, generated
  heat, electrical energy consumption) and normalize the totals to hours or
  kWh using the page's own `unitTotal` scale. Categories follow the
  localized names (heating, cooling, hot water, defrost).
- **Controller clock setting**: `set_datetime(value)` on both web clients —
  the Navigator 2.0 settings item `SSETDATETIME` via HTTP PUT and the
  Navigator 10 setting item 4537 (capture-confirmed `setting/save` with an
  ISO-8601 value).

## [2.10.1] - 2026-09-29

### Added

- `IdmWebHeatingCircuit.flow_setpoint`: the current flow setpoint of the
  circuit (`temperatures.set` of the detail frame) — the missing input for
  the consumer's flow-deviation calculation in web-only operation.

## [2.10.0] - 2026-09-28

### Added

- **WebSocket writes, slice 3 - heating circuits.**
  - `read_heatingcircuit(hc_id)` / `IdmWebHeatingCircuit` (with
    `IdmWebHeatingCircuitRef`, `IdmWebHeatingCircuitChoice`,
    `IdmWebHeatingCircuitValue`): one `system.heatingcircuit/detail` frame
    with the whole circuit state - the operating mode (chooselist keys with
    the device's own options), the normal and eco room setpoints with their
    device-declared ranges, the room temperature, the pump state and the
    list of every configured circuit.
  - `save_heatingcircuit_parameter(parameter_id, value, min_value=,
    max_value=)`: writes `system.heatingcircuit/save {parameterId, value}`
    validated against the device-declared bounds - the register write
    safety applied to the web interface.

## [2.9.0] - 2026-09-28

### Added

- **WebSocket writes, slice 2 - validated setpoints.**
  - `read_setting_parameter(setting_id)` / `IdmWebSettingParameter` /
    `parse_navigator_setting_parameter()`: one settings-tree parameter with
    the device's own declared min/max/increment, type, unit, current value
    and the `param` alias linking it to the `system.*` controllers.
  - `save_freshwater_parameter(parameter_id, value, setting_id=...)`:
    writes `system.freshwater/save {parameterId, value}` like the official
    UI, validated against the device-declared range when the settings-tree
    item is given - the register write safety applied to the web interface.
  - `save_dhw_setpoint(celsius)`: the domestic-hot-water setpoint (setting
    13256 / parameter FW030 on the confirmed firmware; 30-60 degC in 0.5
    steps as declared by the device). Rejected writes raise.

## [2.8.0] - 2026-09-28

### Added

- **WebSocket writes, slice 1** (Phase 4 of the consumer's WebSocket-first
  roadmap; payloads and response frames capture-confirmed on 2026-09-28).
  The Navigator 10 client gains explicit, validated write methods — it stays
  read-only unless one of them is called:
  - `set_system_mode(mode)`: operating mode through `home/save`, validated
    against the Modbus `system_mode` numbering (0 standby, 1 automatic,
    2 away, 3 holiday, 4 hot-water-only, 5 heating/cooling-only); `-1`
    (unknown) is not writable. Constants exported as
    `NAVIGATOR10_SYSTEM_MODE_*` / `NAVIGATOR10_WRITABLE_SYSTEM_MODES`.
  - `acknowledge_all_notifications()` / `acknowledge_notification(code,
    remind_me_later=False)`: message acknowledgement through
    `notification/save` (`quitAll`, or one code).
  - Every write must be answered by a `<controller>Save` frame with a
    `success` note; a `danger` note raises `IdmWebResponseError`, so a
    rejected write can never be mistaken for a confirmed one
    (`parse_navigator_save_response` is exported for consumers).
- `read_home_overview()` / `IdmWebHomeOverview` / `IdmWebSystemMode`: the
  `home/overview` frame's operating-mode tile — current value plus the
  controller's own selectable values.

## [2.7.0] - Unreleased

### Added (tooling)

- `scripts/ws_capture.py`: a logging WebSocket proxy for maintainer capture
  sessions (WebSocket-first roadmap, Phase 3). Pure standard library, no
  dependencies; relays every frame between the browser and the controller
  into a JSONL file with the PIN redacted (it lives only in the handshake
  URL). Reads HTTP heads byte-wise so the controller's first
  `{"authorized": true}` frame — which arrives in the same TCP segment as
  the 101 response — is never swallowed. Live-verified read-only against a
  Navigator 10 through the API's own web client. Companion wiki section on
  the protocol page (EN + DE) documents the capture procedure and the
  sanitization rules.

### Added

- **Navigator 10 WebSocket read expansion** (live-verified on jsonVersion 11,
  September 2026, strictly read-only):
  - `read_status_overview()` / `parse_navigator_status_response()` /
    `IdmWebStatus`: the `status/overview` frame with `jsonVersion`, active
    `userlevel`, language, notification count, controller clock (`timestamp`,
    epoch milliseconds), frost-protection flag and network flag. Every field
    parses defensively; absent keys stay `None`.
  - `read_freshwater_overview()` / `parse_navigator_freshwater_response()` /
    `IdmWebFreshwater`: the `system.freshwater/overview` frame with the DHW
    circulation-pump state, the numeric status info, the DHW system mode and
    the two tank temperatures (as `IdmWebValue`, `°C`).
  - `NAVIGATOR10_STATISTIC_*` constants: the `statisticType` selector values
    (0 heat-pump runtimes, 2 bivalence runtime, 3 EM heat pump, 4 EM heating
    element, 5 energy flow, 6 heat quantities; 1 is answered "not available")
    and the `periodType` aggregation values (0 daily rows, 1 today, 7 lifetime
    totals), so consumers no longer hardcode unverified numbers.

No register, wire-encoding or write-validation changes. The web clients stay
read-only by design.

## [2.6.0] - 2026-09-27

### Added

- **Read-only error-code database** (`get_error_code_info()` returning an
  `ErrorCodeInfo`): 2005 controller error codes decoded from the
  configuration of the Windows service tool ("IDM Smart Navigator" 2.3.118,
  NAV10 protocol session of 2026-09-27). The controller message range 20–999
  — the range the Modbus `internal_message` register reports — carries
  German texts for 343 codes; every one of the 90 hand-collected codes of the
  Home Assistant integration's `internal_messages.py` table matched the
  database one-to-one, which validates the numbering as the same namespace.
  The 10000+ blocks cover device-side errors (20000 display, 30000+ outdoor
  unit, inverter, fan, EVD, Carel peripherals, cascade devices). Each entry
  carries the affected component (`text`, "Wärmepumpenvorlauf") and, where
  the vendor has one, the error kind (`info`, "Maximaltemperatur");
  `display_text` joins both exactly as the controller display does. Where
  shipped, German user and service remediation texts are included (1160 and
  1346 entries respectively). Texts are German only — the vendor translation
  table has no English for these enums. The data is packaged as
  `error_codes.json` (one entry per line for reviewable diffs) and can be
  regenerated with `scripts/generate_error_codes.py` from a capture; the
  capture itself stays out of the repository because it also contains
  plant-identifying data.

## [2.5.0] - 2026-09-27

### Added

- **Navigator 1.0/1.7: the official FC01/FC05 coil block (3000–3003) is
  mapped.** `c3000` (Störungsmeldung quittieren) becomes the 1.x
  `error_acknowledge` — a write-only COIL register — so consumers resolve the
  acknowledge by name on every family and the 1.x mechanism no longer falls
  back to the shared family's undocumented holding register 1999. The demand
  coils map as read-only binary registers: `demand_heating_17` (c3001,
  Anforderung Heizen), `demand_cooling_17` (c3002, Anforderung Kühlen) and
  `demand_dhw_17` (c3003, Anforderung Vorrangladung). They carry the `_17`
  suffix because the shared family's identically named registers at
  1710–1713 are writable GLT demand *inputs*, while the 1.x coils report the
  controller's live demand *status*. `c3003` is documented read/write
  (Vorrangladung anfordern) and a working FHEM configuration writes it daily
  (idm-heatpump-hass issue #319), but it stays read-only until a hardware
  capture confirms what writing `0` does to a running demand — a switch
  entity would toggle both directions.
- **Optional coil extension on the transport boundary.** `IdmCoilTransportExtension`
  adds `read_coils` (FC01) and `write_coil` (FC05) beside the existing word
  methods; the built-in Pymodbus transport implements it. The extension is
  deliberately not part of `IdmModbusTransport`, so injected transports
  written against the original 1.0 boundary keep satisfying the base
  protocol and the client's constructor validation. The client detects the
  extension at call time and raises an actionable error naming it when a
  coil register is read or written through a transport without coil
  support. Coil reads flow through the existing batching, retry,
  Illegal-Data-Address quarantine and suspect-value machinery, normalised
  to 0/1 words; `RegisterType.COIL` registers are guarded to
  `DataType.BOOL` at construction.

### Fixed

- **`get_register` now resolves the model map before the legacy
  `CORE_REGISTERS` short-circuit.** Previously `error_acknowledge` resolved
  to the shared family's holding register 1999 even with a detected
  Navigator 1.7, although the 1.x map defines no such register — a
  model-scoped lookup must never hand back a definition the detected model
  does not have. The default (no model) path is unchanged: the default map
  contains every CORE register with identical addresses, so only 1.x-family
  name shadows behave differently — exactly the intended fix.

## [2.4.3] - 2026-09-25

### Fixed

- **Navigator 1.0/1.7: `dhw_setpoint` (FW030, 2152) is a float pair, not a
  single word.** A hardware capture on firmware N1.MLj
  (idm-heatpump-hass issue #364, September 2026) proved the
  firmware-specific exception to the Rev.1 table: addresses 2152/2153
  answer `(0, 0x4238)`, which is exactly 46.0 °C as an IEEE-754 float, low
  word first — the Frischwasser-Solltemperatur the controller displays.
  Reading 2152 as UINT16 returned the constant low word `0`, which the
  documented 35–60 range correctly rejected (the shape 2.4.2's diagnostics
  exposed). Moving the setpoint on the controller and writing it over
  Modbus both change the pair, in both directions. The register is now a
  `FLOAT` spanning 2152–2153 with the documented 35–60 range unchanged;
  the following address (2154) times out and stays unused.

### Changed

- **Heating-curve step hint 0.1 → 0.05, both protocol families.** The 0.1
  hint was a UI assumption from #81; the same N1.MLj plant runs a curve of
  0.35, off the 0.1 grid, and its controller UI steps by 0.05. The hint is
  a consumer presentation hint only — it never rounded writes — so every
  previously reachable value stays reachable.

## [2.4.2] - 2026-09-25

### Added

- **Per-register read outcomes for diagnostics: `IdmModbusClient.get_register_outcomes()`.**
  The client now keeps one bounded record per register name describing the
  last read: `status` (`ok` / `suspect` / `unsupported` / `device_error` /
  `decode_error`), the last decoded `value` — retained even when it was
  rejected as outside the documented range — the raw 16-bit `raw_words` as
  last seen on the wire, the register `address`, and the `reason` for a
  rejection (`below_min` / `above_max` / `not_in_enum` / `illegal_address` /
  `device_error` / `decode_error`). Values that used to vanish silently in
  the suspect drop path are now visible: a register documented as UINT16
  that actually carries the low word of a 32-bit float shows up as a
  constant `0` with its reason instead of nothing (the shape observed for
  the freshwater DHW setpoint on Rev.0-era firmware, idm-heatpump-hass
  issue #364). `_is_value_suspect` is unchanged; it now delegates to the
  new `_suspect_reason`, and `reset_failed_registers()` clears the records
  along with the failure tracking.

## [2.4.1] - 2026-09-24

### Added

- **Navigator 1.0/1.7 status words carry their documented ranges.** The
  status block from 1502 (heating-circuit status 0-2, compressors 0-1,
  pumps 0-2, compressor stages 0-12, cascade 0-8, solar 0-17, smart grid
  0-3, ISC 0-8) now declares the MIN/MAX columns of the official
  ma_de_812049 Rev.1 table as `min_val`/`max_val`. Rev.0-era 1.x firmware
  is documented only up to address 1501 and answers the newer status words
  with uninitialized memory instead of an Illegal Data Address rejection
  (observed on firmware N1.MLj, idm-heatpump-hass issue #364: register
  1502 returned random words every poll). Consumers can now reject such
  reads as out of range. The fault number (1500) and the byte-doubled
  operating mode (1501) deliberately keep no range.

## [2.4.0] - 2026-09-24

### Added

- **Navigator 1.0/1.7 holding block: the complete official RW table.** The
  full FC03/FC06 parameter block 2000-2152 of the official iDM Modbus TCP
  documentation for Navigator 1.0/1.7 (ma_de_812049 Rev.1, register table
  2016-06-13) is now mapped, after the same table was confirmed against a
  working FHEM configuration on a real Navigator 1.7 (idm-heatpump-hass
  issue #319, September 2026): reads and daily writes of the operating
  modes 2000/2002, and float reads at 2016/2030 returning exactly the
  documented defaults (22/18), which settles the block's float word order
  (low word first, as the official datatype section states). New writable,
  EEPROM-sensitive registers (the official document allows 300 000 write
  cycles per register and skips identical values):
  `system_mode_17` (2000) and `hc_a_operating_mode` … `hc_g_operating_mode`
  (2002-2014) with their own enum tables — the value sets deliberately
  differ from the shared family's `system_mode`/active hc mode — plus, per
  heating circuit A-G, the shared family's names for identical parameters
  (`hc_*_room_setpoint_heat_normal` 15-30, `hc_*_room_setpoint_heat_eco`
  10-25, `hc_*_heating_curve` 0.1-3.5 with step 0.1, `hc_*_heating_limit`
  0-50, `hc_*_setpoint_flow_constant` 20-90,
  `hc_*_room_setpoint_cool_normal`/`_cool_eco` 15-30, `hc_*_cooling_limit`
  0-36, `hc_*_setpoint_flow_cooling` 8-30), the signed
  `bivalence_point_1_17`/`bivalence_point_2_17` (2146/2148, -20..20),
  `external_demand_temp_heating` (2142, 20-65) and
  `external_demand_temp_cooling` (2144, 10-25),
  `solar_operating_mode_17` (2150, Automatic / Domestic Water / Heat
  Storage / Domestic Water + Heat Storage / Heat Source / Pool) and
  `dhw_setpoint` (2152, Frischwasser-Solltemperatur FW030, 35-60). The
  byte-sized parameters are mapped as whole-register UINT16 values (a full
  register is reserved per value, confirmed by the capture); the bivalence
  points are INT16. The official FC01/05 coil block (3000 Störung
  quittieren, 3001 Anforderung Heizen, 3002 Anforderung Kühlen, 3003
  Anforderung Vorrangladung) is documented in the same table but stays
  unmapped until the transport implements FC01/FC05.

## [2.3.0] - 2026-09-23

### Added

- `IdmNavigator10WebClient.read_home_detail()` (Navigator 10 only): reads the
  home screen the way the built-in display does — the controller's demand
  reason ("Anforderungsgrund") per widget, including **PV**, plus the live
  energy-flow `pv`/`grid` power values.
- New public web API: `IdmWebHomeDetail` (with `pv_demand_active`),
  `IdmWebDemandReason`, `decode_navigator10_demand_reason()`,
  `parse_navigator_home_response()` and the bit tables
  `NAVIGATOR10_HEATING_DEMAND_REASON_BITS` / `NAVIGATOR10_DHW_DEMAND_REASON_BITS`,
  which reproduce the web UI's decode priority bit for bit (firmware
  jsonVersion 11, validated against live frames). Documented in the README,
  `docs/API-Contract.md`, `docs/Navigator-Protocol-Analysis.md` and
  `docs/Examples.md`.
- No changes to the register map, wire encoding, write validation or any
  existing public API.

## [2.2.0] - 2026-09-14

### Added

- Optional `RegisterDef.step` metadata, exported by the registry and schema:
  heating curves use 0.1, zone room setpoints use 0.5 °C (#81).
- Document that the official zone setpoint min/max columns are blank;
  no undocumented bounds or write rounding are introduced.

### Fixed

- Merge CI updates from #92, #95, #96, #102 and #103, keeping CodeQL
  init/analyze on 4.38.0 together. Group future CodeQL Dependabot updates.
- Record the first 2.0.0 integration consumer and missing 2.1.2 matrix entry.

## [2.1.2] - 2026-09-14

### Fixed

- Navigator 10 skips explicitly inaccessible optional setting sections, retaining
  the other values and failing if no section is readable. Malformed responses
  still raise a response error. This covers setting ID 13259 on NAV10_20.24
  ([integration issue #325](https://github.com/Xerolux/idm-heatpump-hass/issues/325)).
- Navigator 2.0 login detection requires a form with a PIN/password input;
  Angular application shells mentioning login or CSRF no longer imply a rejected PIN.

### Added

- Repository tooling: `scripts/consolidate_changelog.py` folds a version's
  prerelease changelog sections into the stable section at the cut, and
  `tests/test_changelog_consolidation.py` enforces the version-to-version
  rule from `2.1.1` on (the `2.0.0b1` history keeps its published shape).
  The changelog now also opens with the project's support links, matching
  the badges at the top of the README.

## [2.1.1] - 2026-09-13

### Fixed

- **Navigator 1.7 compressor statuses were named `compressor_N_status`.** The
  shared family calls them `compressor_status_N` (1100-1103), and consumers
  key translations and binary-sensor metadata by that name. The four 1.7
  registers (1509-1512) are renamed to match; no address, datatype or
  behavior changed.


## [2.1.0] - 2026-09-13

### Added

- **Navigator 1.0/1.7 protocol family support.** A new `MODEL_NAVIGATOR_17`
  model exposes the 1.x family's official register table (`ma_de_812049`,
  dated 2016-06-13): 44 FC04 FLOAT values (1000-1088 — outdoor/flow/DHW/
  solar/ISC temperatures, humidity at 1046, thermal power and cumulative
  energy meters) and 25 status words (1500-1524 — fault number, operating
  mode, heating-circuit and compressor statuses, pump statuses,
  cascade/solar/smart-grid/ISC modes). The map is strictly separate from the
  shared 2.0/10/Pro families — the data points differ address by address —
  and its base registers are all read-only. `hp_operating_mode` (1501) is
  UCHAR per the official table, because firmwares return the mode byte
  doubled into the word (a value of 1 arrives as 0x0101).
- **Post-2016 PV supplement (writable).** When the detection probe at
  address 74 responded, the 1.7 map additionally carries the PV/
  energy-management registers iDM documented after the 2016 table:
  `pv_surplus` (74), `electric_heater_power` (76), `pv_production` (78) and
  `house_consumption` (82) accept the same volatile GLT writes as on the
  shared family, and `power_consumption_hp` (4122) is a read-only
  measurement. Older 1.x firmware that rejects address 74 keeps the pure
  read-only map.
- **1.x family detection.** `detect_model` classifies the family through its
  response signature: the core input block (1000) responds while the shared
  family's heating-circuit base (1350), active-mode base (1498) and
  zone-module base (2000) are rejected with Modbus Illegal Data Address. The
  1350 rejection gates the signature — impossible on the shared family — and
  runs before the circuit-based classification, because the shared
  active-mode probes (1498-1504) overlap the 1.x status block (1500-1524)
  and would otherwise fake heating circuits. Updated 1.x firmware answering
  the PV block or the power registers still classifies as 1.7 and reports
  `has_pv`. `probe_register` records per-address Illegal-Data-Address
  rejections for this; detection performs no extra I/O.
- `PUMP_STATUS_OPTIONS` and `MODEL_NAVIGATOR_17` are exported constants; the
  register schema snapshot (`tests/fixtures/register_schema_v1.json`) gains
  `navigator_17` and `navigator_17_pv` maps; `docs/Modbus-Register.md`
  documents the 1.7 table with a code-validated test.

### Notes

- The 1.x holding block (2000+) and coil block (3000+) remain unmapped;
  enabling further writes requires their per-register semantics from an
  official source or hardware verification first.

## [2.0.1] - 2026-09-08

### Fixed

- **`supported_models` claimed Navigator 2.0 / Pro support for the 33
  Navigator-10-only registers.** `build_register_map` withholds the heat-sink,
  groundwater, additional-fault, external-pump-demand, power-limit and booster
  blocks from every model but Navigator 10 (the others answer Illegal Data
  Address), yet each of those registers kept the all-models default, so
  `to_schema()` and `tests/fixtures/register_schema_v1.json` exported
  metadata that contradicted the map they came from. They declare
  `("Navigator 10",)` now; the snapshot is regenerated. No address, datatype,
  size, function code or gate changed.
- **`compressor_status_3` / `_4` had no binary metadata.** 1100-1103 are
  documented identically and all four are `binary=True`, but only 1 and 2 were
  listed, so `get_binary_register_metadata()` returned `None` for 3 and 4 and
  a consumer fell back to name heuristics. All four map to `running`.
- **`docs/Modbus-Register.md` documented humidity 1392 as `UCHAR`.** The
  official tables, `docs/Register-Map-Invariants.md` and the code all say
  `FLOAT` (two registers, range 0..100, overlapping `hc_a_mode` at 1393 by
  design). The row is corrected and a test now checks every base-table row's
  datatype and range against the code, not only the heating-circuit rows.
- **Navigator 10 web: `timeout` did not bound the WebSocket connect.** The
  float passed to `ws_connect(timeout=...)` is aiohttp's *close* timeout
  (3.10+ spells it `ClientWSTimeout(ws_close=...)` and warned on every
  connect). A controller that accepted TCP but never answered the upgrade
  held `connect()` for aiohttp's session default of 300 s instead of the
  documented 8 s. The connect, the upgrade and the authorization frame now run
  under `asyncio.timeout(timeout)`, and the close timeout is passed the way
  aiohttp wants it.
- **Navigator 10 web: `close()` during a request re-opened the connection.**
  Closing the websocket fails the request in flight with the CLOSED frame,
  which the reconnect loop took for a device-side drop: it opened a new
  websocket and, on the owned-session path, a new `ClientSession` after
  `close()` had returned, and nothing ever closed them (a Home Assistant
  reload while a poll runs). The request now fails with
  `IdmWebWebSocketError` and does not reconnect; an explicit `connect()`
  still re-opens the client.
- **Navigator 10 web: handshake failures escaped as raw aiohttp errors.**
  `WSServerHandshakeError` (no 101: wrong port, an HTTP frontend, a firmware
  answering the `auth_code` with a status) and `ServerDisconnectedError` are
  `ClientError` but not `OSError`, so `connect()` raised them unwrapped where
  the docs promise `IdmWebError`. They are `IdmWebConnectionError` now.
- **Navigator 10 web: a non-object JSON reply raised `AttributeError`.** The
  setting, statistic and notification parsers called `.get()` on whatever
  `json.loads` returned; `null`, `[]`, a number or a string reached the caller
  as `AttributeError`. They raise `IdmWebResponseError`.
- **Navigator 2.0 web: polls after login leaked raw transport errors.** Only
  the login path translated aiohttp and OS errors; every later `read_data()`
  raised `ClientConnectorError`, `ServerDisconnectedError`, `OSError` or the
  bare `TimeoutError`. `IdmWebTimeoutError` was never raised by this client
  at all. `_request_text` now maps them to `IdmWebTimeoutError` and
  `IdmWebConnectionError`.
- **Navigator 2.0 web: HTTP 401/403 on login was reported as a detection
  failure.** The status mapping to `IdmWebPinRejectedError` existed but every
  caller reached during `login()` swallowed it, so the consumer got
  `IdmWebResponseError("NAV2 web detection failed ...")` for a wrong PIN.
  The authentication error is kept and raised.
- **Navigator 2.0 web: no recovery after the session expired.** When a data
  endpoint served the login page again (cookie expired, controller rebooted),
  `read_data()` raised `IdmWebAuthenticationError` on every poll and never
  logged in again, so a valid PIN looked permanently rejected until the
  consumer restarted. It now re-logs in once, mirroring the CSRF retry, and
  raises only if the endpoint still serves the form.
- **Errors *raised* by pymodbus escaped the library as pymodbus types.**
  `check_transport_response` only covered failures pymodbus reports as a
  response object. A request that got no answer (`ModbusIOException`: timeout,
  cancelled request, short frame) and a dropped link (`ConnectionException`)
  are raised instead, and inherit from `ModbusException` only, so they bypassed
  the retry and reconnect loop, `probe_register()` (documented to return
  `None`) and `detect_model()`, and reached consumers that catch
  `IdmModbusError` as foreign exceptions. The built-in transport now
  translates them: `ConnectionException` to `IdmConnectionError`, every other
  `ModbusException` to `IdmTransportError`, with the original as `__cause__`.
- **A dropped pymodbus client was orphaned, not closed, on reconnect.** When
  the controller closed the idle socket, `connect()` built a second
  `AsyncModbusTcpClient` and let go of the first without `close()`. The first
  still owned pymodbus's own reconnect task (`reconnect_delay=0.5`), so it
  re-opened a TCP session that nothing owned and `disconnect()` never closed:
  two live connections to the heat pump. The stale client is closed first now.
- **A short batch answer reconnected instead of isolating the register.** The
  built-in transport raised `IdmTransportError` for a response shorter than
  requested, pre-empting the client's central check that deliberately
  classifies this as `IdmDeviceError` so `read_batch()` falls back to single
  reads. With the default transport that fallback was unreachable: a firmware
  that answers one batch short failed every poll with a reconnect. The
  transport passes the words through and the client classifies them.
- **`detect_model()` reported a wrong model when the link died mid-way.**
  Every probe turns a transport failure into "register not implemented", so a
  Navigator 10 with several circuits, solar and zone modules came back as a
  bare Navigator 2.0 with circuit A, and was persisted as such. Detection now
  raises `IdmConnectionError` when the connection is still suspect after the
  probes.
- **The `2.0.0` release was missing from `docs/compatibility-matrix.json`.** The
  contract test `test_hass_compatibility_matrix_covers_current_api_version`
  requires an entry for the version in `pyproject.toml`, so `pytest` failed on
  `main` and the `validate` job of `release.yml` would have refused the next
  release. The entry is added; it records that `2.0.0` is the stable of the
  line validated as `2.0.0b1` with integration `0.16.0-beta.1`.

## [2.0.0] - 2026-08-26

Stable release of the `2.0` line after validation of `2.0.0b1` with Home
Assistant integration `0.16.0-beta.1`. There are no register-map, encoding,
write-safety or wire-protocol changes from the beta.

### Changed

- **The contract tests point at the integration's `main` again.** They were
  aimed at `claude/idm-heatpump-0.16.0` while both sides of the pymodbus break
  were in flight, because the integration's `main` still spoke pymodbus and
  could not pass against `2.0.0` — CI would have reported an expected break as
  a regression. [Xerolux/idm-heatpump-hass#255](https://github.com/Xerolux/idm-heatpump-hass/pull/255)
  is merged, so `main` is the migrated consumer now and the temporary pin is
  gone.


### Fixed

- **Neither release workflow could ship a `2.x` wheel.** Its smoke check installed
  the plain wheel and then built an `IdmModbusClient`, which since `2.0.0`
  raises the `ImportError` naming the `[pymodbus]` extra — by design. This
  failed the `2.0.0b1` release run at *Inspect built package*, before the tag
  and the upload, so nothing was published. `publish.yml` carried the identical
  check and would have failed the same way. Both now assert what the plain wheel
  must do (imports, `py.typed`, register map, no pymodbus present, and the
  built-in transport refusing to build with an actionable message), then install
  the extra and assert the transport works.
- **The release-tag glob accepted a tag that can never publish.** It ended in
  `*`, so `v2.0.0-beta.1` passed and then failed the `pyproject.toml` match,
  because the build normalises that version to `2.0.0b1`. The check is PEP 440
  now, like `release.yml`, and the error names the accepted forms.

### Documentation

- **The retry and transport documentation now consistently uses the public
  `2.0` exception hierarchy.** Caller-supplied transports raise
  `IdmConnectionError`, `IdmTransportError`, `IdmDeviceError` or
  `IllegalAddressError`; only the optional built-in transport deals with
  pymodbus exceptions internally.
- **The install instructions pointed at a package that cannot run the examples
  next to them.** `README.md`, `docs/Home.md` and
  `docs/Installation-and-Setup.md` all showed `pip install idm-heatpump-api`
  followed by an `IdmModbusClient` example, which since `2.0.0` raises an
  `ImportError`. They now name the three install forms — `[pymodbus]` for
  standalone use, `[web,pymodbus]` with the web supplement, and the plain
  package for consumers injecting their own transport — and the release body
  does the same.
- **`README.md` gained an "Upgrading from `1.x`" section.** Nobody has to stay on
  `1.0.3`: `pip install "idm-heatpump-api[pymodbus]"` gives what `1.0.3` gave,
  and the only code change is `except ModbusException` becoming
  `except IdmModbusError`.
- **Recorded that a release takes two dispatches.** `release.yml` tags with
  `GITHUB_TOKEN`, and GitHub does not start workflows for events that token
  creates, so the `push: tags` trigger in `publish.yml` never fires and the
  package does not reach PyPI on its own. `AGENTS.md` and
  `docs/RELEASE_PROCESS.md` now say to run **Release** and then **Publish**
  with the tag, and to verify on PyPI rather than trusting a GitHub release
  with assets attached. Also notes that the PyPI JSON API leads the simple
  index pip reads, and that pip caches that index.



## [2.0.0b1] - 2026-08-25

First beta of the `2.0.0` line. **Breaking release:** pymodbus is no longer part
of the public contract. The library owns its error hierarchy, and the built-in
Modbus TCP transport is an optional extra. A consumer that injects its own
transport — the documented path since `1.0` — installs no Modbus library at all
and catches no foreign exception types.

See [#85](https://github.com/Xerolux/idm-heatpump-api/issues/85).

Pinned by Home Assistant integration `0.16.0-beta.1` as
`idm-heatpump-api[web]==2.0.0b1`. A bare `pip install idm-heatpump-api` resolves
to the newest stable release; name this version explicitly to get the beta.

### Breaking

- **An error hierarchy of its own, not rooted in pymodbus.** New:
  `IdmModbusError` (base), `IdmConnectionError` (the connection is not up or
  was dropped), `IdmTransportError` (no usable answer: timeout, a short or
  shifted response) and `IdmDeviceError` (the device answered and refused).
  `IllegalAddressError` now inherits from `IdmDeviceError` instead of
  `pymodbus.exceptions.ModbusException`.

  `except ModbusException` no longer catches anything this library raises.
  Consumers catch `IdmModbusError` or one of its subclasses instead.

- **pymodbus is an optional extra.** The base package has no runtime
  dependency on it any more. The built-in transport needs
  `pip install idm-heatpump-api[pymodbus]` and otherwise raises an `ImportError`
  that says exactly that.

- **`quiet_pymodbus_logging()` moved to `idm_heatpump.transport`.** The
  re-export from `idm_heatpump` stays; the import from `idm_heatpump.client` is
  gone.

### Added

- **`IdmDeviceError.exception_code`** carries the numeric Modbus exception code
  as an attribute. Consumers previously had to recover it with a regex over the
  rendered error text in order to name it in a user-facing message.

- **`create_pymodbus_transport()`** and **`resolve_slave_param()`** in
  `idm_heatpump.transport` build the built-in transport and resolve the
  `slave`/`device_id` parameter name of the installed pymodbus version.

### Changed

- `get_last_error_context().error_type` reports the more precise library type
  (`IdmTransportError`, `IdmDeviceError`) instead of `ModbusException`.

### Migration

```python
# before
from pymodbus.exceptions import ModbusException

try:
    await client.read_batch(registers)
except ModbusException:
    ...

# after
from idm_heatpump import IdmModbusError

try:
    await client.read_batch(registers)
except IdmModbusError:
    ...
```

If you use the built-in transport, add the extra:
`pip install "idm-heatpump-api[web,pymodbus]"`.


## [1.0.3] - 2026-08-22

Wartungs-Release: ausschließlich CI-/Security-Toolchain-Updates, keine
Änderung an der Bibliothek. Das öffentliche API-Verhalten ist identisch zu
1.0.2 – ein Update ist für Konsumenten optional.

### Changed

- **CodeQL-Analyse aktualisiert:** `github/codeql-action/init` und
  `github/codeql-action/analyze` in `.github/workflows/security.yml` von
  4.37.6 auf 4.37.7 angehoben (CodeQL-Bundle 2.26.3). Beide Actions bleiben
  auf denselben Commit-Digest gepinnt.

### Housekeeping

- Alle offenen Pull Requests wurden nach `main` gemergt. Die verbliebenen
  Feature-Branches (0.7.x-/0.8.2-Ära) enthalten keinen Code, der nicht
  bereits in `main` ist, und wurden bewusst nicht gemergt, da sie `main` auf
  einen älteren Stand zurücksetzen würden.


## [1.0.2] - 2026-08-22

### Added

- **`SENSOR_NAME_MAP` / `WEB_VALUE_DESCRIPTIONS` Erweiterung für Raumtemperaturen (B61–B67):**
  Unterstützung für alle Heizkreis-Raumtemperatursensoren `B61` bis `B67` (`room_temperature_HK_A` bis `room_temperature_HK_G`) im lokalen Web-Client. Live-verifiziert an Navigator 10 ALM 6-15 (Heizkreise A und D, `B64 = 21.8 °C`).



## [1.0.1] - 2026-08-14

Patch-Release: zwei aus dem 1.0.0-Code-Review behobene Fehler, keine
Verhaltensänderung für konforme Nutzung.

### Fixed

- **`IdmModbusClient._connect_internal`** wirft jetzt eine `ConnectionException`
  statt eines rohen `AttributeError`, wenn `client._client` explizit auf
  `None` gesetzt wurde (z.B. durch Tests, die den pre-1.0-Reset-Pattern
  nutzen) und danach `connect()`/`_ensure_connected()` aufgerufen wird.
- **`_PymodbusTransport.write_registers`** nutzt jetzt den zentralen
  `check_transport_response`-Helper statt einer eigenen, unvollständigen
  Fehler-Zuordnung. Schreibfehler mit Exception-Code 2 werden dadurch wie
  bei Reads korrekt als `IllegalAddressError` (permanent) statt als
  transiente `ModbusException` klassifiziert.

## [1.0.0] - 2026-08-04

Erste stabile 1.0.0 der API. Führt die öffentliche Transport-Injektion ein,
damit die Home-Assistant-Integration rohe Modbus-I/O ohne Subclassing und
ohne Override privater API-Mitglieder durch einen injizierbaren Transport
routen kann. Direkter Pymodbus bleibt das Default-Verhalten und ist
beobachtbar identisch zu 0.9.x — bestehende Konsumenten (auch solche mit
offenen Requirements wie `>=0.3.x`) funktionieren weiterhin unverändert.

### Added

- **`IdmModbusTransport`** als `@runtime_checkable Protocol`: der stabile
  1.0-Vertrag zwischen der geräteagnostischen IDM-Bibliothekslogik
  (Register-Maps, Codecs, Batching, Retry, Quarantine, Model Detection,
  Write Safety) und dem konkreten Byte-Transport. Umfasst Lifecycle
  (`connect`/`close`/`connected`) sowie rohe Registerwörter (FC03/FC04
  Reads, FC16 Writes). Transports besitzen keinen eigenen Retry, Lock,
  Batching oder Write Safety.
- **`IdmModbusClient(..., transport=None)`** als neuer keyword-only
  Konstruktor-Parameter. `None` wählt den internen `_PymodbusTransport`
  (Default, beobachtbar identisch zu 0.9.x); ein injiziertes Objekt muss
  das `IdmModbusTransport`-Protocol erfüllen, sonst `TypeError`.
- **`check_transport_response`**-Helper im Transport-Modul: zentralisiert
  das Device-Response-Mapping (Code 2 → `IllegalAddressError` permanent;
  andere Fehler → `ModbusException` transient), sodass Default- und
  injizierte Transports identisch klassifizieren.
- **Exception-Code-Taxonomie** offiziell fixiert: Code 2 (Illegal Data
  Address) permanent; Codes 5/6/10/11 transient (Retry-in-Place, kein
  Reconnect, keine Register-Quarantine); Connection/Timeout/Protocol-Fehler
  Retry mit Reconnect.

### Changed

- `IdmModbusClient` routet Connection-Lifecycle und rohe Reads/Writes jetzt
  über `self._transport`. `_lock`, `_max_retries`, `_connection_suspect`,
  `_record_error_context`, `_retry_command`, Batching, Quarantine,
  Model Detection und Write Safety bleiben API-eigen und unverändert.
- `FakeModbusTransport` (Test-Double) gibt jetzt rohe `list[int]` zurück
  und raiset Exceptions statt pymodbus-shaped Response-Objekte, um das
  Protocol korrekt zu modellieren.

### Compatibility

- **Vollständig abwärtskompatibel.** Der legacy `IdmModbusClient(host)`
  Pymodbus-Pfad bleibt beobachtbar identisch; `client._client = fake`
  funktioniert weiterhin (Property-Alias auf `_transport`).
- Keine Änderung an Adressen, Datentypen, Register-Maps, Web-Client,
  EEPROM-Throttling, Model Detection oder Write Safety.
- Keine neue API-Abhängigkeit (kein `modbus-connection`/`tmodbus`); die
  API bleibt Home-Assistant-unabhängig.
- `v0.10.1` und `v0.11.0-beta.1` (Add-on) bleiben auf dem exakten
  API-0.9.1-Pin; nur das neue Add-on `0.11.0-beta.2` wird explizit auf
  `idm-heatpump-api[web]==1.0.0` pinnen.


## [0.9.1] - 2026-07-26

### Added

- **`IdmModbusClient.eeprom_write_interval`** als öffentliche Property (Getter +
  Setter): ermöglicht Verbrauchern, das EEPROM-Schreib-Cooldown (Default 60s)
  pro Instanz zu überschreiben – z. B. für erweiterte HA-Integrationsoptionen.
  Der Default bleibt 60s; ein Senken erfolgt ausdrücklich auf eigenes Risiko
  (EEPROM-Verschleiß). Setter validiert > 0 und endlich.

### Compatibility

- Keine Änderung an Adressen, Datentypen, Batch-Reads oder dem Web-Client.
  Lediglich eine neue Property; das interne `_eeprom_write_interval` bleibt.


## [0.9.0] - 2026-07-26

Erste 0.9.x-Stable der API. Bündelt die 0.8.6/0.8.7-Zwischenschritte
(Navigator-10-Standby-Erkennung, Sentinel-Authorität) und erklärt sie für
stabil. Keine neuen Brechstellen; alle Änderungen sind additiv und
rückwärtskompatibel.

### Added (seit 0.8.5 stable)

- **`RegisterDef.effective_sentinel_values`** und datentypbasierte
  Default-Sentinels (`DATATYPE_SENTINEL_DEFAULTS`): FLOAT → `-1.0`, UCHAR →
  `255`, UINT16 → `65535`, INT16 → `(-1, -32768)`. Explizite `sentinel_values`
  pro Register bleiben autoritativ (Override/Opt-out). Damit ist die API die
  alleinige Quelle der „unbenutzt/nicht konfiguriert"-Klassifikation.
- **Strenger tertiärer Navigator-10-Indikator:** die Nav10-only-Register
  `power_consumption_hp` (4122) und `thermal_power_flow_sensor` (4126) müssen
  **beide** antworten. Navigator 2.0 / IDM Terra SWM bleiben Navigator 2.0, da
  sie diese Adressen mit Modbus Exception 2 ablehnen.

### Changed

- **Pumpenstatus-Register** (10 Stück) deklarieren explizit
  `sentinel_values=(-32768, 65535, 255)`; `-1` bleibt gültiges „Aus".

### Compatibility

- Keine Änderung an Adressen, Datentypen, Batch-Reads, Schreibpfaden oder dem
  Web-Client. `RegisterDef` erhält nur eine berechnete Eigenschaft; das Feld
  `sentinel_values` ist unverändert. Live verifiziert an einem Navigator 10
  (Firmware `NAV10_20.24-880-g265e09c4a`); Navigator 2.0 / Terra SWM über die
  Unit-Test-Matrix abgesichert.


## [0.8.7] - 2026-07-26

### Added

- **`RegisterDef.effective_sentinel_values`** und datentypbasierte
  Default-Sentinelwerte (`DATATYPE_SENTINEL_DEFAULTS`): FLOAT → `-1.0`, UCHAR →
  `255`, UINT16 → `65535`, INT16 → `(-1, -32768)`. Ein Register ohne
  explizite `sentinel_values` erbt nun den dokumentierten Default seines
  Datentyps; eine explizite Angabe bleibt autoritativ (Override oder Opt-out).
  Damit ist die API die alleinige Quelle für die „unbenutzt/nicht konfiguriert"-
  Klassifikation (SENT-01); die Integration braucht keine numerische Heuristik
  mehr.

### Changed

- **Pumpenstatus-Register** (`charging_pump_status`, `brine_pump_status`,
  `heat_source_pump_status`, `isc_cold_storage_pump_status`,
  `isc_recooling_pump_status`, `heat_sink_charging_pump_signal`,
  `booster_a/b_source_pump`, `booster_a/b_charging_pump`) deklarieren jetzt
  explizit `sentinel_values=(-32768, 65535, 255)` — `-1` bleibt als gültiges
  „Aus" erhalten, das bisher über die Ausnahmeliste `NEGATIVE_ONE_VALID_REGISTERS`
  der Integration abgefangen wurde.

### Compatibility

- Keine Änderung an Adressen, Datentypen, Batch-Reads, Schreibpfaden oder dem
  Web-Client. Lediglich `RegisterDef` erhält eine berechnete Eigenschaft; das
  Feld `sentinel_values` ist unverändert. Verbraucher, die bisher die
  Integrationssseitige Heuristik nutzten, können jetzt
  `effective_sentinel_values` als Autorität verwenden.


## [0.8.6] - 2026-07-26

### Fixed

- **Modellerkennung: echtes Navigator 10 ohne konfigurierten Booster und im Standby wurde als Navigator 2.0 fehlklassifiziert (#170 live).** Die in 0.8.5 gestraffte Sentinel-Validierung für `booster_fault` (4001) schloss korrekt Terra-SWM-Navigator-2.0-Geräte aus, entzog aber auch echten Navigator-10-Anlagen ohne Booster den Ersatz-Indikator, sobald `power_limit_hp` (4108) im Standby einen unplausiblen Wert (`-1.0`/Sentinel bzw. `0.0`) lieferte. `detect_model()` zieht nun zusätzlich die Navigator-10-only-Leistungsregister `power_consumption_hp` (4122) und `thermal_power_flow_sensor` (4126) heran: Antworten **beide** Register (auch mit `0.0` im Standby), gilt das als starker, familienspezifischer Navigator-10-Nachweis. Navigator-2.0-Regelungen (inkl. IDM Terra SWM) lehnen diese Adressen mit Modbus-Ausnahmecode 2 ab, sodass die Unterscheidung sicher bleibt. Verifiziert an einer Live-Anlage mit Firmware `NAV10_20.24-880-g265e09c4a`.

### Compatibility

- Keine Änderung an `RegisterDef`, Modbus-Dekodierung, Batch-Reads, Schreibpfaden oder dem Web-Client. Lediglich `detect_model()` erhält einen zusätzlichen, strengen Tertiär-Indikator (4122 UND 4126 müssen beide antworten).
- Schließt die Lücke aus dem 0.8.5-Kompatibilitätshinweis („echtes Nav10 ohne Booster fällt auf 2.0 zurück"): ein solches Gerät wird jetzt zuverlässig als Navigator 10 erkannt, ohne die Terra-SWM-Sicherung (#44/#65) aufzuweichen.


## [0.8.5] - 2026-07-25

### Fixed

- **Modellerkennung: Navigator 2.0 mit `0xFFFF`-Antwort auf `booster_fault` (4001) wurde als Navigator 10 fehlklassifiziert.** Der in 0.8.4 eingeführte Booster-Fallback wertete **jede** 1-Register-Antwort auf Adresse 4001 als Navigator-10-Indikator — einschließlich des deklarierten „nicht konfiguriert"-Sentinels `255` (roh `0xFFFF`). Einige Navigator-2.0-Regelungen beantworten Navigator-10-only-Register jedoch mit einem Sentinel statt sie mit Modbus-Ausnahmecode 2 abzulehnen (dasselbe Terra-SWM-Verhalten, das 0.8.3 bereits für Adresse 4108 korrigierte). `detect_model()` wertet 4001 jetzt konsistent zu 4108: nur ein **nicht-sentinel** Wert (low byte ≠ 255) gilt als echter Navigator-10-Nachweis. Behebt Integration-Issue #170.

### Compatibility

- **Trade-off (bewusste Entscheidung, dokumentiert):** Ein echtes Navigator 10 **ohne** konfigurierten Booster, das 4001 mit dem Sentinel `255` beantwortet, verliert dieses Ersatz-Indikator. Die Erkennung fällt dann auf `Navigator 2.0` zurück (Registerplan ohne Nav10-only-Block), sofern Adresse 4108 keinen plausiblen Power-Limit-Wert liefert. Abfangen über (a) den primären Indikator 4108, (b) die Verbraucher-Firmware-/Web-Reconciliation (z. B. `NAV10_`-Firmware-Prefix → `set_model_info()`) oder (c) den manuellen Modell-Override in der Integration. Ein Nav 2.0 mit falscher Nav10-Klassifizierung (Nav10-only-Block wird gepollt, EEPROM-Schreibgating aktiv) ist das größere Anlagenrisiko als eine Nav10-Untererkennung, die sicher auf den 2.0-Registerplan zurückfällt.
- Keine Änderung an `RegisterDef`, Modbus-Dekodierung, Batch-Reads, Schreibpfaden oder dem Web-Client. Lediglich die 4001-Wertvalidierung in `detect_model()` ist präzisiert.


## [0.8.4] - 2026-07-22

### Fixed

- **Modellerkennung: Navigator 10 mit Standard-Power-Limit (-1.0) wurde als Navigator 2.0 fehlklassifiziert.** Wenn das Register `power_limit_hp` (Adresse 4108) den Standardwert `-1.0` ("keine Leistungsbegrenzung") liefert, prüft `detect_model()` nun zusätzlich das Booster-Register (Adresse 4001). Echtes Navigator-10-Geräte antworten auf Adresse 4001 sauber (auch ohne installierten Booster mit `0xFFFF` / Sentinel 255), während Navigator-2.0-Geräte (wie Terra SWM) Adresse 4001 mit Modbus Ausnahmecode 2 (Illegal Data Address) ablehnen.
- **`IdmHeatPumpClient.set_model_info()` hinzugefügt:** Erlaubt das explizite Setzen bzw. Überschreiben der Modellinformationen durch aufrufende Verbraucher (z.B. Home Assistant Integration oder Web-Erkennung).

### Compatibility

- Keine Änderung an `RegisterDef`, Modbus-Dekodierung, Batch-Reads, Schreibpfaden oder dem Web-Client. Lediglich die Modellauswahl in `detect_model()` ist für alle Anlagen präzisiert.


## [0.8.3] - 2026-07-22

### Fixed

- **Modellerkennung: Terra SWM / Navigator 2.0 wurde fälschlich als Navigator 10 erkannt.** Register `power_limit_hp` (Adresse 4108) wurde als Navigator-10-Indikator genutzt, wobei bereits das bloße Antworten (ohne Illegal-Address-Fehler) als Indikator gewertet wurde. Einige Navigator-2.0-Regelungen – namentlich die IDM Terra SWM – beantworten diese Adresse jedoch mit einem Sentinel-Wert (`-1.0` / `0xFFFF` oder `0.0`) anstatt sie abzulehnen. Dadurch wurde die Anlage als Navigator 10 klassifiziert, beim nachfolgenden Poll des Navigator-10-only-Registerblocks (ab 4001) korrekt mit Modbus-Ausnahmecode 2 abgelehnt und das Setup brach ab. Die Erkennung wertet jetzt nur noch plausible, konfigurierte Power-Limit-Werte (>0 kW, ≤200 kW) als Navigator-10-Indikator; Sentinel- und Nullwerte führen zur korrekten Klassifizierung als Navigator 2.0. Siehe Integration Issue #44.

### Compatibility

- Keine Änderung an `RegisterDef`, Modbus-Dekodierung, Batch-Reads, Schreibpfaden oder dem Web-Client. Lediglich die Modellauswahl in `detect_model()` ist für von der Fehlklassifizierung betroffene Anlagen korrigiert; alle anderen Installationen verhalten sich unverändert.


## [0.8.2] - 2026-07-20

### Added

- Add a Home-Assistant-independent binary register metadata catalog with explicit on/off values, optional bit masks, active-low inversion, and neutral semantic device classes.
- Add `get_binary_register_metadata()` for heating, cooling and hot-water demands, summary alarms, compressor status registers, and dynamically generated zone-room relay names.
- Export the new binary metadata types and catalog through the package-root public API.
- Document the binary metadata contract and add validation, register-map, dynamic-name, and public-API snapshot tests.

### Compatibility

- The change is additive. Existing `RegisterDef` objects, Modbus decoding, batch reads, writes, and direct Pymodbus consumers remain unchanged.

## [0.8.1] - 2026-07-19

### Fixed

- Mark zone-module room relay registers (`zm{z}_room{r}_relay`) as binary status bits. The registers keep their `UCHAR` wire type but now carry `binary=True` so downstream consumers (e.g. the Home Assistant integration) expose them as `binary_sensor` entities with `on`/`off` instead of numeric sensors showing `0`/`1`. Matches the existing library convention for UCHAR status bits (`heating_demand`, `cooling_demand`, `compressor_status_*`). Closes Xerolux/idm-heatpump-hass#128.
- Correct heating-circuit address drift in `docs/Modbus-Register.md`. Six UCHAR blocks (`hc_X_heating_limit`, `hc_X_setpoint_flow_constant`, `hc_X_cooling_limit`, `hc_X_setpoint_flow_cooling`, `hc_X_active_mode`, `hc_X_parallel_shift`) were documented at the shifted addresses introduced in 0.6.0 (e.g. `1443+idx`), even though the code had already been reverted to the original overlapping addresses that preserve the documented heating-curve-G / heating-limit-A boundary (e.g. `1442+idx`, matching `docs/Register-Map-Invariants.md` and `tests/fixtures/register_schema_v1.json`). The detailed table and the `## Heating Circuits A-G` patterns table now both match the code for all circuits A-G. Source: 2026-07-16 Navigator 10 live capture and the authoritative register map. No code change; documentation and tests only.
- Add a regression test (`tests/test_modbus_register_doc.py`) that parses the documented heating-circuit tables and locks every address against the register map built by `build_register_map`, preventing future drift.

## [0.8.0] - 2026-07-16

### Fixed

- Detect non-contiguous heating-circuit configurations (e.g. only circuits A and D installed, with B/C unconfigured) in `IdmModbusClient.detect_model()`. Heating-circuit detection no longer early-breaks after two sentinel slots and additionally probes the active operating-mode register (1498-1504) as a second presence signal, so an installed circuit that reports -1.0 on its flow-temperature register is still detected when its active-mode register confirms configuration. Source: two-device Navigator 10 capture (2026-07-16).
- Expose heating-circuit flow temperature, pump, and mixer for circuits B-G in the Navigator 10 web client. Previously only HK A and HK C were mapped; HK D (and B/E/F/G) were silently dropped even when the controller reported them. Mappings follow the verified linear raw-key sequences B51+i (flow temperature), M31+i (pump), and M41+i (mixer); B54/M34/M44 for circuit D confirmed live on a Navigator 10 ALM with circuits A+D (2026-07-16).

## [0.7.7] - 2026-07-16

### Fixed

- Stabilize Navigator 2.0 local web logins for direct IPv4/IPv6 hosts by allowing aiohttp to accept cookies from IP literals when the API creates its own HTTP session.

## [0.7.6] - 2026-07-11

### Fixed

- Propagate exhausted transport and no-response failures from grouped and
  individual fallback reads instead of treating them as register-specific
  errors and potentially disabling otherwise valid registers.
- Treat the hardware-verified value `255` at cascade capability register 1147
  as unavailable during model detection instead of enabling an unsupported
  cascade register block.

### Added

- Allow consumers to quarantine device-specific registers from grouped reads
  after an external plausibility check detects a valid-looking but wrong batch
  value.
- Add an explicit `allow_custom_register` escape hatch for advanced raw writes.
  It bypasses only detected-model map membership while retaining datatype,
  numeric and write-metadata validation.

## [0.7.5] - 2026-07-10

### Fixed

- Mark the hardware-verified unavailable values for variable input, battery
  state of charge, booster fault, external humidity, external room
  temperatures, humidity sensor B31 and external groundwater-pump demands as
  register sentinels. They are no longer quarantined, re-read individually and
  warned about on every polling cycle as if they were corrupt batch values.

### Tests

- Record the anonymized Navigator 10 FC04 hardware capture and regression-test
  the sentinel metadata used by batch validation.

## [0.7.4] - 2026-07-10

### Fixed

- Restore the official Navigator 2.0/10 heating-circuit addresses and decode
  `humidity_sensor` at address 1392 as a two-register IEEE-754 float. The
  previous overlap-normalization changed documented addresses and exposed the
  humidity float's low byte as a 0-255 percentage value.
- Split overlapping logical register ranges into separate Modbus requests so
  each IDM data point is read with its documented start address and size.
- Treat pymodbus `ModbusIOException` no-response failures as connection
  failures: close the potentially stale TCP socket, reconnect, and retry the
  interrupted request instead of repeatedly using the same dead session.

### Documentation

- Add mandatory agent guidance and a source-backed register-map invariants
  reference covering Navigator 1.x isolation, Navigator 2.0/10 overlaps,
  encoding, batching, function-code evidence, and write safety.

## [0.7.3] - 2026-07-10

### Fixed

- Do not report unconfigured Navigator heating-circuit slots as active when
  their responding flow-temperature register contains the documented `-1.0`
  unavailable sentinel.

## [0.7.2] - 2026-07-10

### Fixed

- Stop grouped Modbus reads from spanning unrequested address gaps, quarantine
  registers whose batch values violate their declared range or enum metadata,
  and validate the individual recovery value before exposing it.
- Define the physical 0-100 % range for `humidity_sensor`, preventing corrupt
  batch values from reaching consumers.

### Added

- Expose batch-quarantined register names through client diagnostics and
  `get_batch_unsafe_registers()`.

## [0.7.1] - 2026-07-09

### Security

- Validate local web client hosts before constructing HTTP or WebSocket URLs,
  preventing URL-authority injection and unintended PIN disclosure.
- Run release validation with read-only GitHub permissions, remove unnecessary
  OIDC access, and expose write credentials only during the final push step.

### Fixed

- Reject unsupported enum values, ambiguous boolean inputs, non-finite values,
  and fractional values for integer Modbus registers before writes are sent.
- Reset transient Modbus failure counters after a successful individual read so
  intermittent errors cannot permanently disable a working register.
- Reject malformed Navigator 10 authorization payloads without leaking the
  WebSocket and reject Navigator 2.0 JSON authentication errors as data.
- Validate manual heating-circuit identifiers as exactly one letter from A-G.
- Normalize repository text files to LF and enforce LF through `.gitattributes`.

### Changed

- Reuse freshly probed Navigator 2.0 endpoint responses for the initial data
  snapshot, avoiding duplicate HTTP requests during startup.

### Tests

- Add regression coverage for host validation, IPv6 URL formatting, malformed
  authentication payloads, safe Modbus writes, failure-counter recovery,
  heating-circuit validation, and Navigator 2.0 probe reuse.

## [0.7.0] - 2026-07-09

### Added

- Add the documented `IdmModbusClient.get_unsupported_registers()` query for
  consumers that maintain a polling skip-list. It reports only registers
  explicitly rejected by the controller with Modbus exception code 2.

## [0.6.5] - 2026-07-09

### Changed

- Refresh release metadata after 0.6.4.

## [0.6.4] - 2026-07-09

### Changed

- Optimize the Navigator 10 web client request path: the recoverable- and
  reconnect-error tuples are now built once at module import instead of being
  reconstructed on every websocket request.
- Parse the Navigator 10 authorization response only once during connect (new
  `_parse_auth_response` helper) instead of decoding the same frame twice.
- Remove a redundant second normalization of the lookup key in
  `parse_idm_html_table_values`.
- Make the Navigator 2.0 `read_data` path filter explicit and self-documenting
  (`selected_paths`).

### Fixed

- Harden `IdmNavigator20WebClient.close()` so a failing `session.close()`
  cannot leak the session reference or leave detected endpoints and the CSRF
  token behind. It now matches the defensive close behavior of the Navigator 10
  client.

### Tests

- Add coverage for `IdmNavigator10WebClient.read_statistics` (previously 0%).
- Add coverage for Navigator 2.0 `capabilities()` and `diagnostics()`.
- Add constructor-validation tests for both web clients.
- Add `__aenter__`/`__aexit__` context-manager tests for both web clients.
- Add a Navigator 2.0 close test that fails the underlying session close.

## [0.6.3] - 2026-07-07

### Fixed

- Treat `TimeoutError` (including `asyncio.TimeoutError`) as a retryable
  transport error in `IdmModbusClient`. Previously a slow or unresponsive
  controller that timed out bypassed the retry/reconnect loop.
- Make `read_register()` respect the permanently-failed register set, matching
  the behavior of `read_batch()`. This avoids repeated futile network requests
  for registers already known to be unavailable.
- Close the Navigator 10 websocket and session defensively so a failing
  `close()` no longer leaks the websocket reference or session state.
- Correct the `detect_model()` docstring to match the actual probing strategy.

### Changed

- Optimize `read_batch()` grouping: registers are now sorted once by
  `(register_type, address)` and grouped in a single pass, removing the
  previous input/holding split and second sort.

## [0.6.2] - 2026-07-06

### Fixed

- Support older IDM zone modules with up to 8 rooms by allowing
  `get_zone_module_registers()` and `build_register_map()` to generate room 7
  and room 8 registers (issue Xerolux/idm-heatpump-hass#68).
- Recover corrupt enum/UCHAR values returned by some controllers in large batch
  reads by re-reading out-of-range values individually. This fixes room-mode
  registers that appeared as invalid values such as 196 or 255 in Home Assistant
  even though single reads returned the correct values (issue
  Xerolux/idm-heatpump-hass#69).

## [0.6.1] - 2026-07-06

### Added

- Add an LRU cache to `build_register_map()` so repeated map builds for the same
  model or manual configuration are essentially free.
- Add an O(1) address index to `RegisterRegistry` for faster `by_address()`
  lookups.
- Add a unified `_retry_command()` helper in `IdmModbusClient` that handles
  retries, backoff, reconnect, and error-context recording for both reads and
  writes.

### Changed

- Replace the long `if/elif` chains in `IdmModbusClient.decode_value()` and
  `encode_value()` with dispatch tables; decoding/encoding is now faster and
  easier to extend.
- Make `IdmModbusClient.disconnect()` acquire the client lock before closing the
  underlying transport, preventing races with in-flight reads/writes.
- Cache aiohttp WebSocket message-type constants and `aiohttp.ClientError` at
  module import time to avoid repeated conditional imports on every web request.
- Tighten exception handling in Navigator 2.0 login and endpoint probing so only
  expected transport/protocol errors are swallowed.

### Fixed

- Fix the redundant HTTP status check in `IdmNavigator20WebClient._request_text()`
  so `require_ok=False` actually allows non-200 responses (used during login
  fallbacks and endpoint probing).
- Fix Navigator 2.0 login logic so empty/bad responses no longer abort the
  login-path loop prematurely, while successful non-login responses still end
  the loop as expected.
- Remove unused `CYCLIC_REGISTERS` constant from `idm_heatpump.const`.
- Improve Navigator 2.0 login robustness:
  - do not send a possibly stale CSRF token in the login POST itself;
  - send the CSRF token under three common header names
    (`CSRF-Token`, `X-CSRF-Token`, `X-CSRFToken`);
  - automatically re-login once when a data endpoint rejects the CSRF token;
  - tighten login-page detection by looking for a `<form>` with a
    password/PIN input field;
  - add debug logging for every login step and endpoint probe.
- Deduplicate FLOAT32 decoding in `detect_model()` with a new
  `_probe_float_value()` helper.
- Add per-attempt debug/warning logging to the Modbus retry loop.
- Make `mypy` strict clean for the entire test suite.
- Add `tests/test_performance.py` with sanity checks for register-map caching
  and `read_batch()` grouping efficiency.
- Add configurable `max_group_size` parameter to `IdmModbusClient` (default 40)
  so consumers can tune the batch-read chunk size for controllers that return
  inconsistent data in large contiguous reads.
- Add post-batch validation in `_read_group()`: after a successful batch read,
  any register whose decoded value falls outside its declared `enum_options` or
  `min_val`/`max_val` range is automatically re-read individually. This fixes
  corrupt UCHAR values (e.g. zone-module room-mode registers showing 255/196
  instead of 0–4) returned by some IDM controllers during large batch reads
  (issue #69).

### Changed

- Increase `MAX_ROOMS_PER_ZONE` from 6 to 8 so that older IDM zone modules with
  up to 8 rooms per module are supported. `get_zone_module_registers()` and
  `build_register_map()` now accept `room_count`/`rooms_per_zone` values of 1–8
  (issue #68).

## [0.6.0] - 2026-07-05

### Added

- Add optional `pymodbus_retries` parameter to `IdmModbusClient` (default `0`)
  so consumers can control pymodbus-internal retries independently of the
  library's own retry loop.
- Add public `quiet_pymodbus_logging()` helper to mute pymodbus frame-level
  logging (`>>>>> send/recv`, `Cancel send, because not connected!`) that floods
  Home Assistant logs on unstable TCP links.
- Add a real Troubleshooting section to the docs covering connection drops and
  pymodbus log noise.
- Add validation to `build_register_map()` for `circuits`, `zone_modules`, and
  `rooms_per_zone`.
- Add address-overlap and full-map lookup tests for the register definitions.

### Changed

- Disable pymodbus-internal retries by default. The library already implements
  its own retry loop with exponential backoff in `_read_registers` /
  `_write_registers`. Stacking pymodbus's internal retries (previously `3`)
  multiplied the effective attempt count (up to 9 attempts per register) and
  produced noisy "No response received after N retries" log lines on every
  failure. pymodbus now returns failures immediately and the library handles
  retries cleanly.
- Configure `AsyncModbusTcpClient` with explicit `reconnect_delay` (0.5s) and
  `reconnect_delay_max` (10s) for faster, more predictable reconnect behavior.
- `get_register()` and `get_all_registers()` now accept an optional
  `model_info` keyword argument and search the full register map when provided,
  instead of only the small legacy core set.
- `detect_model()` now treats a successful read of cascade register 1147 as
  cascade presence, regardless of the value (0 can mean "present but inactive").
- Cache the register map built from detected model info in `IdmModbusClient`,
  avoiding repeated rebuilds on every write validation.

### Fixed

- Correct heating-circuit register addresses that overlapped when all 7 circuits
  (A-G) were enabled:
  - `hc_X_heating_limit` shifted from 1442+idx to 1443+idx.
  - `hc_X_setpoint_flow_constant` shifted from 1449+idx to 1450+idx.
  - `hc_X_cooling_limit` shifted from 1484+idx to 1485+idx.
  - `hc_X_setpoint_flow_cooling` shifted from 1491+idx to 1492+idx.
  - `hc_X_active_mode` shifted from 1498+idx to 1499+idx.
  - `hc_X_parallel_shift` shifted from 1505+idx to 1506+idx.
  - `humidity_sensor` changed from FLOAT (2 registers) to UCHAR (1 register) at
    address 1392 to avoid overlapping `hc_a_mode` at 1393.
- Fix Navigator 10 web client session leaks when `connect()` or
  `_send_json_and_receive_text()` fails.
- Add `asyncio.Lock` to Navigator 10/2.0 web clients to prevent race conditions
  and request/response interleaving on concurrent connect/read calls.
- Parse Navigator 10 authorization response as JSON instead of fragile string
  matching, so pretty-printed or formatted responses are accepted.
- Treat `aiohttp.ClientError` as a retryable transport error in the Navigator 10
  web client.
- Do not retry `IdmWebAuthenticationError` in the Navigator 10 web client.
- Explicitly handle `WSMsgType.CLOSED` frames in the Navigator 10 web client.
- Treat HTTP 401/403 on Navigator 2.0 login as authentication failures.
- Validate that Navigator 2.0 login returns a non-empty CSRF token and clear it
  on `close()` so a reopened client does not reuse stale credentials.
- URL-encode the Navigator 10 PIN in the WebSocket query string.
- Avoid an unnecessary inter-request sleep after the last Navigator 10 setting
  request.
- Prevent `__aexit__` from masking the original exception if `close()` raises.
- Stop treating Modbus address 1072 (heat-sink flow rate) as a Navigator 10
  indicator during model detection. Some Navigator 2.0 controllers (e.g. IDM
  Terra SWM with software 20.23-245) expose this register and were
  misclassified as Navigator 10. Detection now relies on address 4108
  (power-limit register), which is Navigator-10-only.

## [0.5.1] - 2026-07-05

### Fixed

- Fix `detect_model()` no longer classifies Navigator 2.0 controllers as
  Navigator 10 just because address 1072 (`heat_sink_flow_rate`) responds.
  That address is also present on some Navigator 2.0 devices (e.g. IDM Terra SWM
  with software 20.23-245). Navigator-10 detection now relies on address 4108
  (`power_limit_hp`), which is part of the Navigator-10-only power-limitation
  register block. This closes the root cause behind the first-setup failures
  reported in the Home Assistant integration issue #44.


## [0.5.0] - 2026-07-04

### Added

- Add stable metadata for known local web values via `WEB_VALUE_DESCRIPTIONS`
  and `IdmWebValueDescription`, plus `IdmWebData.get_value()` and
  `IdmWebData.get_numeric()` helpers for consumers.
- Add `RECOMMENDED_WEB_SCAN_INTERVAL` for Home Assistant-style web supplement
  polling defaults.
- Add `detect_model(read_firmware=False)` for consumers that prefer the local
  web software version or want to avoid probing unreliable Modbus register 4120.

### Fixed

- Let injected Navigator 10 web test sessions run without importing `aiohttp`,
  keeping optional dependency behavior easier to verify locally.
- Reconnect the Navigator 10 WebSocket once when a stale or closed connection is
  detected during a web supplement request.

## [0.4.1] - 2026-07-03

### Fixed

- Speed up automatic model and capability detection by using short, single-attempt
  Modbus probes for optional model registers. Normal polling keeps the existing
  robust timeout and retry defaults.
- Stop probing contiguous optional heating-circuit and zone-module slots after
  repeated empty responses, reducing detection time on smaller systems and proxies.
- Retry transport-level `OSError`/timeout failures through the reconnect path instead
  of letting transient socket errors bypass the normal retry handling.
- Reduce the default Navigator 10 web inter-request delay from 0.3s to 0.05s and
  make it configurable through `request_delay`, improving 30s web polling latency
  while keeping gentle pacing available.

## [0.4.0] - 2026-07-03

### Added

- Add an optional read-only local web supplement for Navigator 10 and Navigator 2.0.
  Navigator 10 uses the local WebSocket interface and Navigator 2.0 uses the local
  HTTP interface with CSRF handling.
- Expose web supplement data for values that are missing or incomplete in Modbus,
  including software version, flow rate, hot gas temperature, pressure values,
  board and battery voltage, additional hot-water station values, runtime counters,
  heat quantities, and infosystem notifications.
- Add optional web-client factories that return `None` when no local network PIN is
  configured so consumers can keep Modbus-only operation error-free.

### Changed

- Keep the Modbus `firmware_version` register available but disable it by default,
  because some Navigator 10 firmware builds reject register 4120 while the same
  software version is available through the local web interface.

## [0.3.7] - 2026-07-02

### Fixed

- Exclude Navigator 10-only register blocks, including power limit register 4108, when
  `build_register_map()` receives detected Navigator 2.0, Navigator Pro, or unknown model data.

## [0.3.6] - 2026-07-02

### Fixed

- Reject invalid register data types, register types, scaling multipliers, and value bounds
  when register metadata is created, instead of failing later during device I/O.
- Reject incomplete Modbus responses and ignore malformed capability probes during automatic
  model detection.
- Restore the GitHub bug-report template, which accidentally contained funding configuration.

## [0.3.5] - 2026-06-23

### Added

- Added firmware-version detection to `detect_model()` results.
- Added the `model_name` convenience property with the Navigator 2.0 fallback for
  unknown or not-yet-detected models.

### Changed

- Improved automatic heat-pump model detection coverage.

## [0.3.4] - 2026-06-22

### Fixed

- Fixed package tool configuration for Ruff and mypy.
- Hardened CI and removed dead code around model/register handling.

## [0.3.3] - 2026-06-18

### Fixed

- Fixed model-detection feature handling.

## [0.3.2] - 2026-06

All register definitions were verified line by line against the official iDM
"Montageanleitung MODBUS TCP NAVIGATOR 10" (Stand 18.06.2025).

### Fixed

- **Zone modules: corrected room register stride from 8 to 7.** Room blocks are 7
  registers wide (e.g. zone module 1, room 2 starts at 2009, not 2010). All room
  addresses for rooms 2-6 were previously wrong.
- **`smart_grid_status` moved from address 1006 to address 90** with the correct
  Navigator 10 enum (0=Red, 1=Yellow, 2=Green, 4=Supergreen). Address 1006 is the
  variable input ("Variabler Eingang") and is now exposed as `variable_input`.
- **`battery_soc` (86): changed from `FLOAT` to `INT16`** — the official doc lists it
  as WORD (single register, -1 = unavailable). As FLOAT it read two registers and
  decoded garbage.
- **`internal_message` (1004): changed from `UCHAR` to `UINT16`** — message numbers
  range from 020 to 999 and were corrupted by the one-byte mask.
- **Pump status registers (1074, 1104, 1105, 1106, 1108, 1109) and booster pumps
  (4020, 4021, 4050, 4051): changed from `UINT16` to `INT16`** — these report -1 for
  "off", which previously decoded as 65535 %.
- **`isc_mode` (1874) is read-only again** — the official doc lists it as RO
  (writability was incorrectly introduced in 0.3.0).
- **`ext_demand_groundwater_pump_m15` (1714) / 1715: changed from `UINT16` to `UCHAR`**
  with range 0-100 per the official doc. Renamed `ext_demand_brine_pump_m16` to
  `ext_demand_groundwater_pump_m15_sw_max` — address 1715 controls the groundwater
  pump M15 on SW Max, not the brine pump M16.
- **`heat_source_pump_status` (1106): added missing `%` unit and state_class.**
- **`pyproject.toml`: fixed broken tool configs** — `ruff.target-version` and
  `mypy.python_version` contained the package version ("0.3.1") instead of
  "py312" / "3.12".
- `client.py`: heating-circuit detection now adds the `FEATURE_HEATING_CIRCUITS`
  constant instead of a hard-coded string, and `HEATING_CIRCUIT_LETTERS` is imported
  from `const` instead of being redefined.

### Added

- `pv_target_value` register (address 88, FLOAT, kW) — PV target value for
  Smartfox / Solar-Log.
- `VARIABLE_INPUT_OPTIONS` and `EVU_LOCK_OPTIONS` enums (exported from the package).
- `evu_lock` (1098) now has enum options (0=Locked, 1=Not Locked).
- Write limits per official doc: bivalence points 1120-1123 and cascade bivalence
  points 1226-1231 (-40..40 °C), `system_mode` (0..5), zone-module room modes (0..4).
- PV registers 74-88 are now writable (RW/RO per official doc — a building management
  system writes these values to the heat pump).
- Zone-module room temperature and humidity registers are now writable (RW/RO — RW
  when external/GLT room sensors are used), with documented ranges (15-30 °C / 0-100 %).
- `current_electricity_price` (1048) now has its documented unit (€/MWh).
- Address-accuracy tests for heating circuits, zone modules and PV registers.

### Changed

- `get_zone_module_registers` now accepts at most 6 rooms (matching the official
  register map; rooms beyond 6 would produce undocumented addresses).
- `HP_OPERATING_MODE_OPTIONS`: value 0 renamed from "Off" to "Standby" per official doc.
- `docs/Modbus-Register.md` regenerated as a verified register reference (it previously
  contained unrelated contributing guidelines).

## [0.3.1] - 2026-06-02

### Changed

- Added the first 0.3.x release-flow metadata updates after the package rename.

## [0.3.0] - 2026-06

### Breaking

- PyPI package renamed from `idm-heatpump` to `idm-heatpump-api`. Install with `pip install idm-heatpump-api`. Python import remains `from idm_heatpump import ...`.

### Added

- New `RegisterDef` metadata fields for better Home Assistant integration support:
  - `binary: bool` — mark registers as binary sensors (e.g. compressor status, alarms)
  - `enabled_by_default: bool` — control default entity visibility in HA
  - `state_class: str | None` — HA state class ("measurement", "total", "total_increasing")
  - `icon: str | None` — default icon for HA entities
  - `write_only: bool` — mark write-only registers (e.g. error_acknowledge)
  - `exclude_from_write: set[int] | None` — exclude enum values from being written (e.g. 255)
- 8 registers now marked as `binary=True`: `hp_sum_alarm`, `compressor_status_1-4`, `heating_demand`, `cooling_demand`, `dhw_demand`
- `isc_mode` (address 1874) is now writable with `exclude_from_write={255}`
- `exclude_from_write={255}` added to all heating circuit mode registers (`hc_X_mode`)
- Funding badges and support section in README

### Fixed

- `battery_soc` (address 86): changed from `UINT16` to `FLOAT` to match actual device encoding
- `firmware_version` (address 4120): changed from `UINT16` to `FLOAT` (all surrounding registers are FLOAT)
- `error_acknowledge` (address 1999): now correctly marked as `write_only=True` — read attempts will raise instead of failing silently
- `read_register()` and `read_batch()` now properly skip write-only registers
- `write_register()` now validates `exclude_from_write` values before sending to device
- Removed unused `RegisterType` import from `registers.py`

## [0.2.2] - 2026-05

### Changed

- Historical release without a dedicated changelog entry before changelog
  continuity checks were added.

## [0.2.1] - 2026-05

### Fixes

- Added support for value 255 ("Not configured / Unavailable") in `ISC_MODE_OPTIONS`, `ACTIVE_HC_MODE_OPTIONS`, and `CIRCUIT_MODE_OPTIONS`.
- Added `firmware_version` register (address 4120) to the default register map.
- Improved logging for `firmware_version`: now logs at debug level instead of warning when it permanently fails (common on some Navigator 10 firmwares).
- Minor improvements for better compatibility with real Navigator 10 devices.

## [0.2.0] - 2026-05

### Breaking / Important

- Restructured package for clean PyPI distribution (`import idm_heatpump`).
- The library is now the shared Modbus/register core for the Home Assistant custom integration (migration Option B).

### Features

- Full Navigator 10 support (heat sink flow rate 1072, boosters, power limitation, etc.).
- Improved model detection for Navigator 10.

### Packaging

- Added proper release workflow for PyPI (modeled after violet-poolController-api).
- Clean top-level package layout.
