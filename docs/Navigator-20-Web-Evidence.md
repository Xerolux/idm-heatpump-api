# Navigator 2.0 local HTTP field evidence

The December 2026 capture from Navigator 2.0 firmware
`20.24-311-gfbf39bd77` confirmed these read-only JSON paths on
`/data/heatpump.php`.

| Path | Parameter | Meaning |
| --- | --- | --- |
| `freshwater.temperatures.boost.value` | `FW048` | Domestic hot water boost target in °C |
| `hk[].temperatures.cool.normal.value` for `hk == "A"` | `HKA50` | Normal cooling target in °C |
| `hk[].temperatures.cool.eco.value` for `hk == "A"` | `HKA51` | Eco cooling target in °C |

The capture establishes the displayed configurations. Boost activation and
HTTP writes need separate verification. The tests use synthetic values and
contain no data from the donated archive.

## Open observations

- The quick-info block reports humidity and numeric modes. A stable circuit
  identifier, the distinction between mode fields, and the enum mapping still
  need evidence. Array order and editable room names are insufficient.
- The meaning of `mod_bv` entries and the mapping of diagnostic table rows
  need independent confirmation.
- Cooling targets for circuits B–G need their own confirmed HTTP responses.
