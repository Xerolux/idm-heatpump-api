# IDM Register Map Invariants

This document records the protocol facts and engineering rules that must be
preserved when maintaining the IDM Modbus implementation. It exists because a
previous attempt to normalize overlapping address ranges changed official
addresses and datatypes, causing corrupt humidity and heating-circuit values.

## Source hierarchy

Use evidence in this order:

1. Official IDM Modbus documentation for the exact Navigator generation and
   firmware family.
2. An anonymized raw hardware capture showing the exact function code, start
   address, count, returned words, and independently verified device value.
3. Existing tested implementation behavior.
4. Community reports and third-party templates as leads only.

Do not infer a register change solely from address patterns, apparent range
overlaps, or third-party configuration screenshots.

## Reviewed primary documents

The following official IDM documents were compared during the issue-90 audit:

- `ma_de_812049_modbus-tcp_navigator-1.0-und-1.7.pdf`, register table dated
  2016-06-13, for Navigator 1.0/1.7.
- `Installation Modbus TCP Navigator`, register table dated 2020-03-10,
  Navigator 2.0 software 20.15-0.
- `Modbus TCP Navigator 2.0`, register table dated 2022-04-20, Navigator 2.0
  software 20.21-101.
- `docs/New/Modbus_TCP_NAVIGATOR_10.pdf`, Navigator 10 documentation dated
  2025-06-18.

The 2020, 2022, and 2025 tables consistently document the affected Navigator
2.0/10 addresses. The older Navigator 1.x table is a different map and must
remain isolated.

## Navigator 2.0/10 confirmed definitions

These values are stable across the reviewed official tables:

| Data point | Address | Datatype |
| --- | ---: | --- |
| Humidity sensor B31 | 1392 | FLOAT |
| Heating-circuit A configured mode | 1393 | UCHAR |
| Heating limit A | 1442 | UCHAR |
| Constant flow setpoint A | 1449 | UCHAR |
| Cooling limit A | 1484 | UCHAR |
| Cooling flow setpoint A | 1491 | UCHAR |
| Active heating-circuit mode A | 1498 | UCHAR |
| Parallel shift A | 1505 | UCHAR |

Circuits B-G follow the official per-circuit offsets. Do not add one to these
base addresses to manufacture a flat, non-overlapping map.

## Float encoding

IDM documents `FLOAT` as an IEEE-754 32-bit value transferred as two consecutive
16-bit Modbus registers:

1. `Reg_L` — bits 15..0
2. `Reg_H` — bits 31..16

There is no percentage scaling for humidity address 1392. Decode the two words
as a float first, then validate the physical 0-100 %RH range.

Reading address 1392 as `UCHAR` exposes only the low byte and produces apparently
random values from 0 to 255. Rejecting values above 100 after that wrong decode
only makes the entity unavailable; it does not fix the protocol error.

## Documented logical overlaps

The official tables contain logical data points whose address ranges overlap at
block boundaries. Relevant examples in the full A-G map are:

- humidity `1392 FLOAT` and heating-circuit A mode `1393 UCHAR`;
- heating curve G `1441 FLOAT` and heating limit A `1442 UCHAR`;
- cooling eco setpoint G `1483 FLOAT` and cooling limit A `1484 UCHAR`.

Treat each overlapping logical data point as a separate exact request. The
batching condition is strict adjacency without overlap:

```text
next.address == previous.address + previous.size
```

If `next.address` is lower than the expected next address, close the current
batch and begin another request. Never alter the register definition to satisfy
the batching algorithm.

## Function codes and request shape

The official documents distinguish read-only input values, read/write holding
values, and coils. Third-party working configurations also show that some IDM
values require a particular read function. Consequently:

- function code, start address, and count are part of a register's protocol
  identity;
- do not assume every readable value is interchangeable between FC03 and FC04;
- do not change function-code metadata from a community report alone;
- capture exact hardware requests before introducing firmware- or model-specific
  function-code overrides.

The `modbus_iDM_All_2025-12-21.json` audit was useful corroboration for official
heating-circuit addresses and mixed FC03/FC04 usage, but it contains no humidity
1392 entry and is therefore not primary proof for that datatype.

On one controller the two read codes are interchangeable for reading: a
read-only sweep of a Navigator 10 on 2026-12-23 — first the first word of each
of the 169 registers of the detected map, later every word in register-aligned
blocks, 255 words in 61 blocks — returned equal words over FC03 and FC04 for
every implemented register, live values included when both codes were read back
to back; only 4120 was rejected on both. That describes what this controller
answers and is no licence to change a register's declared type: a Navigator 1.x
report (idm-heatpump-hass#838) reads 4122 as a holding register on a unit
without the PV block, where the input-register read is rejected (see below),
so the declared function code, start address and count stay part of a
register's identity. Details in the last section of this document.

A read request must start at the first word of a register. On the same
controller a one-word read beginning at the second word of a two-word register
is rejected with exception 2 on all 17 registers tried, although the word is
returned inside a block that starts at the register's first word; the count may
end anywhere. The consequence is already this library's shape: batches group
whole registers and the fallback reads single registers, never word ranges. A
split inside a register would report a word that exists as missing.

## Navigator 1.0/1.7 isolation

Navigator 1.0/1.7 uses a distinct map:

- TCP port 502;
- FC04 read-only input block beginning at address 1000;
- humidity sensor at `1046 FLOAT`;
- FC03/06 holding-register block beginning at address 2000;
- FC01/05 coil block beginning at address 3000;
- IEEE-754 floats use the same low-word-first ordering.

Navigator 1.0/1.7 is supported as the separate
`Navigator 1.7` model with the complete official RW holding block
(2000-2152, every register writable and EEPROM-sensitive), plus a post-2016
PV supplement (writable 74/76/78/82) that joins the map only when the probe at
address 74 responded, and the read-only power measurement at 4122, which is
probed on its own (see below). Its FC04 input blocks (FLOAT values
1000-1088, status words 1500-1524) and its FC03/06 holding block come from
the official `ma_de_812049` Rev.1 register table (2016-06-13); the data
points differ from the shared 2.0/10/Pro table address by address (for
example 1002 is the heat-pump flow temperature there, not the averaged
outdoor temperature), so no definition may be shared with the other
families — except the holding block's per-circuit parameters, which reuse
the shared family's register names because the official ranges are
identical (the 2.0/10/Pro holding block is the direct successor of the 1.x
table). The holding modes' enum tables stay separate because their value
sets differ from the shared family's enums. The FC01/05 coil block (3000
Störung quittieren, 3003 Anforderung Vorrangladung) is mapped since 2.5.0 as
write-only `RegisterType.COIL` commands with `DataType.BOOL`; writing them
requires a transport implementing `IdmCoilTransportExtension`. The
Anforderung Heizen/Kühlen coils (3001/3002) are momentary command bits, not
status signals - the controller executes the request the moment the bit is
set and the bit falls back to 0 (idm-heatpump-hass issue #319, verified on
real 1.7 hardware) - so they are not mapped at all: the read-only
`demand_heating_17` and `demand_cooling_17` registers that 2.5.0 had derived
from them were removed in 2.13.0, and requesting heating or cooling is what
the operating-mode holding registers are for. `c3000` reuses the shared
family's `error_acknowledge` name because the acknowledge action is
identical on both families; `c3003` carries the `_17` suffix
(`demand_dhw_17`) because the shared family's identically named registers at
1710-1713 are writable GLT demand *inputs*. `c3003` is documented read/write
(Vorrangladung anfordern) and is a write-only command since 2.13.0 that is
written exactly once per request: nothing may write 0 to a running demand
until a hardware capture confirms what that does. Every 1.7 register outside
the holding block, the coil block and the PV supplement is `writable=False`,
and `detect_model` classifies the family through its Illegal-Data-Address
signature (core block responds, shared-family addresses rejected) before the
circuit-based classification, because the shared active-mode probes
(1498-1504) overlap the 1.x status block (1500-1524). Never merge its
addresses into the existing Navigator 2.0/10/Pro map.

### Power measurement 4122 without the PV block (2026-12-23)

A Navigator with firmware N1.7Z72 serves the FLOAT at 4122 although it rejects
the PV block at 74, and only as a holding register: `FC03 4122/count=2` returns
the power draw in kW, `FC04 4122/count=2` is rejected with Illegal Data Address
(exception code 2, idm-heatpump-hass#838). Readings on that unit were 0.0 kW in
standby and 1.6 to 2.6 kW over six compressor runs, with 8.1 to 9.9 kW thermal
output at 1072 (first five minutes of each run left out).
`thermal_power_hp_flow` (1068) stayed at 0.0 kW throughout. All values were
taken through a Modbus proxy. The unit's owner reports that 4122 matched the grid meter
to within about 10%. Detection therefore probes 4122 independently of `has_pv`,
with FC04 first and FC03 second, and stores the result in
`IdmModelInfo.power_meter_register_type`. A positive value decides; a zero from
FC04 does not end the search, because it can be an idle unit or an unsupported
read. If both function codes answer zero, a unit with the PV block keeps the
documented FC04 and a unit without it uses FC03. The register stays read-only
in every case. Both reads go through `probe_register` (which takes the
function code as `register_type` since this change), so only a rejected
address means "not available": an answer for the whole endpoint — busy, a
gateway code, a transport failure — fails the detection as it does for every
other probe, instead of returning a confident result without the measurement.
`probe_register` had no `register_type` before; the keyword is optional and
changes nothing for existing callers.

## Documented value semantics: valve 1110 and heat-source fault 1680 (2026-10-29)

A systematic comparison of every official Navigator 10 value list against the
library's enum tables (the audit that followed the Holiday gap) found two
status words the official table labels explicitly but the library modelled as
raw numbers. The heating-circuit changeover valve at FC04 address 1110 gains
the documented enum (0 = Heating, 1 = Cooling); the heat-source circuit fault
at address 1680 becomes `binary=True` with `BinaryRegisterMetadata` pinning
the documented inverted polarity (0 = fault, 1 = no fault) so consumers render
a problem state instead of a bare number. Unmapped read values keep the
established not-in-enum rejection; Navigator 1.7's separate map is untouched.

The neighbouring status words 1111-1116 and 1681-1683 document only a `0 1`
range without value labels. Their polarity is deliberately NOT inferred from
the two labelled neighbours; they stay raw until a field capture (see the
idm-heatpump-hass field-data collection, issue #594) confirms it.

### Valve sentinel: 1110 answers 0xFFFF when not configured (2026-10-31)

The first field reports against the 2.16.0 enum show plants without the
heating/cooling function answering `65535` (0xFFFF) at FC04 address 1110 —
the UINT16 "not configured" sentinel, exactly like `variable_input`'s
documented 0-3 enum answers `255`. The read validation compares against the
explicit `sentinel_values` only, so the value was rejected as not_in_enum
and the entity dropped out of every update. The register now declares
`sentinel_values=(65535,)`: the sentinel passes validation, consumers keep
classifying it as unused through `effective_sentinel_values`, and genuine
out-of-table states (e.g. `2`) stay rejected. Navigator 1.7's map is
untouched; the raw 0/1 neighbours keep no sentinel until evidence arrives.

### Smart Grid status: 90 answers 255 under the utility lock program (2026-12-28)

idm-heatpump-hass#894 reports a Navigator 10 (firmware
`T_NAV10_20.24-2612-g4a01f6db0`) answering `255` at FC04 address 90 for as
long as the utility lock program EVU002 is enabled, with and without lock
windows; the validated poll rejected the value as not_in_enum and dropped the
register from every update. The official table documents only the four
traffic-light states (0 Red, 1 Yellow, 2 Green, 4 Supergreen), and iDM's
technical guide 812184 (section 3.1) derives that traffic light from two
digital inputs, an active utility lock included, which would read Red (0).
`255` is therefore the UCHAR "unavailable data" sentinel the capture below
recorded for 1006, 4001 and 1147, not a fifth state; the lock itself is
reported by register 1098 (`evu_lock`). The register now declares
`sentinel_values=(255,)`: the sentinel passes validation, consumers classify
it as unused through `effective_sentinel_values`, and every other
undocumented value (3, 5, 254) stays rejected. Navigator 1.7's word at 1523
keeps its 0..3 range.

## Write safety

### Shared-family system mode: Holiday (2026-10-24)

The shared-family `system_mode` at FC04 address 1005/count 1 remains UCHAR,
with FC16 writes and EEPROM protection. The enum includes Holiday at value 3:
idm-heatpump-hass#596 reports the controller displaying Holiday while the
individual validated read returns 3. This agrees with the existing September
2026 Navigator 10 `home/save` capture (`NAVIGATOR10_SYSTEM_MODE_HOLIDAY = 3`)
and Home Assistant's existing mode mapping. Adding the missing enum member
changes neither wire encoding nor request shape. Navigator 1.7's FC03 address
2000 is a separate enum; its value 3 continues to mean a one-time DHW charge.

Official IDM documentation warns that selected RW values are written to EEPROM
when changed, with a documented maximum of 300,000 writes per register. Keep
EEPROM-sensitive writes guarded and never turn them into periodic writes.
Values documented as cyclic inputs are a different class and must retain their
required refresh/TTL behavior.

Community reports corroborate that firmware revisions can add holding registers
and that write behavior can differ between installations. Those reports are
useful for identifying test targets, not for bypassing official write-safety
metadata.

## Community corroboration

- https://forum.iobroker.net/topic/22497/idm-luftw%C3%A4rmepumpe-per-modbus-anbinden-klappt-nicht-tipps
  documents real-world setup, firmware-dependent registers, EEPROM concerns,
  and intermittent connection behavior.
- https://forum.iobroker.net/topic/78083/idm-w%C3%A4rmepumpe-per-modbus-schreiben-und-lesen
  documents a Navigator 2.0 room-control setup and the difference between
  polling and explicit write impulses.

Community material is non-authoritative. Do not copy credentials, local IPs,
PINs, or private device identifiers into tests or documentation.

## Required verification for future changes

Every register-map change must verify:

- exact address, datatype, size, unit, access mode, and sentinel behavior;
- Navigator family and relevant firmware;
- exact Modbus function code, start address, and count when hardware evidence is
  available;
- grouping behavior for adjacent, gapped, and overlapping ranges;
- decoded physical value before applying range validation;
- schema snapshot and Home Assistant entity compatibility;
- EEPROM and cyclic-write safety.

Tests must model request-sensitive overlapping values where one exact request
can return a float and another overlapping request can return a different
logical UCHAR value.

## Write safety: declared sentinel of a writable input (2026-12-20)

The July 2026 capture below shows the controller answering `-1.0` at 1650
(heating-circuit A external room temperature) and 1692 (external humidity)
when no value is supplied; valid values for both inputs start above that
sentinel, which the register map declares as `sentinel_values`. Returning
such an input to "no value" therefore means writing the sentinel, which is
what idm-heatpump-hass does when every source of a forwarded room
temperature is unavailable. The range check refused that write as it refuses
any out-of-range value, on every forwarding interval since that feature
existed.

`simulate_write()` and `write_register()` accept `allow_sentinel=True` for
exactly this case: the register's own declared `sentinel_values` pass the
range and enum checks, and nothing else is relaxed. The datatype default
behind `effective_sentinel_values` is a read-side classification and never
becomes writable this way; `exclude_from_write` and the EEPROM write pacing
still apply.

One guarded write was observed on a Navigator 10 (firmware
`T_NAV10_20.24-2614-g9d3f130d0`) on 2026-12-20 at 09:04 UTC: `-1.0` written
with FC16 to 1650, an input that already answered `-1.0`, was accepted without
a Modbus exception (53 ms). The readback stayed `-1.0`, and the circuit's room
temperature and flow setpoint did not change. Read-only on the same
controller, an unused external room temperature answers `-1.0` while that
circuit's room temperature reads 19.73 °C, so the controller does not use the
sentinel as a temperature there. Not observed: a circuit that uses the GLT
room temperature being handed the sentinel while it holds a stale value.

## Navigator 10 unavailable-sentinel capture (2026-07-10)

A read-only hardware capture from a Navigator 10 controller verified the
following unavailable values through FC04 individual reads. The controller
returned the same raw words when the addresses were included in the API's
normal adjacent, non-overlapping batches.

| Data point | Address/count | Raw words | Decoded sentinel |
| --- | --- | --- | ---: |
| Variable input | 1006/1 | `FFFF` | `255` |
| Heating-circuit A external room temperature | 1650/2 | `0000 BF80` | `-1.0` |
| External humidity | 1692/2 | `0000 BF80` | `-1.0` |
| External groundwater pump demand M15 | 1714/1 | `FFFE` | `254` |
| External groundwater pump demand M15 SW Max | 1715/1 | `FFFE` | `254` |
| Battery state of charge | 86/1 | `FFFF` | `-1` |
| Booster fault | 4001/1 | `FFFF` | `255` |
| Humidity sensor B31 | 1392/2 | `0000 BF80` | `-1.0` |
| Cascade available for heating | 1147/1 | `FFFF` | `255` |

Twenty repeated comparisons of the initially reported five registers produced
100 identical batch/individual pairs. A broader pass covered 170 register
definitions in 45 API groups plus 144 repeated comparisons of constrained
single-word values; no raw batch/individual mismatch was observed. These
sentinels therefore represent unavailable data, not corrupt batch responses.
The cascade capability probe additionally uses the verified `255` sentinel to
avoid enabling and polling the optional cascade block on controllers that
answer address 1147 but do not implement cascade operation. A decoded value of
`0` remains a valid indication that cascade support exists but is currently
inactive.

## Navigator 10 session: PV block, function codes and register 76 (2026-12-23)

Against the maintainer's Navigator 10 (AERO ALM 6-15, heating circuits A and D,
Solar and ISC, no cascade): read-only, except for the write test on register 76
at the end, which the plant's owner authorised.

| Check | Result |
| --- | --- |
| Model detection | Navigator 10 with the PV, Solar and ISC capabilities and no cascade; the firmware was not read because 4120 is rejected |
| PV block | 74, 76, 78, 82, 84, 86 and 88 answer; 80–81 answer `0000 BF80` (`-1.0`); 87 is rejected with exception 2 |
| Function codes | First the first word of each of the 169 registers of the detected map: 168 answer FC04 and FC03 with equal words, 4120 is rejected on both, and no register answers one code only. Later every word in register-aligned blocks: 255 words in 61 blocks, equal under both codes in every block |
| Start address | A one-word read beginning at the second word of a two-word register is rejected with exception 2 on all 17 registers tried (74, 76, 82, 1000, 1030, 1052, 1060, 1066, 1356, 1748, 1762, 1790, 1792, 4122, 4124, 4126, 4128); a read beginning at the register's first word is answered with 1, 2, 3 and 4 words, an end inside the next register included |
| Live values | 13 addresses differed between the two consecutive sweeps and matched when both codes were read back to back (6 of 6 rounds, 5 of 6 for 1050 `hp_flow_temp`) |
| Values during the session | 74 `0.000`, 76 `0.000` (twelve samples), 78 `0.010`–`0.020`, 82 `2.91`–`3.16` kW, 84 `0.000`, 86 `24`, 88 `0.000`, 1762 `-1.0`, 1792 `-1.0`, 4128 `42160` kWh |
| Power registers | 4122 and 4124 returned the same value in every sample; one sample after a compressor start 1790 equalled 4126; 4126 read negative from that start to the end of the minute (`-6.75` to `-2.54` kW) |
| Address 1072 | `0000` as one word and `0000 BF80` as a FLOAT — the heat-sink flow rate of a plant without a plate heat exchanger, where the 1.x map carries `thermal_power_total` |
| Write test on 76 | Authorised by the owner; at night in heating mode without PV surplus, FC16 with `CCCD 3DCC` (`0.10`) and `CCCD 3E4C` (`0.20`) for 105 s and, later, again for 84 s, then `0000 0000`. Accepted without an exception and returned exactly; nobody else wrote the register, and the controller did not clear it within 105 s. Every word of every register was captured in six snapshots: of 256 words 216 identical throughout, 19 moving already before the write, 16 changed only during the hold (76–77 themselves, the forwarded 78 and 82, temperatures and the power draw at 1.84–1.87 kW), 3 live values different only afterwards, 4120–4121 rejected. `pv_surplus` 74, `pv_target_value` 88, `smart_grid_status`, `internal_message`, `hp_operating_mode` and `energy_electric_heater` 1762 (`-1.0`) unchanged. Read back as `0000 0000` after the restore and again 2.5 minutes later |

The session shows that these registers exist, how the controller answers them
and that a value in 76 without surplus moves nothing this map exposes. It does
not show what the display makes of 76 or what happens under real surplus or near
a heating-element stage; iDM documents a use only for the Fronius Ohmpilot
priority (idm-heatpump-hass#839).
