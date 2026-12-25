# IDM Heatpump API – Python Modbus TCP Library for IDM Navigator

[![PyPI version](https://img.shields.io/pypi/v/idm-heatpump-api.svg?style=for-the-badge)](https://pypi.org/project/idm-heatpump-api/)
[![PyPI downloads](https://img.shields.io/pypi/dm/idm-heatpump-api.svg?style=for-the-badge)](https://pypistats.org/packages/idm-heatpump-api)
[![Python versions](https://img.shields.io/pypi/pyversions/idm-heatpump-api.svg?style=for-the-badge)](https://pypi.org/project/idm-heatpump-api/)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue?style=for-the-badge)](LICENSE)

[![GitHub Sponsors](https://img.shields.io/github/sponsors/xerolux?logo=github&style=for-the-badge&color=blue)](https://github.com/sponsors/xerolux)
[![Ko-Fi](https://img.shields.io/badge/Ko--fi-xerolux-blue?logo=ko-fi&style=for-the-badge)](https://ko-fi.com/xerolux)
[![Buy Me A Coffee](https://img.shields.io/badge/Buy%20Me%20A%20Coffee-xerolux-yellow?logo=buy-me-a-coffee&style=for-the-badge)](https://www.buymeacoffee.com/xerolux)
[![PayPal](https://img.shields.io/badge/PayPal-xerolux-blue?logo=paypal&style=for-the-badge)](https://paypal.me/xerolux)
[![Tesla Referral](https://img.shields.io/badge/Tesla-Referral-red?style=for-the-badge&logo=tesla)](https://ts.la/sebastian564489)

An asynchronous Python library for communicating with **IDM Navigator heat pumps** (Navigator 1.0/1.7, 2.0, 10 and Pro) over Modbus TCP.

This library is primarily designed to power the unofficial [IDM Heatpump Home Assistant custom integration](https://github.com/Xerolux/idm-heatpump-hass), but it can be used independently for any Python project that needs to monitor or control an IDM heat pump.

> **Documentation:**
> - GitHub Pages: https://xerolux.github.io/idm-heatpump-api/
> - FAQ: https://xerolux.github.io/idm-heatpump-api/faq.html
> - GitHub Wiki: https://github.com/Xerolux/idm-heatpump-api/wiki
> - PyPI: https://pypi.org/project/idm-heatpump-api/
> - API contract: [docs/API-Contract.md](docs/API-Contract.md)
> - Register-map invariants: [docs/Register-Map-Invariants.md](docs/Register-Map-Invariants.md)
>
> The `docs/` directory is the single source of truth and is used for both GitHub Pages and Wiki sync.


[One-shot Navigator 10 inspection](docs/API-Contract.md#one-shot-local-inspection) checks the current session with the local network PIN. Authorized operators can use `python -m idm_heatpump.inspect_session <private-IPv4> --technician` to enter both codes privately and read selected settings. **Manual sign-out on the controller is required**, even after an error. Access can extend to other clients.

## IDM Navigator API FAQ

### Can I connect an IDM heat pump to Python?
Yes. Install the package with the `pymodbus` extra and use `IdmModbusClient` to communicate with the local IDM Navigator controller over Modbus TCP.

### Does this work with Home Assistant?
Yes. The library is the device-logic layer used by the [IDM Heatpump Home Assistant integration](https://github.com/Xerolux/idm-heatpump-hass). It can also be used in another Python-based home-automation project.

### Which IDM Navigator models are supported?
Navigator 1.0/1.7 uses a dedicated Modbus map. Navigator 2.0, 10 and Pro share a map with model-specific features. Detect the controller before building the map.

### Is an IDM cloud account required?
No. Communication takes place locally through the IDM controller's Modbus TCP interface. For Modbus connections, Modbus TCP must be enabled on the controller, normally on port 502.

## Features

* **Asynchronous:** Use the built-in `pymodbus` transport or supply your own asynchronous transport.
* **Auto-Detection:** Probes registers to detect the controller model, active heating circuits, zone modules, solar, ISC, PV, and cascade.
* **Comprehensive Register Map:** Definitions for temperatures, energy, status, heating circuits (A–G), zone modules, solar, ISC, cascade, boosters, heat-sink sensors, power limitation, and more.
* **Safe Batch Reads:** Grouping of exactly adjacent, non-overlapping register ranges (up to 40 registers per request) with automatic single-register fallback for implausible grouped values.
* **Resilient:** Configurable retries with adaptive exponential backoff, permanent-failure tracking for unavailable registers, and connection-suspect detection that forces a reconnect on dead sessions.
* **Write Support:** Safe register writes with datatype, enum, min/max and finiteness validation, EEPROM throttling, and cyclic-write heartbeats. Includes a `dry_run`/`simulate_write` path for validating without sending.
* **Optional Web Supplement:** Read additional controller values (flow rate, hot gas, refrigerant pressure, board temperature, software version, …) via Navigator 10 WebSocket or Navigator 2.0 HTTP, including notifications and statistics.
* **Error-Code Database:** 2005 vendor error codes with German component and error-kind texts plus user/service remediation notes — covering the Modbus `internal_message` range (020–999) and the device-side 10000+ blocks — exposed through `get_error_code_info()`.
* **Metadata-Rich:** Each register carries Home Assistant mapping fields plus source, source version, supported models, sentinel values, and verification metadata.
* **Typed:** Ships a `py.typed` marker and full inline type annotations.

## Supported Devices

| Controller | Modbus TCP | Optional local web client |
| --- | --- | --- |
| Navigator 1.0 / 1.7 | Separate FC04 inputs, writable holding registers and momentary command coils. Check EEPROM limits before writing. | No dedicated web client |
| Navigator 2.0 | Shared map with detected circuits and equipment | HTTP with CSRF handling. Reads include flow targets, the DHW target and circuit A normal and eco targets where available. |
| Navigator 10 | Shared map plus model-specific sensors and controls | WebSocket for measurements, notifications, statistics, history and selected controls |
| Pro zoning | Detect the controller family and zone modules separately. | Use the protocol the controller actually serves. Pro zoning alone does not identify it. |

The shared map supports up to seven circuits (A–G) and ten zone modules. The default is six rooms per module, configurable up to eight. Availability depends on firmware and installed equipment.

## Requirements

- For Modbus connections, Modbus TCP must be enabled on the IDM controller (Settings → Building Management → Modbus TCP = On).
- Default port: `502` (`DEFAULT_PORT`)
- Default slave ID: `1` (`DEFAULT_SLAVE_ID`)
- Python 3.12+

## Installation

**Since `2.0.0` the plain package installs no Modbus stack.** Pick the line that
matches what you are building:

```bash
# Talking to a heat pump with the built-in Modbus TCP transport.
# This is what you want if you are using the library on its own.
pip install "idm-heatpump-api[pymodbus]"

# The same, plus the local-web supplement
# (Navigator 10 WebSocket / Navigator 2.0 HTTP).
pip install "idm-heatpump-api[web,pymodbus]"

# Register maps, codecs and batching only -- you bring your own transport.
pip install idm-heatpump-api
```

Without the `pymodbus` extra, `IdmModbusClient(host=...)` raises an `ImportError`
naming the extra: the built-in transport is still there, it just is not a
required dependency any more. Everything else — register definitions, decoding,
model detection, write safety — works with no extra at all.

The Home Assistant integration installs `idm-heatpump-api[web]` and provides its own Modbus transport. Home Assistant manages these dependencies automatically.

### Upgrading from `1.x`

When migrating an application that uses the built-in TCP client, update the installation command and exception handling.

| `1.x` | `2.x` |
|---|---|
| `pip install idm-heatpump-api` | `pip install "idm-heatpump-api[pymodbus]"` |
| `except ModbusException` | `except IdmModbusError` |

`IdmModbusError` is the base of the library's own hierarchy
(`IdmConnectionError`, `IdmTransportError`, `IdmDeviceError`,
`IllegalAddressError`), so a `pymodbus` import disappears from your code
entirely.

## Read your first measurements

Install the `pymodbus` extra and replace the example IP with your controller address. This example only reads data.

```python
import asyncio
from idm_heatpump import IdmModbusClient, build_register_map


async def main():
    client = IdmModbusClient(host="192.168.1.100", port=502, slave_id=1)
    try:
        await client.connect()
        model = await client.detect_model()
        print(model.model_name, model.active_heating_circuits)
        registers = build_register_map(model_info=model)
        keys = ("outdoor_temp", "dhw_setpoint", "compressor_status_1")
        selected = [registers[k] for k in keys if k in registers and not registers[k].write_only]
        values = await client.read_batch(selected)
        for name, value in values.items():
            print(name, value, registers[name].unit or "")
    finally:
        await client.disconnect()


if __name__ == "__main__":
    asyncio.run(main())
```

To check a proposed setting without sending it, call `client.simulate_write("dhw_setpoint", 48)` after detection if the register exists and is writable. A successful simulation does not confirm that the device accepted a change.

## Advanced Usage

The library provides fine-grained control for advanced scenarios:

- `build_register_map(circuits=["A", "B"], zone_modules=2, rooms_per_zone=4)`: Manual register map without auto-detection.
- `get_heating_circuit_registers("A")`: Registers for a single heating circuit.
- `get_zone_module_registers(zone_index=1, room_count=6)`: Registers for a single zone module.
- `client.read_value("outdoor_temp")` / `client.set_value("dhw_setpoint", 48)`: Key-based read/write helpers (resolve via the registry).
- `client.set_value("dhw_setpoint", 48, dry_run=True)`: Validate and encode a write **without sending** it. Returns a `WriteSafetyResult`.
- `client.simulate_write(reg, value, dry_run=True)`: Lower-level validation/encoding of a `RegisterDef` or key; also returns `WriteSafetyResult`.
- `client.write_register(custom_reg, value, allow_custom_register=True)`: Explicit advanced escape hatch for user-authorized raw writes. Model-map membership is skipped, but datatype and value-safety validation remains active.
- `client.write_register(reg, sentinel, allow_sentinel=True)`: Returns a writable input to the device's "no value" state by writing the register's own declared sentinel, which lies outside the valid range. Only that one value passes the range and enum checks; everything else is still validated.
- `client.probe_register(address=1850, count=2)`: Probe a single register without affecting failure tracking.
- `client.force_reconnect()`: Hard-close the current TCP connection and open a fresh one.
- `client.get_diagnostics()`: Return an `IdmClientDiagnostics` snapshot (navigator type, connection state, firmware, last error, permanently-failed and batch-unsafe registers, connection-suspect flag).
- `client.get_last_error_context()` / `client.clear_last_error_context()`: Inspect the last structured `ModbusErrorContext` (operation, address, count, register type, error type, message, attempt).
- `client.reset_failed_registers()`: Retry permanently failed registers.
- `client.get_unsupported_registers()`: Return the register names explicitly rejected by the controller with Modbus exception code 2 ("Illegal Data Address"). Useful for consumers that maintain their own polling skip-list; it never includes registers that merely failed repeatedly for a transient reason.
- `client.get_batch_unsafe_registers()` / `client.mark_batch_unsafe(reg)`: Registers that produced an invalid grouped value are read individually for the rest of the client session. `mark_batch_unsafe` lets a consumer quarantine a register when an external plausibility check detects a valid-looking but incorrect grouped value.
- `client.get_active_cyclic_writes()` / `client.get_expired_cyclic_writes()` / `client.reset_cyclic_write_state()`: Track cyclic GLT write heartbeats. Successful writes to cyclic GLT registers refresh an in-memory deadline; consumers can detect stale external demands and clear the state on reload or shutdown.
- `client.decode_value(registers, reg)` / `client.encode_value(value, reg)`: Public codec helpers (`ModbusCodec` mixin) for manual (de)serialization.
- `is_uninitialized_temperature(value)`: classify readings at or below `UNINITIALIZED_TEMPERATURE_C` (-300 °C). A temperature input whose sensor is not wired answers with uninitialized controller memory (observed near -327 °C) instead of a declared sentinel. Decoding stays faithful — consumers decide what to publish, the same contract as the declared sentinel sets.

Register metadata for HA integration mapping:

```python
from idm_heatpump import get_register

reg = get_register("compressor_status_1")
print(reg.binary)  # True -> BinarySensor
print(reg.writable)  # False
print(reg.write_only)  # False
print(reg.write_class)  # forbidden / volatile / cyclic / eeprom / write_only
print(reg.enabled_by_default)  # True
print(reg.state_class)  # None (or "measurement", "total_increasing")
print(reg.icon)  # None (or "mdi:thermometer")
print(reg.exclude_from_write)  # None (or {255})
print(reg.source)  # official_idm_modbus
print(reg.source_version)  # source document / verification version
print(reg.supported_models)  # expected Navigator models
print(reg.sentinel_values)  # context-specific unavailable values
print(reg.last_verified)  # optional hardware verification label
```

## Optional Local Web Supplement

Install `idm-heatpump-api[web]` for web access alone or `idm-heatpump-api[web,pymodbus]` for both built-in clients. Use the local network PIN. Available readings depend on the controller and include refrigerant pressures, board temperature and software version.

Both web clients expose `set_datetime()`. Navigator 10 also supports selected writes such as `set_system_mode()` and `save_dhw_setpoint()`. These calls change controller settings. If a write times out, check the actual setting before issuing another command.

See [`docs/Navigator-Protocol-Analysis.md`](docs/Navigator-Protocol-Analysis.md) for the validated local transport boundary, reverse-engineering evidence and explicitly unsupported protocol areas.

Two transports are supported:

- **Navigator 10** — local WebSocket on port `61220` via `IdmNavigator10WebClient` (created through `create_optional_navigator10_web_client()`). Supports `read_data()`, `read_statistics()`, `read_notifications()`, `read_home_detail()`, the logged history (`read_graph()`, up to 1,000,000 seconds back as a decimated excerpt) and the dated statistic series (`read_statistic_series()`).
- **Navigator 2.0** — local HTTP with CSRF token handling via `IdmNavigator20WebClient` (created through `create_optional_navigator20_web_client()`). Supports `read_data()`, `read_extra_data()`, and `capabilities()`.

`read_home_detail()` (Navigator 10 only) reads the home screen the same way the
built-in display does: it returns the controller's current **demand reason**
("Anforderungsgrund") per widget — including **PV** — plus the live energy-flow
`pv`/`grid` power values. The demand reason arrives as an `operationMode`
selector plus an `info` bitmask while a demand is active; the decode tables
(`NAVIGATOR10_HEATING_DEMAND_REASON_BITS`, `NAVIGATOR10_DHW_DEMAND_REASON_BITS`)
reproduce the web UI's priority order, and `IdmWebHomeDetail.pv_demand_active`
is the one-call answer for "is the heat pump running on PV right now".

```python
detail = await client.read_home_detail()
if detail.pv_demand_active:
    ...
```

If the user does not configure a local network PIN, consumers should not create a web client. Both factories return `None` for `None`, empty, or whitespace-only PIN values so Modbus-only operation can continue without errors. Use `web_pin_configured(pin)` to check explicitly.

This example reads the Navigator 10 web interface using the `IDM_WEB_PIN` environment variable. It skips web access when the PIN is absent.

```python
import asyncio
import os
from idm_heatpump import create_optional_navigator10_web_client


async def main():
    web = create_optional_navigator10_web_client("192.168.1.100", pin=os.getenv("IDM_WEB_PIN"))
    if web is None:
        return
    try:
        data = await web.read_data()
        print(data.software_version, data.heatpump_model)
    finally:
        await web.close()


asyncio.run(main())
```

Web errors are raised as subclasses of `IdmWebError` (e.g. `IdmWebConnectionError`, `IdmWebAuthenticationError`/`IdmWebPinRejectedError`, `IdmWebCsrfError`, `IdmWebProtocolError`/`IdmWebWebSocketError`/`IdmWebResponseError`, `IdmWebTimeoutError`, `IdmWebDependencyError`). Short legacy aliases (`AuthenticationError`, `ConnectionError`, `TimeoutError`, `CsrfError`, `WebSocketError`, `ProtocolError`, `PinRejectedError`) remain available but the `IdmWeb*` names are preferred. The recommended web scan interval is `RECOMMENDED_WEB_SCAN_INTERVAL` (30 s).

## Navigator 10 SD-Card Raw Logs

The Navigator 10 logs every 16 seconds to its SD card (`log/raw/<controller>/<YYMMDD>.mal`). The optional `idm_heatpump.sdlog` module decodes those files offline and read-only — no controller connection is needed:

```python
from pathlib import Path
from idm_heatpump.sdlog import parse_raw_logs

days = parse_raw_logs({p.name: p.read_bytes() for p in Path("log/raw/m123456").glob("*.mal")})
for day in days:
    outdoor = [s.value for s in day.samples if s.channel_id >> 5 == 1]  # channel 1 = T_A
    print(day.name, day.start, day.end, len(outdoor), day.issues)
```

`python -m idm_heatpump.sdlog log/raw/m123456 --csv out/` writes one CSV table per day; `--channels <channels.json>` names the columns after the controller's own aliases. The timestamps follow the controller clock, which is corrected in jumps, so calibrate against a known event before comparing with other history. See [Navigator Protocol Analysis](docs/Navigator-Protocol-Analysis.md#sd-card-raw-logs-navigator-10) for the format, its evidence and its open points.

## Public API

Supported consumers should import from the package root:

```python
from idm_heatpump import IdmModbusClient, build_register_map
```

See the [API contract](docs/API-Contract.md) and [package exports](idm_heatpump/__init__.py) for the public interface. To list the names available in your installed version, run:

```bash
python -c "import idm_heatpump as api; print(*sorted(api.__all__), sep=chr(10))"
```

The package ships a `py.typed` marker so type checkers can consume its inline type annotations.

Imports from submodules such as `idm_heatpump.client` or `idm_heatpump.registers` are internal convenience imports and may change as the library is reorganized.

## Navigator 10 Support

The Navigator 10 map includes the following features where supported by the installation:

- Heat sink / plate heat exchanger sensors
- Power limitation registers (4108 / 4112) for demand response / peak shaving
- Complete Booster A + B (second heat generator) monitoring
- Additional source pump faults and external pump demand control
- Groundwater temperatures and more cascade bivalence points
- Up to 8 configurable rooms per zone module (6 is the current Navigator 10 default)
- PV / energy management, solar thermal, and ISC (Intelligent Surface Cooling)
- Cascade temperatures and bivalence points

## Contributing

Please open an issue or pull request for bug reports, improvements, and documentation updates. See [CONTRIBUTING.md](CONTRIBUTING.md) for the developer setup, quality gate, and register-map rules.

## License

MIT License — see [LICENSE](LICENSE).

---

## Support

This library is developed in my spare time. If you find it useful, consider supporting:

[![GitHub Sponsors](https://img.shields.io/github/sponsors/xerolux?logo=github&style=for-the-badge&color=blue)](https://github.com/sponsors/xerolux)
[![Ko-Fi](https://img.shields.io/badge/Ko--fi-xerolux-blue?logo=ko-fi&style=for-the-badge)](https://ko-fi.com/xerolux)
[![Buy Me A Coffee](https://img.shields.io/badge/Buy%20Me%20A%20Coffee-xerolux-yellow?logo=buy-me-a-coffee&style=for-the-badge)](https://www.buymeacoffee.com/xerolux)
[![PayPal](https://img.shields.io/badge/PayPal-xerolux-blue?logo=paypal&style=for-the-badge)](https://paypal.me/xerolux)
[![Tesla Referral](https://img.shields.io/badge/Tesla-Referral-red?style=for-the-badge&logo=tesla)](https://ts.la/sebastian564489)

- Star the repository on GitHub
- [Report bugs](https://github.com/Xerolux/idm-heatpump-api/issues)
- Share with other IDM heat pump owners

---

## Disclaimer

This project is an **unofficial community project** and is not affiliated with, endorsed by, or connected to IDM Energiesysteme GmbH.

All trademarks, logos, and product names (e.g., "IDM", "Navigator") are property of their respective owners. The logos and images used are solely for identifying the compatible device and are not used commercially.

This project is provided without any warranty. Use at your own risk — especially when writing Modbus registers.

IDM Energiesysteme GmbH has neither authorized nor endorsed this project.
