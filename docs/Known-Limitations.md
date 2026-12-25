# Known Limitations

This page documents the boundaries of `idm-heatpump-api` so consumers know what
is intentionally unsupported and where to be careful.

## Protocol boundaries

Navigator 1.0/1.7 uses a dedicated map. It supports FC04 inputs, EEPROM-sensitive holding registers and momentary commands for error acknowledgement and priority charging. PV registers appear only when the controller responds to the PV probe. See [Supported Devices](Supported-Devices).

Both local web clients support clock setting through `set_datetime()`. Navigator 10 also supports selected system, heating circuit, hot water and notification commands. Check the controller state after an uncertain write outcome before sending another command. See [Client Methods](Services).

## Documented logical range overlaps

The official Navigator 2.0/10 map contains documented logical range overlaps at
block boundaries (for example, humidity at `1392/count=2` and heating-circuit A
mode at `1393/count=1`). The library reads each overlapping data point using
its exact documented start address and size, and never shifts an official
address merely to eliminate a logical range overlap. See
[Register-Map Invariants](Register-Map-Invariants) for the full rules.

There is **no no-overlap invariant** — by design.

## EEPROM-sensitive registers

`EEPROM_SENSITIVE_ADDRESSES` contains 88 addresses that are persisted to
EEPROM on write and therefore have a limited number of write cycles. The
library throttles writes to these addresses; consumers should write them
sparingly and never in a tight loop.

The throttle also holds under concurrency: a validated write reserves its
register until it has finished, so a second request for the same register
arriving meanwhile is refused with a `ValueError` instead of being written
too. A write that fails or is cancelled does not start the cooldown.

## Cyclic GLT writes

The GLT demand temperature registers (`1696` / `1698`) must be re-written
cyclically (every 10 minutes) to stay active. Successful writes refresh an
in-memory heartbeat deadline. Consumers can inspect the state:

```python
client.get_active_cyclic_writes()  # name -> deadline monotonic timestamp
client.get_expired_cyclic_writes()  # names whose deadline has passed
client.reset_cyclic_write_state()  # clear on shutdown/reload
```

## Write safety

Writes are safety-sensitive. The library validates datatype, enum options,
min/max bounds, finiteness, and integer-vs-fractional values before sending,
and preserves EEPROM guards, cyclic-write rules, exact function codes, and
documented sentinels. The `allow_custom_register=True` escape hatch bypasses
**only** detected-model map membership; all other validation remains active.
Expose it only behind an explicit advanced-user risk acknowledgement.

A declared sentinel lies outside the valid range of its register (the
external room temperature answers `-1.0` when nothing is supplied, valid
values start at 15 °C), so the range check refuses it by default.
`allow_sentinel=True` on `simulate_write()` and `write_register()` admits the
register's own declared `sentinel_values`; nothing else is relaxed. Use it
only for a deliberate "back to no value" write on a writable input.

## Model detection depends on raw captures

Auto-detection probes capability registers to determine the model, active
heating circuits, zone modules, solar, ISC, PV, and cascade. Status:

- **Navigator 10** (NAV10_20.23+): maintainer-confirmed.
- **Navigator 2.0 / Pro:** expected to work, but need broader raw detection
  captures and complete diagnostics. Detection may be incomplete on older or
  unusual firmware. Provide diagnostics via `get_diagnostics()` when reporting
  issues.

## Web supplement requires a PIN

The local web supplement requires a configured local network PIN. Without a
PIN, the factory helpers return `None` and only Modbus operation continues:

```python
from idm_heatpump import web_pin_configured, create_optional_navigator10_web_client

web_pin_configured(None)  # False
create_optional_navigator10_web_client(h, None)  # returns None
```

## Local web transport is device-specific

- **Navigator 10** uses a local WebSocket on port `61220`.
- **Navigator 2.0** uses local HTTP with CSRF token handling.

These are reverse-engineered boundaries, not a published API. See
[Navigator Protocol Analysis](Navigator-Protocol-Analysis) for the validated
transport boundary and explicitly unsupported areas.

## Sentinel handling

Context-specific unavailable values are decoded using the documented datatype
and then interpreted as unavailable — they are never clamped or discarded at
the raw-byte level to hide a datatype/address error. See [Data Polling](Data-Update)
for how sentinels interact with batch validation.

One "unavailable" answer is not covered by any declared sentinel: a
temperature input whose sensor is not wired answers with uninitialized
controller memory. A Navigator 2.0 heating circuit without an iDM room sensor
reports about -327 °C on register 1364 (observed -327.33 °C and -327.22 °C;
idm-heatpump-hass issues #504 and #668) — a finite value that the official
tables do not bound, so range validation cannot catch it either.
`is_uninitialized_temperature()` classifies readings at or below
`UNINITIALIZED_TEMPERATURE_C` (-300 °C) as that memory garbage. Decoding is
unchanged: the value still flows through, and consumers decide what to
publish — the same contract as the declared sentinel sets.

## No implied affiliation

This project is an unofficial community project and is not affiliated with,
endorsed by, or connected to IDM Energiesysteme GmbH. All trademarks belong to
their respective owners.


## Diagnostic donations reviewed on 9 November 2026

Navigator 10 replies can explicitly report a circuit as unavailable using a
note-only `heatingcircuitDetail`. The parser distinguishes this confirmed shape
with `IdmWebHeatingCircuitUnavailableError` (a subclass of `IdmWebResponseError`);
unknown notes and malformed replies remain protocol errors. The request reader
rejects a note naming a different circuit. Consumers can skip the unavailable
circuit without inventing a value or discarding other successful circuit reads.
Synthetic regression fixtures reproduce the shape, not donated measurements.
Numeric setting parameters remain distinct from HTML setting sections.

Open evidence work: a donation declared as NAVIGATOR Pro contains additional
readable FC03/FC04 address pairs but no authenticated web data. Readability alone
does not establish register meaning or prove the physical controller identity.
Do not add or alter mappings from these words alone. Web login rejection remains
ambiguous between rejected credentials and an unsupported authentication flow;
the capture tool needs sanitized per-attempt diagnostics and a browser-login
comparison. No new #577-referenced evidence settles its remaining parser or
packed-register questions. Community firmware sightings remain channel-specific;
`NAV10_` and `T_NAV10_` must not be mixed.


## Settings tree verified on 18 December 2026

A strictly read-only session on one Navigator 10 (jsonVersion 11, userlevel 0)
listed the end-user settings tree with `setting/overview`, starting at the
root `-1` where the shipped frontend starts: 21 pages, none level-gated at this
level. The hot-water setpoint (`N2_HOT_WATER_DESIRED_TEMP`, parameter `FW030`)
sits on the fresh-water-station page `N2_HWS_3` below `N2_DHW_HEATING`. Its
numeric ID is specific to that plant, which is why the client now locates the
item by name. `IdmWebSettingUnavailableError` carries the three error notes
the controller answers an unknown, non-parameter or level-gated item with;
any other shape remains `IdmWebResponseError`.

The same tree lists the storage-tank charging temperatures below
`N2_HOTWATER_CHARGE`: `N2_HOTWATER_MIN_TEMP` (`FW027`, 30..50 °C) and
`N2_HOTWATER_MAX_TEMP` (`FW028`, 46..67 °C). Their ranges equal those of the
Modbus registers 1033 and 1034. That mapping is an inference from the ranges,
not a statement of an iDM document, and no write to either parameter is
wrapped.

The listing of `N2_NETWORK_SETTINGS` shows the local network code — the web
PIN — as the display value of `N2_NETWORK_LOCAL_CODE`. Parsed settings items
therefore carry no values at all; only `read_setting_overview(include_raw=True)`
returns that frame, and it needs the care a PIN deserves.

Open questions: whether a plant without a fresh-water station lists
`N2_HOT_WATER_DESIRED_TEMP` at all (idm-heatpump-hass issue #804; the affected
installation has not provided a capture yet) and how higher-level menus vary by firmware.
The separate [supervised inspection](API-Contract#one-shot-local-inspection) saw
level 2 on one AERO ALM 6–15. The default client never requests elevation.
An API acknowledgement can remove message 20005 while access remains elevated.
Closing the socket also left access active. Verify sign-out locally.

## Hot water station versus storage tank (controller dictionary, December 2026)

The controller serves its interface dictionary as
`assets/translations/<language>.json`. Read from the live Navigator 10, it
settles what the settings tree means: `N2_HWS_3` is "Warmwasserstation 3.0",
`N2D_HOT_WATER_DESIRED_TEMP` defines the tapping setpoint "for hot water
tapping in systems with an iDM hot water station", and `N2D_HOT_WATER_STATION`
describes the installer-level parameter that selects "Yes" (station 2.0, its
pump, flow switch and sensor wired to the central unit), "WW-Station 3.0" (CAN
bus) or "Cascade", and "remains on No" for applications without a station.
`N2D_HOTWATER_MAX_TEMP` is the switch-off temperature in the storage tank.

What this means for values: the sensor pages list the station's flow (B108),
flow switch (B1) and pump (M22) rows whether or not a station is installed,
and on the station plant used for verification an idle station reads 0.0 l/min,
switch off, output off. No value tells a station at rest from a missing one.
The end-user settings tree does: the station plant lists the page entry
`N2_HWS_3` and the setpoint item. `read_settings_tree()` exposes the tree,
and `NAVIGATOR10_HOT_WATER_STATION_NAME_PREFIX` names the page family.

Not verified: the tree of a plant without a station. That it lists neither
the page entry nor the setpoint item is the expectation the consumer relies
on (idm-heatpump-hass issue #809); a capture from such a plant is pending.
Whether its information page still lists `N2_HWS_INFO` is unknown, and so is
the tree of a station-2.0 plant. The parameter that would settle it,
`N2_HOT_WATER_STATION`, is installer-level and not readable with the web PIN.
