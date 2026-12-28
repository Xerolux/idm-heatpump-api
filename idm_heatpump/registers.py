"""Comprehensive register definitions for IDM Navigator heat pumps.

Register map sources:
- Official iDM "MODBUS TCP NAVIGATOR 10" documentation (Stand 18.06.2025, NAV10_20.23+)
- Earlier Navigator 2.0 / Pro documentation
- Official iDM "Modbus TCP Navigator 1.0 und 1.7" documentation
  (ma_de_812049, register table dated 2016-06-13) for the separate
  Navigator 1.7 register map

Supports:
- Navigator 10 (current generation)
- Navigator 2.0
- Navigator Pro
- Navigator 1.0/1.7 (dedicated input, holding and coil map; see _navigator_17_registers)

All new descriptions are in English. German original terms kept in comments where helpful
for cross-reference with official iDM docs.

FLOAT encoding: IEEE 754, 32-bit, 2 registers, Low word first (Reg_L then Reg_H).
"""

from __future__ import annotations

import functools
from dataclasses import dataclass, field, replace
from typing import Any

from .client import DataType, IdmModelInfo, RegisterDef, RegisterType
from .const import (
    ACTIVE_HC_MODE_OPTIONS,
    BIVALENCE_STATE_OPTIONS,
    BOOSTER_FAULT_OPTIONS,
    CIRCUIT_MODE_OPTIONS,
    EVU_LOCK_OPTIONS,
    HC_OPERATING_MODE_17_OPTIONS,
    HP_OPERATING_MODE_OPTIONS,
    ISC_MODE_OPTIONS,
    MAX_ROOMS_PER_ZONE,
    MODEL_NAVIGATOR_10,
    MODEL_NAVIGATOR_17,
    PUMP_STATUS_OPTIONS,
    ROOM_MODE_OPTIONS,
    SMART_GRID_OPTIONS,
    SOLAR_MODE_OPTIONS,
    SOLAR_OPERATING_MODE_17_OPTIONS,
    SYSTEM_MODE_17_OPTIONS,
    SYSTEM_MODE_OPTIONS,
    VALVE_HC_HEAT_COOL_OPTIONS,
    VARIABLE_INPUT_OPTIONS,
    ZONE_MODULE_MODE_OPTIONS,
)


def _model_info_key(model_info: IdmModelInfo) -> tuple[Any, ...]:
    """Build a hashable cache key from detected model info."""
    return (
        model_info.model_name,
        tuple(model_info.active_heating_circuits),
        model_info.zone_modules,
        model_info.has_solar,
        model_info.has_isc,
        model_info.has_pv,
        model_info.has_cascade,
        tuple(sorted(model_info.features)),
        model_info.firmware_version,
        model_info.power_meter_register_type,
    )


CORE_REGISTERS: dict[str, RegisterDef] = {
    "outdoor_temp": RegisterDef(
        address=1000,
        datatype=DataType.FLOAT,
        name="outdoor_temp",
        unit="°C",
    ),
    "system_mode": RegisterDef(
        address=1005,
        datatype=DataType.UCHAR,
        name="system_mode",
        writable=True,
        min_val=0,
        max_val=5,
        enum_options=SYSTEM_MODE_OPTIONS,
        eeprom_sensitive=True,
    ),
    "storage_temp": RegisterDef(
        address=1008,
        datatype=DataType.FLOAT,
        name="storage_temp",
        unit="°C",
    ),
    "hp_operating_mode": RegisterDef(
        address=1090,
        datatype=DataType.UCHAR,
        name="hp_operating_mode",
        enum_options=HP_OPERATING_MODE_OPTIONS,
    ),
    "error_acknowledge": RegisterDef(
        address=1999,
        datatype=DataType.UCHAR,
        name="error_acknowledge",
        writable=True,
        write_only=True,
    ),
}


@dataclass(frozen=True)
class RegisterRegistry:
    """Immutable lookup layer for IDM register definitions."""

    registers: dict[str, RegisterDef]
    _by_address: dict[tuple[str, int], str] = field(init=False, repr=False)

    def __post_init__(self) -> None:
        by_address: dict[tuple[str, int], str] = {}
        for key, reg in self.registers.items():
            if key != reg.name:
                raise ValueError(f"Register key '{key}' must match register name '{reg.name}'")
            address_key = (reg.register_type.value, reg.address)
            existing = by_address.get(address_key)
            if existing is not None and existing != key:
                raise ValueError(
                    f"Register address {reg.address} is duplicated by {existing!r} and {key!r}"
                )
            by_address[address_key] = key
        # O(1) lookup by address. The index is derived from registers and never
        # changes after construction.
        object.__setattr__(self, "_by_address", by_address)

    def get(self, key: str) -> RegisterDef | None:
        return self.registers.get(key)

    def require(self, key: str) -> RegisterDef:
        reg = self.get(key)
        if reg is None:
            raise KeyError(f"Unknown IDM register key: {key}")
        return reg

    def by_address(
        self, address: int, register_type: str | RegisterType = "input"
    ) -> RegisterDef | None:
        type_str = register_type.value if hasattr(register_type, "value") else str(register_type)
        key = self._by_address.get((type_str, address))
        return self.registers.get(key) if key is not None else None

    def writable(self) -> dict[str, RegisterDef]:
        return {key: reg for key, reg in self.registers.items() if reg.writable}

    def to_schema(self) -> list[dict[str, Any]]:
        return [
            {
                "key": key,
                "address": reg.address,
                "datatype": reg.datatype.value,
                "unit": reg.unit,
                "scale": reg.multiplier,
                "min_value": reg.min_val,
                "max_value": reg.max_val,
                "step": reg.step,
                "writable": reg.writable,
                "register_type": reg.register_type.value,
                "write_class": reg.write_class.value,
                "supported_models": reg.supported_models,
            }
            for key, reg in sorted(self.registers.items())
        ]


def _system_registers() -> dict[str, RegisterDef]:
    return {
        "outdoor_temp": RegisterDef(
            address=1000, datatype=DataType.FLOAT, name="outdoor_temp", unit="°C"
        ),
        "outdoor_temp_avg": RegisterDef(
            address=1002,
            datatype=DataType.FLOAT,
            name="outdoor_temp_avg",
            unit="°C",
        ),
        "internal_message": RegisterDef(
            address=1004,
            datatype=DataType.UINT16,
            name="internal_message",
            # Message numbers range from 020 to 999 and therefore do not fit
            # into a single byte, even though the official doc lists UCHAR.
        ),
        "system_mode": RegisterDef(
            address=1005,
            datatype=DataType.UCHAR,
            name="system_mode",
            writable=True,
            min_val=0,
            max_val=5,
            enum_options=SYSTEM_MODE_OPTIONS,
            eeprom_sensitive=True,
        ),
        "smart_grid_status": RegisterDef(
            address=90,
            datatype=DataType.UCHAR,
            name="smart_grid_status",
            enum_options=SMART_GRID_OPTIONS,
            # 0=Red, 1=Yellow, 2=Green, 4=Supergreen
            # Field evidence (2026-12-28, idm-heatpump-hass#894): a Navigator 10
            # (firmware T_NAV10_20.24-2612) answers 255, the UCHAR "no value"
            # sentinel, for as long as the utility lock program EVU002 is
            # enabled, with and without lock windows. The official table
            # documents only the four traffic-light states; the lock itself is
            # reported by register 1098 (evu_lock). Declared like
            # variable_input's 255 so the validated poll passes it instead of
            # rejecting it as not_in_enum on every read.
            sentinel_values=(255,),
            last_verified="2026-12-28",
        ),
        "variable_input": RegisterDef(
            address=1006,
            datatype=DataType.UCHAR,
            name="variable_input",
            enum_options=VARIABLE_INPUT_OPTIONS,
            sentinel_values=(255,),
            last_verified="2026-07-10",
            # "Variabler Eingang" – configurable special-function input
        ),
        "storage_temp": RegisterDef(
            address=1008, datatype=DataType.FLOAT, name="storage_temp", unit="°C"
        ),
        "cold_storage_temp": RegisterDef(
            address=1010,
            datatype=DataType.FLOAT,
            name="cold_storage_temp",
            unit="°C",
        ),
        "dhw_temp_bottom": RegisterDef(
            address=1012,
            datatype=DataType.FLOAT,
            name="dhw_temp_bottom",
            unit="°C",
        ),
        "dhw_temp_top": RegisterDef(
            address=1014,
            datatype=DataType.FLOAT,
            name="dhw_temp_top",
            unit="°C",
        ),
        "dhw_tapping_temp": RegisterDef(
            address=1030,
            datatype=DataType.FLOAT,
            name="dhw_tapping_temp",
            unit="°C",
        ),
        "dhw_setpoint": RegisterDef(
            address=1032,
            datatype=DataType.UCHAR,
            name="dhw_setpoint",
            unit="°C",
            writable=True,
            min_val=35,
            max_val=95,
            eeprom_sensitive=True,
        ),
        "dhw_charge_on_temp": RegisterDef(
            address=1033,
            datatype=DataType.UCHAR,
            name="dhw_charge_on_temp",
            unit="°C",
            writable=True,
            min_val=30,
            max_val=50,
            eeprom_sensitive=True,
        ),
        "dhw_charge_off_temp": RegisterDef(
            address=1034,
            datatype=DataType.UCHAR,
            name="dhw_charge_off_temp",
            unit="°C",
            writable=True,
            # Official map documents 46..53, but the controller's own web
            # interface (system/detail/freshwater) accepts 50..67 and stores
            # real values up to 67 — idm-heatpump-hass issue #460 measured 63
            # on an AEOR ALM 4-12 (firmware NAV10_20.23-903), which the old
            # max rejected on every poll. Lower bound stays at the documented
            # 46 so devices following the official map validate too.
            min_val=46,
            max_val=67,
            eeprom_sensitive=True,
            last_verified="2026-10-09",
        ),
        "current_electricity_price": RegisterDef(
            address=1048,
            datatype=DataType.FLOAT,
            name="current_electricity_price",
            unit="€/MWh",
        ),
        "hp_flow_temp": RegisterDef(
            address=1050, datatype=DataType.FLOAT, name="hp_flow_temp", unit="°C"
        ),
        "hp_return_temp": RegisterDef(
            address=1052, datatype=DataType.FLOAT, name="hp_return_temp", unit="°C"
        ),
        "hgl_flow_temp": RegisterDef(
            address=1054, datatype=DataType.FLOAT, name="hgl_flow_temp", unit="°C"
        ),
        "heat_source_inlet_temp": RegisterDef(
            address=1056,
            datatype=DataType.FLOAT,
            name="heat_source_inlet_temp",
            unit="°C",
        ),
        "heat_source_outlet_temp": RegisterDef(
            address=1058,
            datatype=DataType.FLOAT,
            name="heat_source_outlet_temp",
            unit="°C",
        ),
        "air_intake_temp": RegisterDef(
            address=1060,
            datatype=DataType.FLOAT,
            name="air_intake_temp",
            unit="°C",
        ),
        "air_heat_exchanger_temp": RegisterDef(
            address=1062,
            datatype=DataType.FLOAT,
            name="air_heat_exchanger_temp",
            unit="°C",
        ),
        "air_intake_temp_2": RegisterDef(
            address=1064,
            datatype=DataType.FLOAT,
            name="air_intake_temp_2",
            unit="°C",
        ),
        "charging_sensor_temp": RegisterDef(
            address=1066,
            datatype=DataType.FLOAT,
            name="charging_sensor_temp",
            unit="°C",
        ),
    }


def _hp_status_registers() -> dict[str, RegisterDef]:
    return {
        "hp_operating_mode": RegisterDef(
            address=1090,
            datatype=DataType.UCHAR,
            name="hp_operating_mode",
            enum_options=HP_OPERATING_MODE_OPTIONS,
        ),
        "heating_demand": RegisterDef(
            address=1091, datatype=DataType.UCHAR, name="heating_demand", binary=True
        ),
        "cooling_demand": RegisterDef(
            address=1092, datatype=DataType.UCHAR, name="cooling_demand", binary=True
        ),
        "dhw_demand": RegisterDef(
            address=1093, datatype=DataType.UCHAR, name="dhw_demand", binary=True
        ),
        "evu_lock": RegisterDef(
            address=1098,
            datatype=DataType.UCHAR,
            name="evu_lock",
            enum_options=EVU_LOCK_OPTIONS,
        ),
        "hp_sum_alarm": RegisterDef(
            address=1099, datatype=DataType.UCHAR, name="hp_sum_alarm", binary=True
        ),
        "compressor_status_1": RegisterDef(
            address=1100, datatype=DataType.UCHAR, name="compressor_status_1", binary=True
        ),
        "compressor_status_2": RegisterDef(
            address=1101, datatype=DataType.UCHAR, name="compressor_status_2", binary=True
        ),
        "compressor_status_3": RegisterDef(
            address=1102, datatype=DataType.UCHAR, name="compressor_status_3", binary=True
        ),
        "compressor_status_4": RegisterDef(
            address=1103, datatype=DataType.UCHAR, name="compressor_status_4", binary=True
        ),
        # Pump status registers are WORD with -1 = off (0 = min speed,
        # 100 = max speed), so they must be decoded as signed values.
        "charging_pump_status": RegisterDef(
            address=1104,
            datatype=DataType.INT16,
            name="charging_pump_status",
            sentinel_values=(-32768, 65535, 255),
            unit="%",
            state_class="measurement",
        ),
        "brine_pump_status": RegisterDef(
            address=1105,
            datatype=DataType.INT16,
            name="brine_pump_status",
            sentinel_values=(-32768, 65535, 255),
            unit="%",
            state_class="measurement",
        ),
        "heat_source_pump_status": RegisterDef(
            address=1106,
            datatype=DataType.INT16,
            name="heat_source_pump_status",
            sentinel_values=(-32768, 65535, 255),
            unit="%",
            state_class="measurement",
        ),
        "isc_cold_storage_pump_status": RegisterDef(
            address=1108,
            datatype=DataType.INT16,
            name="isc_cold_storage_pump_status",
            sentinel_values=(-32768, 65535, 255),
            unit="%",
            state_class="measurement",
        ),
        "isc_recooling_pump_status": RegisterDef(
            address=1109,
            datatype=DataType.INT16,
            name="isc_recooling_pump_status",
            sentinel_values=(-32768, 65535, 255),
            unit="%",
            state_class="measurement",
        ),
        "valve_hc_heat_cool": RegisterDef(
            address=1110,
            datatype=DataType.UINT16,
            name="valve_hc_heat_cool",
            enum_options=VALVE_HC_HEAT_COOL_OPTIONS,
            # Field evidence (2026-10-31): plants without the heating/cooling
            # function answer 0xFFFF, the UINT16 "not configured" sentinel,
            # although the official table documents only 0 and 1. Same shape
            # as variable_input's documented 0-3 enum with a 255 sentinel.
            sentinel_values=(65535,),
            last_verified="2026-10-31",
        ),
        "valve_storage_heat_cool": RegisterDef(
            address=1111,
            datatype=DataType.UINT16,
            name="valve_storage_heat_cool",
        ),
        "valve_heat_dhw": RegisterDef(
            address=1112,
            datatype=DataType.UINT16,
            name="valve_heat_dhw",
        ),
        "valve_heat_source_heat_cool": RegisterDef(
            address=1113,
            datatype=DataType.UINT16,
            name="valve_heat_source_heat_cool",
        ),
        "valve_solar_heat_dhw": RegisterDef(
            address=1114,
            datatype=DataType.UINT16,
            name="valve_solar_heat_dhw",
        ),
        "valve_solar_storage_heat_source": RegisterDef(
            address=1115,
            datatype=DataType.UINT16,
            name="valve_solar_storage_heat_source",
        ),
        "valve_isc_heat_source_cold_storage": RegisterDef(
            address=1116,
            datatype=DataType.UINT16,
            name="valve_isc_heat_source_cold_storage",
        ),
        "valve_isc_storage_bypass": RegisterDef(
            address=1117,
            datatype=DataType.UINT16,
            name="valve_isc_storage_bypass",
        ),
        "circulation_pump": RegisterDef(
            address=1118,
            datatype=DataType.UINT16,
            name="circulation_pump",
        ),
        "bivalence_point_1_2nd_gen": RegisterDef(
            address=1120,
            datatype=DataType.INT16,
            name="bivalence_point_1_2nd_gen",
            unit="°C",
            writable=True,
            min_val=-40,
            max_val=40,
            eeprom_sensitive=True,
        ),
        "bivalence_point_2_2nd_gen": RegisterDef(
            address=1121,
            datatype=DataType.INT16,
            name="bivalence_point_2_2nd_gen",
            unit="°C",
            writable=True,
            min_val=-40,
            max_val=40,
            eeprom_sensitive=True,
        ),
        "bivalence_point_1_3rd_gen": RegisterDef(
            address=1122,
            datatype=DataType.INT16,
            name="bivalence_point_1_3rd_gen",
            unit="°C",
            writable=True,
            min_val=-40,
            max_val=40,
            eeprom_sensitive=True,
        ),
        "bivalence_point_2_3rd_gen": RegisterDef(
            address=1123,
            datatype=DataType.INT16,
            name="bivalence_point_2_3rd_gen",
            unit="°C",
            writable=True,
            min_val=-40,
            max_val=40,
            eeprom_sensitive=True,
        ),
        "bivalence_state": RegisterDef(
            address=1124,
            datatype=DataType.UCHAR,
            name="bivalence_state",
            enum_options=BIVALENCE_STATE_OPTIONS,
            # 255 = no bivalence configuration: Navigator 2.0 plants without
            # the feature read the one-byte "not present" fill; sibling
            # registers (compressor_status_*) show the same raw 0xFFFF
            # (idm-heatpump-hass issue #532 diagnostics, 2026-10). Declaring
            # it explicitly keeps the corrupt-batch re-read recovery of
            # issue #69 intact for every other enum register.
            sentinel_values=(255,),
        ),
        "cascade_available_heating": RegisterDef(
            address=1147,
            datatype=DataType.UCHAR,
            name="cascade_available_heating",
            sentinel_values=(255,),
            last_verified="2026-07-10",
        ),
        "cascade_available_cooling": RegisterDef(
            address=1148,
            datatype=DataType.UCHAR,
            name="cascade_available_cooling",
        ),
        "cascade_available_dhw": RegisterDef(
            address=1149,
            datatype=DataType.UCHAR,
            name="cascade_available_dhw",
        ),
        "cascade_running_heating": RegisterDef(
            address=1150,
            datatype=DataType.UCHAR,
            name="cascade_running_heating",
        ),
        "cascade_running_cooling": RegisterDef(
            address=1151,
            datatype=DataType.UCHAR,
            name="cascade_running_cooling",
        ),
        "cascade_running_dhw": RegisterDef(
            address=1152,
            datatype=DataType.UCHAR,
            name="cascade_running_dhw",
        ),
    }


def _cascade_registers() -> dict[str, RegisterDef]:
    return {
        "cascade_req_heating_temp": RegisterDef(
            address=1200,
            datatype=DataType.FLOAT,
            name="cascade_req_heating_temp",
            unit="°C",
        ),
        "cascade_req_cooling_temp": RegisterDef(
            address=1202,
            datatype=DataType.FLOAT,
            name="cascade_req_cooling_temp",
            unit="°C",
        ),
        "cascade_req_dhw_temp": RegisterDef(
            address=1204,
            datatype=DataType.FLOAT,
            name="cascade_req_dhw_temp",
            unit="°C",
        ),
        "cascade_avg_flow_heating": RegisterDef(
            address=1206,
            datatype=DataType.FLOAT,
            name="cascade_avg_flow_heating",
            unit="°C",
        ),
        "cascade_avg_flow_cooling": RegisterDef(
            address=1208,
            datatype=DataType.FLOAT,
            name="cascade_avg_flow_cooling",
            unit="°C",
        ),
        "cascade_avg_flow_dhw": RegisterDef(
            address=1210,
            datatype=DataType.FLOAT,
            name="cascade_avg_flow_dhw",
            unit="°C",
        ),
        "cascade_min_power_heating": RegisterDef(
            address=1220,
            datatype=DataType.UCHAR,
            name="cascade_min_power_heating",
            unit="%",
            writable=True,
            min_val=0,
            max_val=100,
        ),
        "cascade_max_power_heating": RegisterDef(
            address=1221,
            datatype=DataType.UCHAR,
            name="cascade_max_power_heating",
            unit="%",
            writable=True,
            min_val=0,
            max_val=100,
        ),
        "cascade_min_power_cooling": RegisterDef(
            address=1222,
            datatype=DataType.UCHAR,
            name="cascade_min_power_cooling",
            unit="%",
            writable=True,
            min_val=0,
            max_val=100,
        ),
        "cascade_max_power_cooling": RegisterDef(
            address=1223,
            datatype=DataType.UCHAR,
            name="cascade_max_power_cooling",
            unit="%",
            writable=True,
            min_val=0,
            max_val=100,
        ),
        "cascade_min_power_dhw": RegisterDef(
            address=1224,
            datatype=DataType.UCHAR,
            name="cascade_min_power_dhw",
            unit="%",
            writable=True,
            min_val=0,
            max_val=100,
        ),
        "cascade_max_power_dhw": RegisterDef(
            address=1225,
            datatype=DataType.UCHAR,
            name="cascade_max_power_dhw",
            unit="%",
            writable=True,
            min_val=0,
            max_val=100,
        ),
    }


def _energy_registers() -> dict[str, RegisterDef]:
    return {
        "energy_heating": RegisterDef(
            address=1748,
            datatype=DataType.FLOAT,
            name="energy_heating",
            unit="kWh",
            state_class="total_increasing",
        ),
        "energy_total": RegisterDef(
            address=1750,
            datatype=DataType.FLOAT,
            name="energy_total",
            unit="kWh",
            state_class="total_increasing",
        ),
        "energy_cooling": RegisterDef(
            address=1752,
            datatype=DataType.FLOAT,
            name="energy_cooling",
            unit="kWh",
            state_class="total_increasing",
        ),
        "energy_dhw": RegisterDef(
            address=1754,
            datatype=DataType.FLOAT,
            name="energy_dhw",
            unit="kWh",
            state_class="total_increasing",
        ),
        "energy_defrost": RegisterDef(
            address=1756,
            datatype=DataType.FLOAT,
            name="energy_defrost",
            unit="kWh",
            state_class="total_increasing",
        ),
        "energy_passive_cooling": RegisterDef(
            address=1758,
            datatype=DataType.FLOAT,
            name="energy_passive_cooling",
            unit="kWh",
            state_class="total_increasing",
        ),
        "energy_solar": RegisterDef(
            address=1760,
            datatype=DataType.FLOAT,
            name="energy_solar",
            unit="kWh",
            state_class="total_increasing",
        ),
        "energy_electric_heater": RegisterDef(
            address=1762,
            datatype=DataType.FLOAT,
            name="energy_electric_heater",
            unit="kWh",
            state_class="total_increasing",
        ),
        "current_power": RegisterDef(
            address=1790,
            datatype=DataType.FLOAT,
            name="current_power",
            unit="kW",
            state_class="measurement",
        ),
        "current_power_solar": RegisterDef(
            address=1792,
            datatype=DataType.FLOAT,
            name="current_power_solar",
            unit="kW",
            state_class="measurement",
        ),
        "power_consumption_hp": RegisterDef(
            address=4122,
            datatype=DataType.FLOAT,
            name="power_consumption_hp",
            unit="kW",
            state_class="measurement",
        ),
        "firmware_version": RegisterDef(
            address=4120,
            datatype=DataType.FLOAT,
            name="firmware_version",
            # Some Navigator 10 firmware builds reject this register even though
            # the same version is available through the local web interface.
            enabled_by_default=False,
        ),
        "thermal_power_flow_sensor": RegisterDef(
            address=4126,
            datatype=DataType.FLOAT,
            name="thermal_power_flow_sensor",
            unit="kW",
            state_class="measurement",
        ),
        "total_heat_energy": RegisterDef(
            address=4128,
            datatype=DataType.FLOAT,
            name="total_heat_energy",
            unit="kWh",
            state_class="total_increasing",
        ),
    }


def _solar_registers() -> dict[str, RegisterDef]:
    return {
        "solar_collector_temp": RegisterDef(
            address=1850,
            datatype=DataType.FLOAT,
            name="solar_collector_temp",
            unit="°C",
        ),
        "solar_return_temp": RegisterDef(
            address=1852,
            datatype=DataType.FLOAT,
            name="solar_return_temp",
            unit="°C",
        ),
        "solar_charging_temp": RegisterDef(
            address=1854,
            datatype=DataType.FLOAT,
            name="solar_charging_temp",
            unit="°C",
        ),
        "solar_mode": RegisterDef(
            address=1856,
            datatype=DataType.UCHAR,
            name="solar_mode",
            writable=True,
            min_val=0,
            max_val=4,
            enum_options=SOLAR_MODE_OPTIONS,
            # 255 = no solar on the plant, same evidence as bivalence_state
            # (idm-heatpump-hass issue #532 diagnostics, 2026-10).
            sentinel_values=(255,),
            eeprom_sensitive=True,
        ),
        "solar_wq_pool_temp": RegisterDef(
            address=1857,
            datatype=DataType.FLOAT,
            name="solar_wq_pool_temp",
            unit="°C",
        ),
    }


def _isc_registers() -> dict[str, RegisterDef]:
    return {
        "isc_charging_temp_cooling": RegisterDef(
            address=1870,
            datatype=DataType.FLOAT,
            name="isc_charging_temp_cooling",
            unit="°C",
        ),
        "isc_recooling_temp": RegisterDef(
            address=1872,
            datatype=DataType.FLOAT,
            name="isc_recooling_temp",
            unit="°C",
        ),
        "isc_mode": RegisterDef(
            address=1874,
            datatype=DataType.UCHAR,
            name="isc_mode",
            enum_options=ISC_MODE_OPTIONS,
            # Read-only per official Navigator 10 doc (0/1/4/8)
        ),
    }


def _pv_registers() -> dict[str, RegisterDef]:
    """PV / energy-management registers (addresses 74-88).

    All of these are RW/RO per the official doc: a building management system
    (GLT) writes the values to the heat pump, e.g. the PV surplus via address 74.
    """
    return {
        "pv_surplus": RegisterDef(
            address=74,
            datatype=DataType.FLOAT,
            name="pv_surplus",
            unit="kW",
            writable=True,
        ),
        "electric_heater_power": RegisterDef(
            address=76,
            datatype=DataType.FLOAT,
            name="electric_heater_power",
            unit="kW",
            writable=True,
        ),
        "pv_production": RegisterDef(
            address=78,
            datatype=DataType.FLOAT,
            name="pv_production",
            unit="kW",
            writable=True,
        ),
        "house_consumption": RegisterDef(
            address=82,
            datatype=DataType.FLOAT,
            name="house_consumption",
            unit="kW",
            writable=True,
        ),
        "battery_discharge": RegisterDef(
            address=84,
            datatype=DataType.FLOAT,
            name="battery_discharge",
            unit="kW",
            writable=True,
        ),
        "battery_soc": RegisterDef(
            address=86,
            datatype=DataType.INT16,
            name="battery_soc",
            unit="%",
            writable=True,
            min_val=0,
            max_val=100,
            sentinel_values=(-1,),
            last_verified="2026-07-10",
            # WORD per official doc (single register, not FLOAT), -1 = unavailable
        ),
        "pv_target_value": RegisterDef(
            address=88,
            datatype=DataType.FLOAT,
            name="pv_target_value",
            unit="kW",
            writable=True,
            # PV target value (Smartfox and Solar-Log)
        ),
    }


# ---------------------------------------------------------------------------
# Navigator 10 additions (from official MODBUS TCP NAVIGATOR 10 doc, 18.06.2025)
# ---------------------------------------------------------------------------


def _heat_sink_registers() -> dict[str, RegisterDef]:
    """Registers related to the heat sink / plate heat exchanger (Trennwärmetauscher).

    Especially useful when a hydraulic separator or plate heat exchanger is installed.
    Address 1072 (flow rate) is particularly valuable for filter monitoring.
    """
    return {
        "heat_sink_return_temp": RegisterDef(
            address=1068,
            datatype=DataType.FLOAT,
            name="heat_sink_return_temp",
            unit="°C",
            # B124 - Rücklauftemperatur Wärmesenke
        ),
        "heat_sink_flow_temp": RegisterDef(
            address=1070,
            datatype=DataType.FLOAT,
            name="heat_sink_flow_temp",
            unit="°C",
            # B125 - Vorlauftemperatur Wärmesenke
        ),
        "heat_sink_flow_rate": RegisterDef(
            address=1072,
            datatype=DataType.FLOAT,
            name="heat_sink_flow_rate",
            unit="L/min",
            state_class="measurement",
            # B2 - Durchfluss Wärmesenke (only available with plate heat exchanger / TWT).
            # The official IDM register doc lists UCHAR, but two independent field
            # reads (idm-heatpump-hass discussion #516) prove the controller serves
            # a word-swapped FLOAT32 here like its siblings 1068/1070: a direct HA
            # modbus float32 read with word swap returns plausible L/min values,
            # and the not-present pattern raw [0, 49024] is exactly the -1.0 FLOAT
            # sentinel. UCHAR decoding read one byte of the low word and produced
            # jumping, far-too-high values on plants with a live flow signal.
            # The FLOAT datatype default sentinel (-1.0) covers not-present plants.
        ),
        "heat_sink_charging_pump_signal": RegisterDef(
            address=1074,
            datatype=DataType.INT16,
            name="heat_sink_charging_pump_signal",
            sentinel_values=(-32768, 65535, 255),
            unit="%",
            state_class="measurement",
            # M73 - Ladepumpe Wärmesenke Steuersignal (WORD, -1 = off)
        ),
    }


def _groundwater_registers() -> dict[str, RegisterDef]:
    """Groundwater source temperatures (Grundwasser)."""
    return {
        "groundwater_inlet_temp_1": RegisterDef(
            address=1086,
            datatype=DataType.FLOAT,
            name="groundwater_inlet_temp_1",
            unit="°C",
            # B119
        ),
        "groundwater_inlet_temp_2": RegisterDef(
            address=1088,
            datatype=DataType.FLOAT,
            name="groundwater_inlet_temp_2",
            unit="°C",
            # B120
        ),
    }


def _additional_fault_registers() -> dict[str, RegisterDef]:
    """Additional fault / alarm status registers (not part of the main hp_sum_alarm)."""
    return {
        "fault_heat_source_circuit": RegisterDef(
            address=1680,
            datatype=DataType.UCHAR,
            name="fault_heat_source_circuit",
            # Official Navigator 10 table (2025-06-18): 0 ... Störung
            # (fault), 1 ... Keine Störung (no fault) - inverted against the
            # usual active-high convention. Siblings 1681-1683 document only
            # the 0/1 range without labels and stay raw until field captures
            # confirm their polarity.
            binary=True,
            last_verified="2026-10-29",
        ),
        "fault_heat_source_pressure_switch": RegisterDef(
            address=1681,
            datatype=DataType.UCHAR,
            name="fault_heat_source_pressure_switch",
            # iPump T / TERRA SWM specific
        ),
        "fault_charging_pump_1_intermediate": RegisterDef(
            address=1682,
            datatype=DataType.UCHAR,
            name="fault_charging_pump_1_intermediate",
            # M125
        ),
        "fault_charging_pump_2_intermediate": RegisterDef(
            address=1683,
            datatype=DataType.UCHAR,
            name="fault_charging_pump_2_intermediate",
            # M118
        ),
    }


def _external_pump_demand_registers() -> dict[str, RegisterDef]:
    """External demand / control of source pumps (mainly for SW/SWM models)."""
    return {
        "ext_demand_groundwater_pump_m15": RegisterDef(
            address=1714,
            datatype=DataType.UCHAR,
            name="ext_demand_groundwater_pump_m15",
            unit="%",
            writable=True,
            min_val=0,
            max_val=100,
            sentinel_values=(254,),
            last_verified="2026-07-10",
            # Groundwater pump M15 (SW/SWM/SW Twin) and brine/intermediate
            # circuit pump M16 (SW/SWM/SW Twin/SW Max). UCHAR per official doc.
        ),
        "ext_demand_groundwater_pump_m15_sw_max": RegisterDef(
            address=1715,
            datatype=DataType.UCHAR,
            name="ext_demand_groundwater_pump_m15_sw_max",
            unit="%",
            writable=True,
            min_val=0,
            max_val=100,
            sentinel_values=(254,),
            last_verified="2026-07-10",
            # Groundwater pump M15 on SW Max. UCHAR per official doc.
        ),
    }


def _power_limit_registers() -> dict[str, RegisterDef]:
    """Power limitation (Leistungsbegrenzung) – very useful for grid services / peak shaving."""
    return {
        "power_limit_hp": RegisterDef(
            address=4108,
            datatype=DataType.FLOAT,
            name="power_limit_hp",
            unit="kW",
            writable=True,
            # Leistungsbegrenzung Wärmepumpe (-1 = no limit)
        ),
        "power_limit_cascade": RegisterDef(
            address=4112,
            datatype=DataType.FLOAT,
            name="power_limit_cascade",
            unit="kW",
            writable=True,
            # Leistungsbegrenzung Kaskade
        ),
        "power_consumption_hp_smartfox": RegisterDef(
            address=4124,
            datatype=DataType.FLOAT,
            name="power_consumption_hp_smartfox",
            unit="kW",
            # Elektr. Gesamtleistung Wärmepumpe (Smartfox variant)
        ),
    }


def _booster_registers() -> dict[str, RegisterDef]:
    """Registers for Booster A + B (additional heat generators / 2nd stage).

    Covers temperatures, pumps, compressor status and combined fault/interlock states.
    """
    return {
        # --- Booster A ---
        "booster_fault": RegisterDef(
            address=4001,
            datatype=DataType.UCHAR,
            name="booster_fault",
            enum_options=BOOSTER_FAULT_OPTIONS,
            sentinel_values=(255,),
            last_verified="2026-07-10",
        ),
        "booster_interlock": RegisterDef(
            address=4002,
            datatype=DataType.UCHAR,
            name="booster_interlock",
        ),
        "booster_a_source_inlet_temp": RegisterDef(
            address=4010,
            datatype=DataType.FLOAT,
            name="booster_a_source_inlet_temp",
            unit="°C",
        ),
        "booster_a_source_outlet_temp": RegisterDef(
            address=4012,
            datatype=DataType.FLOAT,
            name="booster_a_source_outlet_temp",
            unit="°C",
        ),
        "booster_a_storage_temp": RegisterDef(
            address=4014,
            datatype=DataType.FLOAT,
            name="booster_a_storage_temp",
            unit="°C",
        ),
        "booster_a_flow_temp": RegisterDef(
            address=4016,
            datatype=DataType.FLOAT,
            name="booster_a_flow_temp",
            unit="°C",
        ),
        "booster_a_return_temp": RegisterDef(
            address=4018,
            datatype=DataType.FLOAT,
            name="booster_a_return_temp",
            unit="°C",
        ),
        "booster_a_source_pump": RegisterDef(
            address=4020,
            datatype=DataType.INT16,
            name="booster_a_source_pump",
            sentinel_values=(-32768, 65535, 255),
            unit="%",
            state_class="measurement",
            # WORD per official doc, -1 = off
        ),
        "booster_a_charging_pump": RegisterDef(
            address=4021,
            datatype=DataType.INT16,
            name="booster_a_charging_pump",
            sentinel_values=(-32768, 65535, 255),
            unit="%",
            state_class="measurement",
            # WORD per official doc, -1 = off
        ),
        "booster_a_compressor": RegisterDef(
            address=4022,
            datatype=DataType.UCHAR,
            name="booster_a_compressor",
        ),
        # --- Booster B ---
        "booster_b_source_inlet_temp": RegisterDef(
            address=4040,
            datatype=DataType.FLOAT,
            name="booster_b_source_inlet_temp",
            unit="°C",
        ),
        "booster_b_source_outlet_temp": RegisterDef(
            address=4042,
            datatype=DataType.FLOAT,
            name="booster_b_source_outlet_temp",
            unit="°C",
        ),
        "booster_b_storage_temp": RegisterDef(
            address=4044,
            datatype=DataType.FLOAT,
            name="booster_b_storage_temp",
            unit="°C",
        ),
        "booster_b_flow_temp": RegisterDef(
            address=4046,
            datatype=DataType.FLOAT,
            name="booster_b_flow_temp",
            unit="°C",
        ),
        "booster_b_return_temp": RegisterDef(
            address=4048,
            datatype=DataType.FLOAT,
            name="booster_b_return_temp",
            unit="°C",
        ),
        "booster_b_source_pump": RegisterDef(
            address=4050,
            datatype=DataType.INT16,
            name="booster_b_source_pump",
            sentinel_values=(-32768, 65535, 255),
            unit="%",
            state_class="measurement",
            # WORD per official doc, -1 = off
        ),
        "booster_b_charging_pump": RegisterDef(
            address=4051,
            datatype=DataType.INT16,
            name="booster_b_charging_pump",
            sentinel_values=(-32768, 65535, 255),
            unit="%",
            state_class="measurement",
            # WORD per official doc, -1 = off
        ),
        "booster_b_compressor": RegisterDef(
            address=4052,
            datatype=DataType.UCHAR,
            name="booster_b_compressor",
        ),
    }


def _more_cascade_registers() -> dict[str, RegisterDef]:
    """Additional cascade bivalence points (parallel / alternative)."""
    return {
        "cascade_bivalence_heating_parallel": RegisterDef(
            address=1226,
            datatype=DataType.INT16,
            name="cascade_bivalence_heating_parallel",
            unit="°C",
            writable=True,
            min_val=-40,
            max_val=40,
        ),
        "cascade_bivalence_heating_alternative": RegisterDef(
            address=1227,
            datatype=DataType.INT16,
            name="cascade_bivalence_heating_alternative",
            unit="°C",
            writable=True,
            min_val=-40,
            max_val=40,
        ),
        "cascade_bivalence_cooling_parallel": RegisterDef(
            address=1228,
            datatype=DataType.INT16,
            name="cascade_bivalence_cooling_parallel",
            unit="°C",
            writable=True,
            min_val=-40,
            max_val=40,
        ),
        "cascade_bivalence_cooling_alternative": RegisterDef(
            address=1229,
            datatype=DataType.INT16,
            name="cascade_bivalence_cooling_alternative",
            unit="°C",
            writable=True,
            min_val=-40,
            max_val=40,
        ),
        "cascade_bivalence_dhw_parallel": RegisterDef(
            address=1230,
            datatype=DataType.INT16,
            name="cascade_bivalence_dhw_parallel",
            unit="°C",
            writable=True,
            min_val=-40,
            max_val=40,
        ),
        "cascade_bivalence_dhw_alternative": RegisterDef(
            address=1231,
            datatype=DataType.INT16,
            name="cascade_bivalence_dhw_alternative",
            unit="°C",
            writable=True,
            min_val=-40,
            max_val=40,
        ),
    }


def _glt_registers() -> dict[str, RegisterDef]:
    return {
        "ext_outdoor_temp": RegisterDef(
            address=1690,
            datatype=DataType.FLOAT,
            name="ext_outdoor_temp",
            unit="°C",
            writable=True,
        ),
        "ext_humidity": RegisterDef(
            address=1692,
            datatype=DataType.FLOAT,
            name="ext_humidity",
            unit="%",
            writable=True,
            min_val=0,
            max_val=100,
            sentinel_values=(-1.0,),
            last_verified="2026-07-10",
        ),
        "ext_demand_temp_heating": RegisterDef(
            address=1694,
            datatype=DataType.UCHAR,
            name="ext_demand_temp_heating",
            unit="°C",
            writable=True,
            min_val=20,
            max_val=65,
            # 0 = no external demand source connected: Navigator 2.0 without
            # a GLT demand writer holds 0, which is never a valid setpoint
            # (idm-heatpump-hass issue #532 diagnostics, 2026-10).
            sentinel_values=(0,),
            eeprom_sensitive=True,
        ),
        "ext_demand_temp_cooling": RegisterDef(
            address=1695,
            datatype=DataType.UCHAR,
            name="ext_demand_temp_cooling",
            unit="°C",
            writable=True,
            min_val=10,
            max_val=25,
            # 0 = no external demand source connected (see heating above).
            sentinel_values=(0,),
            eeprom_sensitive=True,
        ),
        "glt_temp_demand_heating": RegisterDef(
            address=1696,
            datatype=DataType.FLOAT,
            name="glt_temp_demand_heating",
            unit="°C",
            writable=True,
            cyclic_required=True,
        ),
        "glt_temp_demand_cooling": RegisterDef(
            address=1698,
            datatype=DataType.FLOAT,
            name="glt_temp_demand_cooling",
            unit="°C",
            writable=True,
            cyclic_required=True,
        ),
        "demand_heating": RegisterDef(
            address=1710,
            datatype=DataType.BOOL,
            name="demand_heating",
            writable=True,
        ),
        "demand_cooling": RegisterDef(
            address=1711,
            datatype=DataType.BOOL,
            name="demand_cooling",
            writable=True,
        ),
        "demand_dhw_charging": RegisterDef(
            address=1712,
            datatype=DataType.BOOL,
            name="demand_dhw_charging",
            writable=True,
        ),
        "demand_onetime_dhw": RegisterDef(
            address=1713,
            datatype=DataType.BOOL,
            name="demand_onetime_dhw",
            writable=True,
        ),
        "glt_heat_storage_temp": RegisterDef(
            address=1716,
            datatype=DataType.FLOAT,
            name="glt_heat_storage_temp",
            unit="°C",
            writable=True,
        ),
        "glt_cold_storage_temp": RegisterDef(
            address=1718,
            datatype=DataType.FLOAT,
            name="glt_cold_storage_temp",
            unit="°C",
            writable=True,
        ),
        "glt_dhw_temp_bottom": RegisterDef(
            address=1720,
            datatype=DataType.FLOAT,
            name="glt_dhw_temp_bottom",
            unit="°C",
            writable=True,
        ),
        "glt_dhw_temp_top": RegisterDef(
            address=1722,
            datatype=DataType.FLOAT,
            name="glt_dhw_temp_top",
            unit="°C",
            writable=True,
        ),
    }


NAVIGATOR_17_REGISTER_SOURCE = "official_idm_modbus"
NAVIGATOR_17_REGISTER_SOURCE_VERSION = (
    "Modbus TCP Navigator 1.0/1.7 register table 2016-06-13 (ma_de_812049)"
)
# The PV block (74-82) and the power measurement (4122) were added to the 1.x
# firmware after the 2016 table was published; iDM support documents them as
# the same data points the shared 2.0/10/Pro family exposes at the same
# addresses. Older 1.x firmware rejects them, so the block is included only
# when the detection probe at address 74 responded.
NAVIGATOR_17_PV_SOURCE_VERSION = "iDM PV-signal Modbus TCP supplement to ma_de_812049 (post-2016)"
NAVIGATOR_17_HOLDING_SOURCE_VERSION = (
    "RW holding table of ma_de_812049 Rev.1 (2016-06-13), read/write confirmed"
    " by FHEM capture (idm-heatpump-hass#319, 2026-09)"
)
NAVIGATOR_17_COIL_SOURCE_VERSION = (
    "Coil table of ma_de_812049 Rev.1 (2016-06-13), read confirmed by FHEM"
    " capture (idm-heatpump-hass#319, 2026-09)"
)


def _navigator_17_register(
    address: int,
    datatype: DataType,
    name: str,
    **kwargs: Any,
) -> RegisterDef:
    """Build a Navigator 1.7 register with family-wide metadata pre-filled."""
    return RegisterDef(
        address=address,
        datatype=datatype,
        name=name,
        source=NAVIGATOR_17_REGISTER_SOURCE,
        source_version=NAVIGATOR_17_REGISTER_SOURCE_VERSION,
        supported_models=(MODEL_NAVIGATOR_17,),
        **kwargs,
    )


def _navigator_17_registers(
    *,
    has_pv: bool = False,
    power_meter_register_type: RegisterType | None = None,
) -> dict[str, RegisterDef]:
    """Register map for the Navigator 1.0/1.7 protocol family.

    Source: official iDM Modbus TCP documentation for Navigator 1.0/1.7
    (ma_de_812049 Rev.1, register table dated 2016-06-13). The 1.x family
    uses a completely different layout from Navigator 2.0/10/Pro; in
    particular the meaning of the FLOAT block from address 1000 differs
    register by register (for example 1002 is the heat-pump flow
    temperature, not the averaged outdoor temperature, and 1046 is the
    humidity sensor). Never reuse the shared 2.0/10/Pro definitions for
    these addresses.

    The FC04 input blocks (FLOAT values from 1000, status words from 1500)
    are read-only. The FC03/FC06 holding block from 2000 carries the
    official RW parameter table (system mode, per-circuit operating modes,
    room/flow setpoints, heating curves, limits, bivalence points, solar
    mode, DHW setpoint); every holding register is EEPROM-sensitive per the
    official warning (300 000 write cycles per register, identical values
    are not rewritten). The per-circuit parameters reuse the shared
    family's register names because ranges and semantics are identical —
    the 2.0/10/Pro holding block is the direct successor of this table.
    The FC01/FC05 coil block from 3000 (Störung quittieren, Anforderung
    Vorrangladung) is mapped as write-only COIL commands since 2.5.0
    (readable status coils were removed in 2.13.0 — they are momentary
    command bits, not state); reading and writing them needs a transport
    implementing IdmCoilTransportExtension. When the detection probe at address 74 responded
    (``has_pv``), the post-2016 PV supplement is included: the writable
    PV/energy-management registers (74/76/78/82, mirroring the shared
    family's volatile writes) and the read-only power measurement at 4122.
    """
    regs: dict[str, RegisterDef] = {}

    # FC04 input block from 1000: FLOAT values, low word first.
    float_specs: list[tuple[int, str, str | None]] = [
        (1000, "outdoor_temp", "°C"),  # Aussentemperatur
        (1002, "hp_flow_temp", "°C"),  # Wärmepumpen Vorlauftemperatur
        (1004, "hgl_flow_temp", "°C"),  # HGL Vorlauftemperatur
        (1006, "heat_source_outlet_temp", "°C"),  # Wärmequellenaustrittstemperatur
        # WP-Rücklauftemperatur / Wärmespeichertemperatur (one data point)
        (1008, "storage_temp", "°C"),
        (1010, "cold_storage_temp", "°C"),  # Kältespeichertemperatur
        (1012, "dhw_temp", "°C"),  # Trinkwassererwärmertemperatur
        (1014, "dhw_tapping_temp", "°C"),  # Frischwasserzapftemperatur
        (1044, "hot_gas_temp", "°C"),  # Heissgastemperatur
        (1046, "humidity_sensor", "%"),  # Feuchtesensor
        (1048, "air_intake_temp", "°C"),  # Luftansaugtemperatur
        (1050, "air_heat_exchanger_temp", "°C"),  # Luftwärmetauschertemperatur
        (1052, "solar_collector_temp", "°C"),  # Solar Kollektortemperatur
        (1054, "solar_charging_temp", "°C"),  # Solar Ladetemperatur
        (1056, "solar_collector_return_temp", "°C"),  # Solar Kollektorrücklauftemperatur
        # Solar Wärmequellenreferenz-/Pooltemperatur
        (1058, "solar_pool_temp", "°C"),
        (1060, "outdoor_temp_avg", "°C"),  # Gemittelte Aussentemperatur
        (1062, "heat_source_inlet_temp", "°C"),  # Wärmequelleneintrittstemperatur
        (1064, "isc_cooling_charge_temp", "°C"),  # ISC Ladefühler Kühlen
        (1066, "isc_recooling_temp", "°C"),  # ISC Rückkühlfühler
    ]
    for address, name, unit in float_specs:
        regs[name] = _navigator_17_register(address, DataType.FLOAT, name, unit=unit)

    # Heating-circuit A-G flow temperatures (1016-1028) and room-device
    # temperatures (1030-1042), two registers per value.
    for idx, letter in enumerate("abcdefg"):
        regs[f"hc_{letter}_flow_temp"] = _navigator_17_register(
            1016 + idx * 2, DataType.FLOAT, f"hc_{letter}_flow_temp", unit="°C"
        )
        # Raumgerät temperature of heating circuit A-G
        regs[f"hc_{letter}_room_device_temp"] = _navigator_17_register(
            1030 + idx * 2, DataType.FLOAT, f"hc_{letter}_room_device_temp", unit="°C"
        )

    # Thermal power values (kW, instantaneous).
    regs["thermal_power_hp_flow"] = _navigator_17_register(
        1068, DataType.FLOAT, "thermal_power_hp_flow", unit="kW", state_class="measurement"
    )
    regs["thermal_power_hgl_flow"] = _navigator_17_register(
        1070, DataType.FLOAT, "thermal_power_hgl_flow", unit="kW", state_class="measurement"
    )
    # Wärmemenge Momentanleistung
    regs["thermal_power_total"] = _navigator_17_register(
        1072, DataType.FLOAT, "thermal_power_total", unit="kW", state_class="measurement"
    )
    regs["thermal_power_solar"] = _navigator_17_register(
        1074, DataType.FLOAT, "thermal_power_solar", unit="kW", state_class="measurement"
    )

    # Heat meters (kWh, cumulative).
    regs["energy_total"] = _navigator_17_register(
        1076, DataType.FLOAT, "energy_total", unit="kWh", state_class="total_increasing"
    )
    regs["energy_heating"] = _navigator_17_register(
        1078, DataType.FLOAT, "energy_heating", unit="kWh", state_class="total_increasing"
    )
    regs["energy_hgl"] = _navigator_17_register(
        1080, DataType.FLOAT, "energy_hgl", unit="kWh", state_class="total_increasing"
    )
    regs["energy_cooling"] = _navigator_17_register(
        1082, DataType.FLOAT, "energy_cooling", unit="kWh", state_class="total_increasing"
    )
    regs["energy_solar"] = _navigator_17_register(
        1084, DataType.FLOAT, "energy_solar", unit="kWh", state_class="total_increasing"
    )
    # Summe Durchflussmengenzähler Grundwasserpumpe; the volume unit is not
    # documented, so the value is exposed without one.
    regs["groundwater_pump_flow_total"] = _navigator_17_register(
        1086, DataType.FLOAT, "groundwater_pump_flow_total", state_class="total_increasing"
    )
    # Betriebsstundenzähler Wärmequellenpumpe
    regs["heat_source_pump_operating_hours"] = _navigator_17_register(
        1088,
        DataType.FLOAT,
        "heat_source_pump_operating_hours",
        unit="h",
        state_class="total_increasing",
    )

    # FC04 input block from 1500: UINT16 status words.
    regs["error_number"] = _navigator_17_register(
        1500,
        DataType.UINT16,
        "error_number",  # Aktuelle Störungsnummer
    )
    # UCHAR per the 1.x table: firmwares return the mode byte doubled into
    # both bytes of the word (a value of 1 arrives as 0x0101), so the low
    # byte must be masked off instead of decoding the whole word.
    regs["hp_operating_mode"] = _navigator_17_register(
        1501,
        DataType.UCHAR,
        "hp_operating_mode",
        enum_options=HP_OPERATING_MODE_OPTIONS,
    )
    # The status words from 1502 on carry their documented MIN/MAX ranges so
    # consumers can reject garbage: Rev.0-era 1.x firmware (documented up to
    # 1501) answers these addresses with uninitialized memory instead of an
    # Illegal Data Address rejection (observed on N1.MLj,
    # idm-heatpump-hass issue #364).
    for idx, letter in enumerate("abcdefg"):
        # Status Heizkreis A-G: 0-2.
        regs[f"hc_{letter}_status"] = _navigator_17_register(
            1502 + idx, DataType.UINT16, f"hc_{letter}_status", min_val=0, max_val=2
        )
    for idx in range(1, 5):
        # Status Verdichter 1-4: 0 = off, 1 = on. Named like the shared
        # family's compressor_status_N so consumers reuse translations and
        # binary metadata.
        regs[f"compressor_status_{idx}"] = _navigator_17_register(
            1508 + idx,
            DataType.UINT16,
            f"compressor_status_{idx}",
            binary=True,
            min_val=0,
            max_val=1,
        )
    # Pump statuses share the documented 0/1/2 value set.
    pump_specs: list[tuple[int, str]] = [
        (1513, "charging_pump_status"),  # Ladepumpe
        (1514, "heat_source_pump_status"),  # Wärmequellenpumpe
        (1515, "intermediate_circuit_pump_status"),  # Zwischenkreispumpe
        (1516, "isc_cold_storage_pump_status"),  # ISC Kältespeicherpumpe
        (1517, "isc_recooling_pump_status"),  # ISC Rückkühlpumpe
    ]
    for address, name in pump_specs:
        regs[name] = _navigator_17_register(
            address,
            DataType.UINT16,
            name,
            enum_options=PUMP_STATUS_OPTIONS,
            min_val=min(PUMP_STATUS_OPTIONS),
            max_val=max(PUMP_STATUS_OPTIONS),
        )
    # Laufende Verdichterstufen (counts 0-12).
    regs["compressor_stages_heating"] = _navigator_17_register(
        1518, DataType.UINT16, "compressor_stages_heating", min_val=0, max_val=12
    )
    regs["compressor_stages_cooling"] = _navigator_17_register(
        1519, DataType.UINT16, "compressor_stages_cooling", min_val=0, max_val=12
    )
    # Laufende Verdichterstufen Vorrang gesamt (DHW priority, 0-12).
    regs["compressor_stages_dhw"] = _navigator_17_register(
        1520, DataType.UINT16, "compressor_stages_dhw", min_val=0, max_val=12
    )
    # Betriebsart Kaskade / Solar / Smart Grid / IDM Systemkühlung (ISC).
    # Rev.1 documents the ranges but no value meanings, so they stay plain
    # numbers bounded by the documented MIN/MAX.
    regs["cascade_mode"] = _navigator_17_register(
        1521, DataType.UINT16, "cascade_mode", min_val=0, max_val=8
    )
    regs["solar_mode"] = _navigator_17_register(
        1522, DataType.UINT16, "solar_mode", min_val=0, max_val=17
    )
    regs["smart_grid_status"] = _navigator_17_register(
        1523, DataType.UINT16, "smart_grid_status", min_val=0, max_val=3
    )
    regs["isc_mode"] = _navigator_17_register(
        1524, DataType.UINT16, "isc_mode", min_val=0, max_val=8
    )

    # FC03/FC06 holding block from 2000: the complete RW parameter table of
    # ma_de_812049 Rev.1 (system mode, per-circuit modes, room/flow
    # setpoints, heating curves, limits, bivalence points, solar mode, DHW
    # setpoint). The operating modes were additionally confirmed by a
    # working FHEM configuration against a real Navigator 1.7
    # (idm-heatpump-hass issue #319, September 2026), including daily writes
    # of 2000/2002 and plausible float reads at 2016/2030 (the documented
    # defaults 22/18). The 2000-block floats follow the map-wide low-word-
    # first rule, which section 3.1 of the official document states
    # explicitly (Reg_L first, Reg_H second). Per-circuit parameters reuse
    # the shared family's names: the official ranges are identical, so
    # consumers get the shared metadata for free. The system/circuit/solar
    # modes carry their own names and enum tables because their value sets
    # differ from the shared family. Every register here is writable and
    # EEPROM-sensitive: the official document allows at most 300 000 write
    # cycles per register and skips identical values.
    def _holding(
        address: int,
        datatype: DataType,
        name: str,
        **kwargs: Any,
    ) -> RegisterDef:
        return RegisterDef(
            address=address,
            datatype=datatype,
            name=name,
            writable=True,
            register_type=RegisterType.HOLDING,
            source=NAVIGATOR_17_REGISTER_SOURCE,
            source_version=NAVIGATOR_17_HOLDING_SOURCE_VERSION,
            supported_models=(MODEL_NAVIGATOR_17,),
            eeprom_sensitive=True,
            last_verified="2026-09-24",
            **kwargs,
        )

    # Enum modes: Betriebsart System (PROG0) 2000, Betriebsart Heizkreis
    # A-G (HKA01-HKG01) 2002-2014, Betriebsart Solar (SC002) 2150.
    for address, name, options in [
        (2000, "system_mode_17", SYSTEM_MODE_17_OPTIONS),
        *(
            (2002 + idx * 2, f"hc_{letter}_operating_mode", HC_OPERATING_MODE_17_OPTIONS)
            for idx, letter in enumerate("abcdefg")
        ),
        (2150, "solar_operating_mode_17", SOLAR_OPERATING_MODE_17_OPTIONS),
    ]:
        regs[name] = _holding(
            address,
            DataType.UINT16,
            name,
            enum_options=options,
            min_val=min(options),
            max_val=max(options),
        )

    # Word-sized parameters: Heizgrenze (HKA08) 2058-2070, Sollvorlauftemperatur
    # Heizen for constant-flow circuits (HKA03) 2072-2084, Kühlgrenze (HKA58)
    # 2114-2126, Sollvorlauftemperatur Kühlen (HKA53) 2128-2140, externe
    # Anforderungstemperaturen (PH003/PC004) 2142/2144. The official table
    # types them as UCHAR; a whole register is reserved per value
    # (2-register spacing), and the FHEM capture read clean small values, so
    # they map as UINT16. FW030 at 2152 is deliberately absent: it is a float
    # pair (see below).
    for address, name, min_val, max_val in [
        *(
            (2058 + idx * 2, f"hc_{letter}_heating_limit", 0, 50)
            for idx, letter in enumerate("abcdefg")
        ),
        *(
            (2072 + idx * 2, f"hc_{letter}_setpoint_flow_constant", 20, 90)
            for idx, letter in enumerate("abcdefg")
        ),
        *(
            (2114 + idx * 2, f"hc_{letter}_cooling_limit", 0, 36)
            for idx, letter in enumerate("abcdefg")
        ),
        *(
            (2128 + idx * 2, f"hc_{letter}_setpoint_flow_cooling", 8, 30)
            for idx, letter in enumerate("abcdefg")
        ),
        (2142, "external_demand_temp_heating", 20, 65),
        (2144, "external_demand_temp_cooling", 10, 25),
    ]:
        regs[name] = _holding(
            address,
            DataType.UINT16,
            name,
            unit="°C",
            min_val=min_val,
            max_val=max_val,
        )

    # Frischwasser-Solltemperatur (FW030) 2152. The Rev.1 table types it as a
    # single-byte value like the other word parameters above, but a hardware
    # capture on firmware N1.MLj (idm-heatpump-hass issue #364, September
    # 2026) proved the firmware-specific exception: 2152/2153 answer
    # (0, 0x4238), which is exactly 46.0 °C as an IEEE-754 float, low word
    # first — matching the Frischwasser-Solltemperatur shown on the
    # controller. Reading 2152 as a word yields 0, and moving the setpoint on
    # the controller or writing it over Modbus changes the pair accordingly,
    # in both directions. FW030 therefore maps as a float spanning 2152-2153;
    # the address after it (2154) times out and stays unused.
    regs["dhw_setpoint"] = _holding(
        2152,
        DataType.FLOAT,
        "dhw_setpoint",
        unit="°C",
        min_val=35.0,
        max_val=60.0,
    )

    # Float parameters (low word first): Raumsolltemperatur Heizen Normal
    # (HKA04) 2016-2028 and ECO (HKA05) 2030-2042, Heizkurve (HKA10)
    # 2044-2056, Raumsolltemperatur Kühlen Normal (HKA50) 2086-2098 and ECO
    # (HKA51) 2100-2112.
    for address, name, min_value, max_value, unit, extra in [
        *(
            (2016 + idx * 2, f"hc_{letter}_room_setpoint_heat_normal", 15.0, 30.0, "°C", {})
            for idx, letter in enumerate("abcdefg")
        ),
        *(
            (2030 + idx * 2, f"hc_{letter}_room_setpoint_heat_eco", 10.0, 25.0, "°C", {})
            for idx, letter in enumerate("abcdefg")
        ),
        *(
            # Controller precision 0.05: the capture on firmware N1.MLj
            # (idm-heatpump-hass issue #364) shows 0.35, off the old 0.1
            # hint grid, and the controller UI steps by 0.05.
            (2044 + idx * 2, f"hc_{letter}_heating_curve", 0.1, 3.5, None, {"step": 0.05})
            for idx, letter in enumerate("abcdefg")
        ),
        *(
            (2086 + idx * 2, f"hc_{letter}_room_setpoint_cool_normal", 15.0, 30.0, "°C", {})
            for idx, letter in enumerate("abcdefg")
        ),
        *(
            (2100 + idx * 2, f"hc_{letter}_room_setpoint_cool_eco", 15.0, 30.0, "°C", {})
            for idx, letter in enumerate("abcdefg")
        ),
    ]:
        regs[name] = _holding(
            address,
            DataType.FLOAT,
            name,
            unit=unit,
            min_val=min_value,
            max_val=max_value,
            **extra,
        )

    # Signed words: Bivalenzpunkt 1/2 (BV002/BV003) 2146/2148, -20..20 °C.
    for address, name in ((2146, "bivalence_point_1_17"), (2148, "bivalence_point_2_17")):
        regs[name] = _holding(
            address,
            DataType.INT16,
            name,
            unit="°C",
            min_val=-20,
            max_val=20,
        )

    # FC01/FC05 coil block from 3000 (ma_de_812049 Rev.1): Störungsmeldung
    # quittieren (3000) and Anforderung Vorrangladung (3003). c3000
    # deliberately reuses the shared family's ``error_acknowledge`` name —
    # the action (a write-only acknowledge pulse) is identical, and consumers
    # (the Home Assistant acknowledge button) resolve it by name on both
    # families. c3003 carries the ``_17`` suffix instead, because the shared
    # family's identically named demand registers are writable GLT demand
    # *inputs* — different semantics must not share a name.
    #
    # The coils are momentary command bits, not status signals: the
    # controller executes a request the moment the bit is set and the bit
    # immediately falls back to 0 (idm-heatpump-hass issue #319, verified on
    # real 1.7 hardware). Anforderung Heizen/Kühlen (3001/3002) are therefore
    # not mapped at all — requesting heating or cooling is what the
    # operating-mode holding registers are for. c3003 is documented
    # read/write (Vorrangladung anfordern — the 1.x "DHW boost" bit, written
    # daily by a working FHEM configuration, idm-heatpump-hass issue #319)
    # and becomes a write-only command here: the integration's button writes
    # ON exactly once, and nothing may ever write 0 to a running demand.
    coil_specs: list[tuple[int, str]] = [
        (3000, "error_acknowledge"),
        (3003, "demand_dhw_17"),
    ]
    for address, name in coil_specs:
        regs[name] = RegisterDef(
            address=address,
            datatype=DataType.BOOL,
            register_type=RegisterType.COIL,
            binary=True,
            name=name,
            source=NAVIGATOR_17_REGISTER_SOURCE,
            source_version=NAVIGATOR_17_COIL_SOURCE_VERSION,
            supported_models=(MODEL_NAVIGATOR_17,),
            writable=True,
            write_only=True,
        )

    if has_pv:
        # Post-2016 PV supplement (see NAVIGATOR_17_PV_SOURCE_VERSION). The
        # data points and semantics match the shared family's PV block at the
        # same addresses; the writes are volatile GLT values like there.
        pv_specs: list[tuple[int, str]] = [
            (74, "pv_surplus"),
            (76, "electric_heater_power"),
            (78, "pv_production"),
            (82, "house_consumption"),
        ]
        for address, name in pv_specs:
            regs[name] = RegisterDef(
                address=address,
                datatype=DataType.FLOAT,
                name=name,
                unit="kW",
                writable=True,
                source=NAVIGATOR_17_REGISTER_SOURCE,
                source_version=NAVIGATOR_17_PV_SOURCE_VERSION,
                supported_models=(MODEL_NAVIGATOR_17,),
            )

    if has_pv or power_meter_register_type is not None:
        # Firmware without the PV block can still serve the power measurement,
        # on some units only as a holding register (FC03).
        regs["power_consumption_hp"] = RegisterDef(
            address=4122,
            datatype=DataType.FLOAT,
            name="power_consumption_hp",
            unit="kW",
            state_class="measurement",
            source=NAVIGATOR_17_REGISTER_SOURCE,
            source_version=NAVIGATOR_17_PV_SOURCE_VERSION,
            supported_models=(MODEL_NAVIGATOR_17,),
            register_type=power_meter_register_type or RegisterType.INPUT,
        )

    return regs


def get_heating_circuit_registers(
    circuit_letter: str,
) -> dict[str, RegisterDef]:
    """Return all registers for a specific heating circuit (A-G).

    Circuit index: A=0, B=1, C=2, D=3, E=4, F=5, G=6
    """
    idx = ord(circuit_letter.upper()) - ord("A")
    if not (0 <= idx <= 6):
        raise ValueError(f"Invalid circuit letter: {circuit_letter}")
    c = circuit_letter.lower()
    regs: dict[str, RegisterDef] = {}

    regs[f"hc_{c}_flow_temp"] = RegisterDef(
        address=1350 + idx * 2,
        datatype=DataType.FLOAT,
        name=f"hc_{c}_flow_temp",
        unit="°C",
    )
    regs[f"hc_{c}_room_temp"] = RegisterDef(
        address=1364 + idx * 2,
        datatype=DataType.FLOAT,
        name=f"hc_{c}_room_temp",
        unit="°C",
    )
    regs[f"hc_{c}_setpoint_flow_temp"] = RegisterDef(
        address=1378 + idx * 2,
        datatype=DataType.FLOAT,
        name=f"hc_{c}_setpoint_flow_temp",
        unit="°C",
    )
    regs[f"hc_{c}_mode"] = RegisterDef(
        address=1393 + idx,
        datatype=DataType.UCHAR,
        name=f"hc_{c}_mode",
        writable=True,
        min_val=0,
        max_val=5,
        enum_options=CIRCUIT_MODE_OPTIONS,
        eeprom_sensitive=True,
        exclude_from_write={255},
    )
    regs[f"hc_{c}_room_setpoint_heat_normal"] = RegisterDef(
        address=1401 + idx * 2,
        datatype=DataType.FLOAT,
        name=f"hc_{c}_room_setpoint_heat_normal",
        unit="°C",
        writable=True,
        min_val=15,
        max_val=30,
        eeprom_sensitive=True,
    )
    regs[f"hc_{c}_room_setpoint_heat_eco"] = RegisterDef(
        address=1415 + idx * 2,
        datatype=DataType.FLOAT,
        name=f"hc_{c}_room_setpoint_heat_eco",
        unit="°C",
        writable=True,
        min_val=10,
        max_val=25,
        eeprom_sensitive=True,
    )
    regs[f"hc_{c}_heating_curve"] = RegisterDef(
        address=1429 + idx * 2,
        datatype=DataType.FLOAT,
        name=f"hc_{c}_heating_curve",
        writable=True,
        min_val=0.1,
        max_val=3.5,
        step=0.05,  # Controller UI precision; see Register-Metadata.md.
        eeprom_sensitive=True,
    )
    regs[f"hc_{c}_heating_limit"] = RegisterDef(
        address=1442 + idx,
        datatype=DataType.UCHAR,
        name=f"hc_{c}_heating_limit",
        unit="°C",
        writable=True,
        min_val=0,
        max_val=50,
        eeprom_sensitive=True,
    )
    regs[f"hc_{c}_setpoint_flow_constant"] = RegisterDef(
        address=1449 + idx,
        datatype=DataType.UCHAR,
        name=f"hc_{c}_setpoint_flow_constant",
        unit="°C",
        writable=True,
        min_val=20,
        max_val=90,
        eeprom_sensitive=True,
    )
    regs[f"hc_{c}_room_setpoint_cool_normal"] = RegisterDef(
        address=1457 + idx * 2,
        datatype=DataType.FLOAT,
        name=f"hc_{c}_room_setpoint_cool_normal",
        unit="°C",
        writable=True,
        min_val=15,
        max_val=30,
        # 0.0 = cooling not configured for this circuit: the controller fills
        # the pair with the "no value" zero instead of the FLOAT -1.0 pattern
        # (idm-heatpump-hass issue #532 diagnostics, 2026-10).
        sentinel_values=(0.0,),
        eeprom_sensitive=True,
    )
    regs[f"hc_{c}_room_setpoint_cool_eco"] = RegisterDef(
        address=1471 + idx * 2,
        datatype=DataType.FLOAT,
        name=f"hc_{c}_room_setpoint_cool_eco",
        unit="°C",
        writable=True,
        min_val=15,
        max_val=30,
        # 0.0 = cooling not configured for this circuit (see normal above).
        sentinel_values=(0.0,),
        eeprom_sensitive=True,
    )
    regs[f"hc_{c}_cooling_limit"] = RegisterDef(
        address=1484 + idx,
        datatype=DataType.UCHAR,
        name=f"hc_{c}_cooling_limit",
        unit="°C",
        writable=True,
        min_val=0,
        max_val=36,
        eeprom_sensitive=True,
    )
    regs[f"hc_{c}_setpoint_flow_cooling"] = RegisterDef(
        address=1491 + idx,
        datatype=DataType.UCHAR,
        name=f"hc_{c}_setpoint_flow_cooling",
        unit="°C",
        writable=True,
        min_val=8,
        max_val=30,
        eeprom_sensitive=True,
    )
    regs[f"hc_{c}_active_mode"] = RegisterDef(
        address=1498 + idx,
        datatype=DataType.UCHAR,
        name=f"hc_{c}_active_mode",
        enum_options=ACTIVE_HC_MODE_OPTIONS,
    )
    regs[f"hc_{c}_parallel_shift"] = RegisterDef(
        address=1505 + idx,
        datatype=DataType.UCHAR,
        name=f"hc_{c}_parallel_shift",
        unit="°C",
        writable=True,
        min_val=0,
        max_val=30,
        eeprom_sensitive=True,
    )
    regs[f"hc_{c}_ext_room_temp"] = RegisterDef(
        address=1650 + idx * 2,
        datatype=DataType.FLOAT,
        name=f"hc_{c}_ext_room_temp",
        unit="°C",
        writable=True,
        min_val=15,
        max_val=30,
        sentinel_values=(-1.0,),
        last_verified="2026-07-10",
    )

    return regs


def get_zone_module_registers(
    zone_index: int,
    room_count: int = 6,
) -> dict[str, RegisterDef]:
    """Return all registers for a specific zone module (1-10).

    Each zone module supports up to 8 rooms (1-8). Current Navigator 10
    hardware ships with 6 rooms per module, but older IDM zone modules
    expose up to 8 rooms and use the same base + 7-register layout.
    Zone module base addresses: 2000, 2065, 2130, 2195, 2260, 2325, 2390, 2455, 2520, 2585
    (65 addresses apart; registers used per module: base .. base+57).

    Room register layout (verified against the official Navigator 10 doc):
    each room occupies 7 registers starting at base+2, e.g. zone module 1:
    room 1 = 2002/2004/2006/2007/2008, room 2 = 2009/2011/2013/2014/2015, ...
    """
    if not (1 <= zone_index <= 10):
        raise ValueError(f"Zone index must be 1-10, got {zone_index}")
    if not (1 <= room_count <= MAX_ROOMS_PER_ZONE):
        raise ValueError(f"Room count must be 1-{MAX_ROOMS_PER_ZONE}, got {room_count}")

    base = 2000 + (zone_index - 1) * 65
    z = zone_index
    regs: dict[str, RegisterDef] = {}

    regs[f"zm{z}_mode_heat_cool"] = RegisterDef(
        address=base,
        datatype=DataType.UCHAR,
        name=f"zm{z}_mode_heat_cool",
        enum_options=ZONE_MODULE_MODE_OPTIONS,
    )
    regs[f"zm{z}_dehumidification"] = RegisterDef(
        address=base + 1,
        datatype=DataType.UCHAR,
        name=f"zm{z}_dehumidification",
    )

    for room in range(1, room_count + 1):
        room_base = base + 2 + (room - 1) * 7
        regs[f"zm{z}_room{room}_temp"] = RegisterDef(
            address=room_base,
            datatype=DataType.FLOAT,
            name=f"zm{z}_room{room}_temp",
            unit="°C",
            writable=True,
            min_val=15,
            max_val=30,
            # RW when using external (GLT) room sensors, RO with iDM sensors
        )
        regs[f"zm{z}_room{room}_setpoint"] = RegisterDef(
            address=room_base + 2,
            datatype=DataType.FLOAT,
            name=f"zm{z}_room{room}_setpoint",
            unit="°C",
            writable=True,
            step=0.5,
            # NAV10 manual p. 20: 0.5 °C steps; min/max columns are blank.
        )
        regs[f"zm{z}_room{room}_humidity"] = RegisterDef(
            address=room_base + 4,
            datatype=DataType.UCHAR,
            name=f"zm{z}_room{room}_humidity",
            unit="%",
            writable=True,
            min_val=0,
            max_val=100,
            # RW when using external (GLT) room sensors, RO with iDM sensors
        )
        regs[f"zm{z}_room{room}_mode"] = RegisterDef(
            address=room_base + 5,
            datatype=DataType.UCHAR,
            name=f"zm{z}_room{room}_mode",
            writable=True,
            min_val=0,
            max_val=4,
            enum_options=ROOM_MODE_OPTIONS,
        )
        regs[f"zm{z}_room{room}_relay"] = RegisterDef(
            address=room_base + 6,
            datatype=DataType.UCHAR,
            name=f"zm{z}_room{room}_relay",
            binary=True,
        )

    return regs


def get_detection_registers() -> list[RegisterDef]:
    """Return registers used for model/capability detection probing."""
    regs: list[RegisterDef] = [
        RegisterDef(
            address=1000,
            datatype=DataType.FLOAT,
            name="detect_outdoor_temp",
        ),
    ]
    for i in range(7):
        regs.append(
            RegisterDef(
                address=1350 + i * 2,
                datatype=DataType.FLOAT,
                name=f"detect_hc_{chr(65 + i).lower()}_flow_temp",
            )
        )
    regs.extend(
        [
            RegisterDef(
                address=1850,
                datatype=DataType.FLOAT,
                name="detect_solar",
            ),
            RegisterDef(
                address=1870,
                datatype=DataType.FLOAT,
                name="detect_isc",
            ),
            RegisterDef(
                address=74,
                datatype=DataType.FLOAT,
                name="detect_pv",
            ),
            RegisterDef(
                address=1147,
                datatype=DataType.UCHAR,
                name="detect_cascade",
            ),
        ]
    )
    for zm in range(10):
        regs.append(
            RegisterDef(
                address=2000 + zm * 65,
                datatype=DataType.UCHAR,
                name=f"detect_zm{zm + 1}",
            )
        )
    return regs


def _navigator_10_only(registers: dict[str, RegisterDef]) -> dict[str, RegisterDef]:
    """Stamp a block that ``build_register_map`` includes for Navigator 10 only.

    The builder excludes these blocks for every other detected model because
    those controllers answer the addresses with Illegal Data Address, so the
    per-register ``supported_models`` metadata has to say the same thing
    instead of the all-models default.
    """
    return {
        key: replace(reg, supported_models=(MODEL_NAVIGATOR_10,)) for key, reg in registers.items()
    }


def _build_register_map_impl(
    model_info: IdmModelInfo | None,
    circuits: list[str] | None,
    zone_modules: int,
    rooms_per_zone: int,
) -> dict[str, RegisterDef]:
    """Actual register map builder (uncached)."""
    if circuits is not None:
        invalid = [
            c
            for c in circuits
            if not isinstance(c, str) or len(c) != 1 or c.upper() not in "ABCDEFG"
        ]
        if invalid:
            raise ValueError(f"Invalid heating circuit letters: {invalid}")
    if not (0 <= zone_modules <= 10):
        raise ValueError(f"zone_modules must be 0-10, got {zone_modules}")
    if not (1 <= rooms_per_zone <= MAX_ROOMS_PER_ZONE):
        raise ValueError(f"rooms_per_zone must be 1-{MAX_ROOMS_PER_ZONE}, got {rooms_per_zone}")

    if model_info is not None and model_info.model_name == MODEL_NAVIGATOR_17:
        # Navigator 1.7 is a separate protocol family with its own official
        # register table. The shared 2.0/10/Pro families must never be applied
        # to it: most shared addresses are rejected with Illegal Data Address
        # and the low input block carries different data points. The PV
        # supplement is included only when the probe at address 74 responded.
        return _navigator_17_registers(
            has_pv=model_info.has_pv,
            power_meter_register_type=model_info.power_meter_register_type,
        )

    all_regs: dict[str, RegisterDef] = {}

    all_regs.update(_system_registers())
    all_regs.update(_hp_status_registers())
    all_regs.update(_energy_registers())

    # Preserve the complete map for callers without detection data. Once a
    # model has been detected, do not poll Navigator 10-only addresses on
    # older controllers: they respond with Modbus "Illegal Data Address".
    include_navigator_10 = model_info is None or model_info.model_name == MODEL_NAVIGATOR_10
    if include_navigator_10:
        all_regs.update(_navigator_10_only(_heat_sink_registers()))
        all_regs.update(_navigator_10_only(_groundwater_registers()))
        all_regs.update(_navigator_10_only(_additional_fault_registers()))
        all_regs.update(_navigator_10_only(_external_pump_demand_registers()))
        all_regs.update(_navigator_10_only(_power_limit_registers()))
        all_regs.update(_navigator_10_only(_booster_registers()))

    active_circuits: list[str]
    num_zones: int

    if model_info is not None:
        active_circuits = model_info.active_heating_circuits
        num_zones = model_info.zone_modules

        if model_info.has_cascade:
            all_regs.update(_cascade_registers())
            all_regs.update(_more_cascade_registers())
        if model_info.has_solar:
            all_regs.update(_solar_registers())
        if model_info.has_isc:
            all_regs.update(_isc_registers())
        if model_info.has_pv:
            all_regs.update(_pv_registers())
    else:
        active_circuits = circuits or list("ABCDEFG")
        num_zones = zone_modules

        # Without model_info, include all optional register blocks.
        # hide_unused_registers in the HA integration handles availability.
        all_regs.update(_solar_registers())
        all_regs.update(_isc_registers())
        all_regs.update(_pv_registers())
        all_regs.update(_cascade_registers())
        all_regs.update(_more_cascade_registers())

    for letter in active_circuits:
        try:
            all_regs.update(get_heating_circuit_registers(letter))
        except ValueError:
            continue

    for z in range(1, num_zones + 1):
        try:
            all_regs.update(get_zone_module_registers(z, rooms_per_zone))
        except ValueError:
            continue

    all_regs.update(_glt_registers())

    all_regs["error_acknowledge"] = RegisterDef(
        address=1999,
        datatype=DataType.UCHAR,
        name="error_acknowledge",
        writable=True,
        write_only=True,
    )
    all_regs["humidity_sensor"] = RegisterDef(
        address=1392,
        datatype=DataType.FLOAT,
        name="humidity_sensor",
        unit="%",
        min_val=0,
        max_val=100,
        state_class="measurement",
        sentinel_values=(-1.0,),
        last_verified="2026-07-10",
    )

    return all_regs


@functools.lru_cache(maxsize=64)
def _build_register_map_cached(
    model_key: tuple[Any, ...],
    circuits_key: tuple[str, ...] | None,
    zone_modules: int,
    rooms_per_zone: int,
) -> dict[str, RegisterDef]:
    """Cached register map builder.

    The cache key is fully hashable; mutable IdmModelInfo fields are turned
    into tuples before this function is called.
    """
    if model_key == ("__build_manual__",):
        model_info: IdmModelInfo | None = None
        circuits_list = list(circuits_key) if circuits_key is not None else None
    else:
        circuits_list = None
        model_info = IdmModelInfo(
            model_name=model_key[0],
            active_heating_circuits=list(model_key[1]),
            zone_modules=zone_modules,
            has_solar=bool(model_key[3]),
            has_isc=bool(model_key[4]),
            has_pv=bool(model_key[5]),
            has_cascade=bool(model_key[6]),
            features=set(model_key[7]) if len(model_key) > 7 else set(),
            firmware_version=model_key[8] if len(model_key) > 8 else None,
            power_meter_register_type=model_key[9] if len(model_key) > 9 else None,
        )
    return _build_register_map_impl(model_info, circuits_list, zone_modules, rooms_per_zone)


def build_register_map(
    model_info: IdmModelInfo | None = None,
    circuits: list[str] | None = None,
    zone_modules: int = 0,
    rooms_per_zone: int = 6,
) -> dict[str, RegisterDef]:
    """Build a complete register map based on detected model or manual config.

    Args:
        model_info: Auto-detected model info (takes priority over manual params).
        circuits: Manual list of active circuit letters (e.g. ["A", "B"]).
        zone_modules: Manual number of zone modules (0-10).
        rooms_per_zone: Number of rooms per zone module (default 6 for Navigator 10 / current hardware; 8 for older modules).

    Returns:
        Complete dict of register definitions keyed by name.
    """
    if circuits is not None:
        invalid = [
            c
            for c in circuits
            if not isinstance(c, str) or len(c) != 1 or c.upper() not in "ABCDEFG"
        ]
        if invalid:
            raise ValueError(f"Invalid heating circuit letters: {invalid}")
    if not (0 <= zone_modules <= 10):
        raise ValueError(f"zone_modules must be 0-10, got {zone_modules}")
    if not (1 <= rooms_per_zone <= MAX_ROOMS_PER_ZONE):
        raise ValueError(f"rooms_per_zone must be 1-{MAX_ROOMS_PER_ZONE}, got {rooms_per_zone}")

    cache_key: tuple[tuple[Any, ...], tuple[str, ...] | None, int, int]
    if model_info is not None:
        cache_key = (
            _model_info_key(model_info),
            None,
            model_info.zone_modules,
            rooms_per_zone,
        )
    else:
        circuits_key = tuple(c.upper() for c in (circuits or [])) or None
        cache_key = (
            ("__build_manual__",),
            circuits_key,
            zone_modules,
            rooms_per_zone,
        )
    # Return a shallow copy so callers cannot mutate the cached dict.
    return dict(_build_register_map_cached(*cache_key))


def get_register(name: str, *, model_info: IdmModelInfo | None = None) -> RegisterDef:
    """Return a register definition by canonical name.

    By default only the small legacy ``CORE_REGISTERS`` set is searched.
    Pass ``model_info`` (or build the full map manually) to look up any
    register.

    The model map wins over ``CORE_REGISTERS`` when both define a name: the
    Navigator 1.7 map shadows ``error_acknowledge`` with its coil c3000, and
    resolving the name against a detected model must never hand back the
    shared family's holding-register 1999 definition instead (which would
    send the write to an undocumented address on a 1.x controller).
    """
    if model_info is not None:
        cache_key: tuple[tuple[Any, ...], tuple[str, ...] | None, int, int] = (
            _model_info_key(model_info),
            None,
            model_info.zone_modules,
            6,
        )
    else:
        cache_key = (("__build_manual__",), None, 0, 6)
    full_map = _build_register_map_cached(*cache_key)
    if name in full_map:
        return full_map[name]
    if name in CORE_REGISTERS:
        return CORE_REGISTERS[name]
    raise ValueError(f"Register '{name}' not found.")


def get_register_registry(*, model_info: IdmModelInfo | None = None) -> RegisterRegistry:
    """Return the central register registry for the selected model/capabilities."""
    registers = CORE_REGISTERS if model_info is None else build_register_map(model_info=model_info)
    return RegisterRegistry(dict(registers))


def get_all_registers(*, model_info: IdmModelInfo | None = None) -> list[RegisterDef]:
    """Return all register definitions.

    By default only the small legacy ``CORE_REGISTERS`` set is returned.
    Pass ``model_info`` to build the full map.
    """
    if model_info is None:
        return list(CORE_REGISTERS.values())
    return list(build_register_map(model_info=model_info).values())
