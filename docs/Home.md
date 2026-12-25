# IDM Heatpump API Wiki

[![PyPI version](https://img.shields.io/pypi/v/idm-heatpump-api.svg)](https://pypi.org/project/idm-heatpump-api/)
[![Python versions](https://img.shields.io/pypi/pyversions/idm-heatpump-api.svg)](https://pypi.org/project/idm-heatpump-api/)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue)](https://github.com/Xerolux/idm-heatpump-api/blob/main/LICENSE)

Welcome to the documentation for **idm-heatpump-api**, an asynchronous Python
library for communicating with **IDM Navigator heat pumps** (Navigator 1.0/1.7, 2.0,
Navigator Pro, and Navigator 10) over Modbus TCP.

The library powers the unofficial
[IDM Heatpump Home Assistant custom integration](https://github.com/Xerolux/idm-heatpump-hass),
but it can be used by any Python project that needs to monitor or control an
IDM heat pump.

## Navigator 10 inspection

[Check access and read selected settings](https://github.com/Xerolux/idm-heatpump-api/wiki/API-Contract#one-shot-local-inspection) with the web extra. Use the normal network PIN for the default check. The optional supervised technician mode also requires a current code and **manual sign-out**. It can affect other clients. Never schedule this command.

## Quick Start

```bash
pip install "idm-heatpump-api[pymodbus]"
```

The `pymodbus` extra carries the built-in Modbus TCP transport the example below
uses. Since `2.0.0` the plain `pip install idm-heatpump-api` installs no Modbus
stack — that form is for consumers that inject their own transport, such as the
Home Assistant integration.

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

See [Installation and Setup](Installation-and-Setup) and [Examples](Examples)
for the full walkthrough.

## Documentation Index

| Page | What it covers |
|------|----------------|
| [Installation and Setup](Installation-and-Setup) | Requirements, install, Modbus setup, developer setup |
| [Examples](Examples) | Python usage patterns: read, write, detect, web supplement, error handling |
| [Client Methods](Services) | Full method reference for `IdmModbusClient` and the web clients |
| [Data Polling](Data-Update) | Batch reads, fallback, retries, failure tracking, polling guidance |
| [Supported Devices](Supported-Devices) | Navigator 1.x / 2.0 / Pro / 10 matrix and feature-gated register groups |
| [Known Limitations](Known-Limitations) | Protocol boundaries, overlaps, EEPROM, cyclic writes and web controls |
| [Modbus Register](Modbus-Register) | Full register map reference |
| [Register Metadata](Register-Metadata) | `RegisterDef` fields, units, `state_class`, write classes |
| [Troubleshooting](Troubleshooting) | Connection issues, log noise, diagnostics, common pitfalls |
| [API Contract](API-Contract) | Public compatibility contract for consumers and maintainers |
| [Register-Map Invariants](Register-Map-Invariants) | Mandatory rules for editing the register map |
| [Navigator Protocol Analysis](Navigator-Protocol-Analysis) | Local web transport boundary and reverse-engineering evidence |
| [Firmware Compatibility](firmware_compatibility) | Firmware notes and references |
| [CI and Automation](CI-and-Automation) | Workflows, branch protection, Dependabot auto-merge, wiki/Pages publishing |

## Other Entry Points

- **Repository:** https://github.com/Xerolux/idm-heatpump-api
- **PyPI:** https://pypi.org/project/idm-heatpump-api/
- **GitHub Pages:** https://xerolux.github.io/idm-heatpump-api/
- **Changelog:** [CHANGELOG.md](https://github.com/Xerolux/idm-heatpump-api/blob/main/CHANGELOG.md)
- **Contributing:** [CONTRIBUTING.md](https://github.com/Xerolux/idm-heatpump-api/blob/main/CONTRIBUTING.md)

> This wiki is synchronized automatically from the `docs/` folder in the
> repository. Edits should be made there, not directly in the wiki.
