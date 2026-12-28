# Modbus Register Reference

Register map verified against the official iDM **MODBUS TCP NAVIGATOR 10**
documentation (as of 2025-06-18, software NAV10_20.23-903.iup / T_NAV10_20.23-1336.iup).

> Before editing addresses, datatypes, sizes, function codes, model gates,
> batching, or write behavior, read
> [Register-Map Invariants](Register-Map-Invariants) completely.

- Modbus TCP port: **502**, Unit ID: **1**
- `FLOAT` = IEEE 754, 32 bit, 2 registers, low word first (Reg_L, then Reg_H)
- `WORD` pump status registers are signed: **-1 = off**, 0 = min. speed, 100 = max. speed
- Registers marked **EEPROM** have limited write cycles — write sparingly!
- GLT demand temperatures (1696/1698) must be re-written cyclically (every 10 min)

## Base Registers

| Address | Name | Type | Access | Unit | Range | Notes |
|---------|------|------|--------|------|-------|-------|
| 74 | `pv_surplus` | FLOAT | RW | kW |  |  |
| 76 | `electric_heater_power` | FLOAT | RW | kW |  |  |
| 78 | `pv_production` | FLOAT | RW | kW |  |  |
| 82 | `house_consumption` | FLOAT | RW | kW |  |  |
| 84 | `battery_discharge` | FLOAT | RW | kW |  |  |
| 86 | `battery_soc` | INT16 | RW | % | 0..100 |  |
| 88 | `pv_target_value` | FLOAT | RW | kW |  |  |
| 90 | `smart_grid_status` | UCHAR | RO | - |  | 0=Red; 1=Yellow; 2=Green; 4=Supergreen; 255 = no value (sentinel, seen while the utility lock program is enabled) |
| 1000 | `outdoor_temp` | FLOAT | RO | °C |  |  |
| 1002 | `outdoor_temp_avg` | FLOAT | RO | °C |  |  |
| 1004 | `internal_message` | UINT16 | RO | - |  |  |
| 1005 | `system_mode` | UCHAR | RW | - | 0..5 | EEPROM, 0=Standby; 1=Automatic; 2=Absent; 3=Holiday; 4=Hot Water Only; 5=Heating/Cooling Only |
| 1006 | `variable_input` | UCHAR | RO | - |  | 0=Not configured; 1=External DHW Charging; 2=PV / Digital Input; 3=External Heat/Cool Switch |
| 1008 | `storage_temp` | FLOAT | RO | °C |  |  |
| 1010 | `cold_storage_temp` | FLOAT | RO | °C |  |  |
| 1012 | `dhw_temp_bottom` | FLOAT | RO | °C |  |  |
| 1014 | `dhw_temp_top` | FLOAT | RO | °C |  |  |
| 1030 | `dhw_tapping_temp` | FLOAT | RO | °C |  |  |
| 1032 | `dhw_setpoint` | UCHAR | RW | °C | 35..95 | EEPROM |
| 1033 | `dhw_charge_on_temp` | UCHAR | RW | °C | 30..50 | EEPROM |
| 1034 | `dhw_charge_off_temp` | UCHAR | RW | °C | 46..67 | EEPROM |
| 1048 | `current_electricity_price` | FLOAT | RO | €/MWh |  |  |
| 1050 | `hp_flow_temp` | FLOAT | RO | °C |  |  |
| 1052 | `hp_return_temp` | FLOAT | RO | °C |  |  |
| 1054 | `hgl_flow_temp` | FLOAT | RO | °C |  |  |
| 1056 | `heat_source_inlet_temp` | FLOAT | RO | °C |  |  |
| 1058 | `heat_source_outlet_temp` | FLOAT | RO | °C |  |  |
| 1060 | `air_intake_temp` | FLOAT | RO | °C |  |  |
| 1062 | `air_heat_exchanger_temp` | FLOAT | RO | °C |  |  |
| 1064 | `air_intake_temp_2` | FLOAT | RO | °C |  |  |
| 1066 | `charging_sensor_temp` | FLOAT | RO | °C |  |  |
| 1068 | `heat_sink_return_temp` | FLOAT | RO | °C |  |  |
| 1070 | `heat_sink_flow_temp` | FLOAT | RO | °C |  |  |
| 1072 | `heat_sink_flow_rate` | FLOAT | RO | L/min |  | word-swapped FLOAT32 (see notes); -1.0 = not present |
| 1074 | `heat_sink_charging_pump_signal` | INT16 | RO | % |  |  |
| 1086 | `groundwater_inlet_temp_1` | FLOAT | RO | °C |  |  |
| 1088 | `groundwater_inlet_temp_2` | FLOAT | RO | °C |  |  |
| 1090 | `hp_operating_mode` | UCHAR | RO | - |  | 0=Standby; 1=Heating; 2=Cooling; 4=DHW; 8=Defrost |
| 1091 | `heating_demand` | UCHAR | RO | - |  |  |
| 1092 | `cooling_demand` | UCHAR | RO | - |  |  |
| 1093 | `dhw_demand` | UCHAR | RO | - |  |  |
| 1098 | `evu_lock` | UCHAR | RO | - |  | 0=Locked; 1=Not Locked |
| 1099 | `hp_sum_alarm` | UCHAR | RO | - |  |  |
| 1100 | `compressor_status_1` | UCHAR | RO | - |  |  |
| 1101 | `compressor_status_2` | UCHAR | RO | - |  |  |
| 1102 | `compressor_status_3` | UCHAR | RO | - |  |  |
| 1103 | `compressor_status_4` | UCHAR | RO | - |  |  |
| 1104 | `charging_pump_status` | INT16 | RO | % |  |  |
| 1105 | `brine_pump_status` | INT16 | RO | % |  |  |
| 1106 | `heat_source_pump_status` | INT16 | RO | % |  |  |
| 1108 | `isc_cold_storage_pump_status` | INT16 | RO | % |  |  |
| 1109 | `isc_recooling_pump_status` | INT16 | RO | % |  |  |
| 1110 | `valve_hc_heat_cool` | UINT16 | RO | - |  | 0=Heating; 1=Cooling (official table) |
| 1111 | `valve_storage_heat_cool` | UINT16 | RO | - |  |  |
| 1112 | `valve_heat_dhw` | UINT16 | RO | - |  |  |
| 1113 | `valve_heat_source_heat_cool` | UINT16 | RO | - |  |  |
| 1114 | `valve_solar_heat_dhw` | UINT16 | RO | - |  |  |
| 1115 | `valve_solar_storage_heat_source` | UINT16 | RO | - |  |  |
| 1116 | `valve_isc_heat_source_cold_storage` | UINT16 | RO | - |  |  |
| 1117 | `valve_isc_storage_bypass` | UINT16 | RO | - |  |  |
| 1118 | `circulation_pump` | UINT16 | RO | - |  |  |
| 1120 | `bivalence_point_1_2nd_gen` | INT16 | RW | °C | -40..40 | EEPROM |
| 1121 | `bivalence_point_2_2nd_gen` | INT16 | RW | °C | -40..40 | EEPROM |
| 1122 | `bivalence_point_1_3rd_gen` | INT16 | RW | °C | -40..40 | EEPROM |
| 1123 | `bivalence_point_2_3rd_gen` | INT16 | RW | °C | -40..40 | EEPROM |
| 1124 | `bivalence_state` | UCHAR | RO | - |  | 0=Off; 1=Bivalence 1 Active; 2=Bivalence 2 Active; 3=Bivalence 1+2 Active |
| 1147 | `cascade_available_heating` | UCHAR | RO | - |  |  |
| 1148 | `cascade_available_cooling` | UCHAR | RO | - |  |  |
| 1149 | `cascade_available_dhw` | UCHAR | RO | - |  |  |
| 1150 | `cascade_running_heating` | UCHAR | RO | - |  |  |
| 1151 | `cascade_running_cooling` | UCHAR | RO | - |  |  |
| 1152 | `cascade_running_dhw` | UCHAR | RO | - |  |  |
| 1200 | `cascade_req_heating_temp` | FLOAT | RO | °C |  |  |
| 1202 | `cascade_req_cooling_temp` | FLOAT | RO | °C |  |  |
| 1204 | `cascade_req_dhw_temp` | FLOAT | RO | °C |  |  |
| 1206 | `cascade_avg_flow_heating` | FLOAT | RO | °C |  |  |
| 1208 | `cascade_avg_flow_cooling` | FLOAT | RO | °C |  |  |
| 1210 | `cascade_avg_flow_dhw` | FLOAT | RO | °C |  |  |
| 1220 | `cascade_min_power_heating` | UCHAR | RW | % | 0..100 |  |
| 1221 | `cascade_max_power_heating` | UCHAR | RW | % | 0..100 |  |
| 1222 | `cascade_min_power_cooling` | UCHAR | RW | % | 0..100 |  |
| 1223 | `cascade_max_power_cooling` | UCHAR | RW | % | 0..100 |  |
| 1224 | `cascade_min_power_dhw` | UCHAR | RW | % | 0..100 |  |
| 1225 | `cascade_max_power_dhw` | UCHAR | RW | % | 0..100 |  |
| 1226 | `cascade_bivalence_heating_parallel` | INT16 | RW | °C | -40..40 |  |
| 1227 | `cascade_bivalence_heating_alternative` | INT16 | RW | °C | -40..40 |  |
| 1228 | `cascade_bivalence_cooling_parallel` | INT16 | RW | °C | -40..40 |  |
| 1229 | `cascade_bivalence_cooling_alternative` | INT16 | RW | °C | -40..40 |  |
| 1230 | `cascade_bivalence_dhw_parallel` | INT16 | RW | °C | -40..40 |  |
| 1231 | `cascade_bivalence_dhw_alternative` | INT16 | RW | °C | -40..40 |  |
| 1350 | `hc_a_flow_temp` | FLOAT | RO | °C |  |  |
| 1352 | `hc_b_flow_temp` | FLOAT | RO | °C |  |  |
| 1354 | `hc_c_flow_temp` | FLOAT | RO | °C |  |  |
| 1356 | `hc_d_flow_temp` | FLOAT | RO | °C |  |  |
| 1358 | `hc_e_flow_temp` | FLOAT | RO | °C |  |  |
| 1360 | `hc_f_flow_temp` | FLOAT | RO | °C |  |  |
| 1362 | `hc_g_flow_temp` | FLOAT | RO | °C |  |  |
| 1364 | `hc_a_room_temp` | FLOAT | RO | °C |  |  |
| 1366 | `hc_b_room_temp` | FLOAT | RO | °C |  |  |
| 1368 | `hc_c_room_temp` | FLOAT | RO | °C |  |  |
| 1370 | `hc_d_room_temp` | FLOAT | RO | °C |  |  |
| 1372 | `hc_e_room_temp` | FLOAT | RO | °C |  |  |
| 1374 | `hc_f_room_temp` | FLOAT | RO | °C |  |  |
| 1376 | `hc_g_room_temp` | FLOAT | RO | °C |  |  |
| 1378 | `hc_a_setpoint_flow_temp` | FLOAT | RO | °C |  |  |
| 1380 | `hc_b_setpoint_flow_temp` | FLOAT | RO | °C |  |  |
| 1382 | `hc_c_setpoint_flow_temp` | FLOAT | RO | °C |  |  |
| 1384 | `hc_d_setpoint_flow_temp` | FLOAT | RO | °C |  |  |
| 1386 | `hc_e_setpoint_flow_temp` | FLOAT | RO | °C |  |  |
| 1388 | `hc_f_setpoint_flow_temp` | FLOAT | RO | °C |  |  |
| 1390 | `hc_g_setpoint_flow_temp` | FLOAT | RO | °C |  |  |
| 1392 | `humidity_sensor` | FLOAT | RO | % | 0..100 | 2 registers (1392–1393); overlaps `hc_a_mode` at 1393 by design, read as `1392/count=2` |
| 1393 | `hc_a_mode` | UCHAR | RW | - | 0..5 | EEPROM, 0=Off; 1=Time Program; 2=Normal; 3=Eco; 4=Manual Heat; 5=Manual Cool; 255=Not configured / Unavailable |
| 1394 | `hc_b_mode` | UCHAR | RW | - | 0..5 | EEPROM, 0=Off; 1=Time Program; 2=Normal; 3=Eco; 4=Manual Heat; 5=Manual Cool; 255=Not configured / Unavailable |
| 1395 | `hc_c_mode` | UCHAR | RW | - | 0..5 | EEPROM, 0=Off; 1=Time Program; 2=Normal; 3=Eco; 4=Manual Heat; 5=Manual Cool; 255=Not configured / Unavailable |
| 1396 | `hc_d_mode` | UCHAR | RW | - | 0..5 | EEPROM, 0=Off; 1=Time Program; 2=Normal; 3=Eco; 4=Manual Heat; 5=Manual Cool; 255=Not configured / Unavailable |
| 1397 | `hc_e_mode` | UCHAR | RW | - | 0..5 | EEPROM, 0=Off; 1=Time Program; 2=Normal; 3=Eco; 4=Manual Heat; 5=Manual Cool; 255=Not configured / Unavailable |
| 1398 | `hc_f_mode` | UCHAR | RW | - | 0..5 | EEPROM, 0=Off; 1=Time Program; 2=Normal; 3=Eco; 4=Manual Heat; 5=Manual Cool; 255=Not configured / Unavailable |
| 1399 | `hc_g_mode` | UCHAR | RW | - | 0..5 | EEPROM, 0=Off; 1=Time Program; 2=Normal; 3=Eco; 4=Manual Heat; 5=Manual Cool; 255=Not configured / Unavailable |
| 1401 | `hc_a_room_setpoint_heat_normal` | FLOAT | RW | °C | 15..30 | EEPROM |
| 1403 | `hc_b_room_setpoint_heat_normal` | FLOAT | RW | °C | 15..30 | EEPROM |
| 1405 | `hc_c_room_setpoint_heat_normal` | FLOAT | RW | °C | 15..30 | EEPROM |
| 1407 | `hc_d_room_setpoint_heat_normal` | FLOAT | RW | °C | 15..30 | EEPROM |
| 1409 | `hc_e_room_setpoint_heat_normal` | FLOAT | RW | °C | 15..30 | EEPROM |
| 1411 | `hc_f_room_setpoint_heat_normal` | FLOAT | RW | °C | 15..30 | EEPROM |
| 1413 | `hc_g_room_setpoint_heat_normal` | FLOAT | RW | °C | 15..30 | EEPROM |
| 1415 | `hc_a_room_setpoint_heat_eco` | FLOAT | RW | °C | 10..25 | EEPROM |
| 1417 | `hc_b_room_setpoint_heat_eco` | FLOAT | RW | °C | 10..25 | EEPROM |
| 1419 | `hc_c_room_setpoint_heat_eco` | FLOAT | RW | °C | 10..25 | EEPROM |
| 1421 | `hc_d_room_setpoint_heat_eco` | FLOAT | RW | °C | 10..25 | EEPROM |
| 1423 | `hc_e_room_setpoint_heat_eco` | FLOAT | RW | °C | 10..25 | EEPROM |
| 1425 | `hc_f_room_setpoint_heat_eco` | FLOAT | RW | °C | 10..25 | EEPROM |
| 1427 | `hc_g_room_setpoint_heat_eco` | FLOAT | RW | °C | 10..25 | EEPROM |
| 1429 | `hc_a_heating_curve` | FLOAT | RW | - | 0.1..3.5 | EEPROM |
| 1431 | `hc_b_heating_curve` | FLOAT | RW | - | 0.1..3.5 | EEPROM |
| 1433 | `hc_c_heating_curve` | FLOAT | RW | - | 0.1..3.5 | EEPROM |
| 1435 | `hc_d_heating_curve` | FLOAT | RW | - | 0.1..3.5 | EEPROM |
| 1437 | `hc_e_heating_curve` | FLOAT | RW | - | 0.1..3.5 | EEPROM |
| 1439 | `hc_f_heating_curve` | FLOAT | RW | - | 0.1..3.5 | EEPROM |
| 1441 | `hc_g_heating_curve` | FLOAT | RW | - | 0.1..3.5 | EEPROM |
| 1442 | `hc_a_heating_limit` | UCHAR | RW | °C | 0..50 | EEPROM |
| 1443 | `hc_b_heating_limit` | UCHAR | RW | °C | 0..50 | EEPROM |
| 1444 | `hc_c_heating_limit` | UCHAR | RW | °C | 0..50 | EEPROM |
| 1445 | `hc_d_heating_limit` | UCHAR | RW | °C | 0..50 | EEPROM |
| 1446 | `hc_e_heating_limit` | UCHAR | RW | °C | 0..50 | EEPROM |
| 1447 | `hc_f_heating_limit` | UCHAR | RW | °C | 0..50 | EEPROM |
| 1448 | `hc_g_heating_limit` | UCHAR | RW | °C | 0..50 | EEPROM |
| 1449 | `hc_a_setpoint_flow_constant` | UCHAR | RW | °C | 20..90 | EEPROM |
| 1450 | `hc_b_setpoint_flow_constant` | UCHAR | RW | °C | 20..90 | EEPROM |
| 1451 | `hc_c_setpoint_flow_constant` | UCHAR | RW | °C | 20..90 | EEPROM |
| 1452 | `hc_d_setpoint_flow_constant` | UCHAR | RW | °C | 20..90 | EEPROM |
| 1453 | `hc_e_setpoint_flow_constant` | UCHAR | RW | °C | 20..90 | EEPROM |
| 1454 | `hc_f_setpoint_flow_constant` | UCHAR | RW | °C | 20..90 | EEPROM |
| 1455 | `hc_g_setpoint_flow_constant` | UCHAR | RW | °C | 20..90 | EEPROM |
| 1457 | `hc_a_room_setpoint_cool_normal` | FLOAT | RW | °C | 15..30 | EEPROM |
| 1459 | `hc_b_room_setpoint_cool_normal` | FLOAT | RW | °C | 15..30 | EEPROM |
| 1461 | `hc_c_room_setpoint_cool_normal` | FLOAT | RW | °C | 15..30 | EEPROM |
| 1463 | `hc_d_room_setpoint_cool_normal` | FLOAT | RW | °C | 15..30 | EEPROM |
| 1465 | `hc_e_room_setpoint_cool_normal` | FLOAT | RW | °C | 15..30 | EEPROM |
| 1467 | `hc_f_room_setpoint_cool_normal` | FLOAT | RW | °C | 15..30 | EEPROM |
| 1469 | `hc_g_room_setpoint_cool_normal` | FLOAT | RW | °C | 15..30 | EEPROM |
| 1471 | `hc_a_room_setpoint_cool_eco` | FLOAT | RW | °C | 15..30 | EEPROM |
| 1473 | `hc_b_room_setpoint_cool_eco` | FLOAT | RW | °C | 15..30 | EEPROM |
| 1475 | `hc_c_room_setpoint_cool_eco` | FLOAT | RW | °C | 15..30 | EEPROM |
| 1477 | `hc_d_room_setpoint_cool_eco` | FLOAT | RW | °C | 15..30 | EEPROM |
| 1479 | `hc_e_room_setpoint_cool_eco` | FLOAT | RW | °C | 15..30 | EEPROM |
| 1481 | `hc_f_room_setpoint_cool_eco` | FLOAT | RW | °C | 15..30 | EEPROM |
| 1483 | `hc_g_room_setpoint_cool_eco` | FLOAT | RW | °C | 15..30 | EEPROM |
| 1484 | `hc_a_cooling_limit` | UCHAR | RW | °C | 0..36 | EEPROM |
| 1485 | `hc_b_cooling_limit` | UCHAR | RW | °C | 0..36 | EEPROM |
| 1486 | `hc_c_cooling_limit` | UCHAR | RW | °C | 0..36 | EEPROM |
| 1487 | `hc_d_cooling_limit` | UCHAR | RW | °C | 0..36 | EEPROM |
| 1488 | `hc_e_cooling_limit` | UCHAR | RW | °C | 0..36 | EEPROM |
| 1489 | `hc_f_cooling_limit` | UCHAR | RW | °C | 0..36 | EEPROM |
| 1490 | `hc_g_cooling_limit` | UCHAR | RW | °C | 0..36 | EEPROM |
| 1491 | `hc_a_setpoint_flow_cooling` | UCHAR | RW | °C | 8..30 | EEPROM |
| 1492 | `hc_b_setpoint_flow_cooling` | UCHAR | RW | °C | 8..30 | EEPROM |
| 1493 | `hc_c_setpoint_flow_cooling` | UCHAR | RW | °C | 8..30 | EEPROM |
| 1494 | `hc_d_setpoint_flow_cooling` | UCHAR | RW | °C | 8..30 | EEPROM |
| 1495 | `hc_e_setpoint_flow_cooling` | UCHAR | RW | °C | 8..30 | EEPROM |
| 1496 | `hc_f_setpoint_flow_cooling` | UCHAR | RW | °C | 8..30 | EEPROM |
| 1497 | `hc_g_setpoint_flow_cooling` | UCHAR | RW | °C | 8..30 | EEPROM |
| 1498 | `hc_a_active_mode` | UCHAR | RO | - |  | 0=Off; 1=Heating; 2=Cooling; 255=Not configured / Unavailable |
| 1499 | `hc_b_active_mode` | UCHAR | RO | - |  | 0=Off; 1=Heating; 2=Cooling; 255=Not configured / Unavailable |
| 1500 | `hc_c_active_mode` | UCHAR | RO | - |  | 0=Off; 1=Heating; 2=Cooling; 255=Not configured / Unavailable |
| 1501 | `hc_d_active_mode` | UCHAR | RO | - |  | 0=Off; 1=Heating; 2=Cooling; 255=Not configured / Unavailable |
| 1502 | `hc_e_active_mode` | UCHAR | RO | - |  | 0=Off; 1=Heating; 2=Cooling; 255=Not configured / Unavailable |
| 1503 | `hc_f_active_mode` | UCHAR | RO | - |  | 0=Off; 1=Heating; 2=Cooling; 255=Not configured / Unavailable |
| 1504 | `hc_g_active_mode` | UCHAR | RO | - |  | 0=Off; 1=Heating; 2=Cooling; 255=Not configured / Unavailable |
| 1505 | `hc_a_parallel_shift` | UCHAR | RW | °C | 0..30 | EEPROM |
| 1506 | `hc_b_parallel_shift` | UCHAR | RW | °C | 0..30 | EEPROM |
| 1507 | `hc_c_parallel_shift` | UCHAR | RW | °C | 0..30 | EEPROM |
| 1508 | `hc_d_parallel_shift` | UCHAR | RW | °C | 0..30 | EEPROM |
| 1509 | `hc_e_parallel_shift` | UCHAR | RW | °C | 0..30 | EEPROM |
| 1510 | `hc_f_parallel_shift` | UCHAR | RW | °C | 0..30 | EEPROM |
| 1511 | `hc_g_parallel_shift` | UCHAR | RW | °C | 0..30 | EEPROM |
| 1650 | `hc_a_ext_room_temp` | FLOAT | RW | °C | 15..30 |  |
| 1652 | `hc_b_ext_room_temp` | FLOAT | RW | °C | 15..30 |  |
| 1654 | `hc_c_ext_room_temp` | FLOAT | RW | °C | 15..30 |  |
| 1656 | `hc_d_ext_room_temp` | FLOAT | RW | °C | 15..30 |  |
| 1658 | `hc_e_ext_room_temp` | FLOAT | RW | °C | 15..30 |  |
| 1660 | `hc_f_ext_room_temp` | FLOAT | RW | °C | 15..30 |  |
| 1662 | `hc_g_ext_room_temp` | FLOAT | RW | °C | 15..30 |  |
| 1680 | `fault_heat_source_circuit` | UCHAR | RO | - |  | inverted: 0=fault; 1=no fault (official table) |
| 1681 | `fault_heat_source_pressure_switch` | UCHAR | RO | - |  |  |
| 1682 | `fault_charging_pump_1_intermediate` | UCHAR | RO | - |  |  |
| 1683 | `fault_charging_pump_2_intermediate` | UCHAR | RO | - |  |  |
| 1690 | `ext_outdoor_temp` | FLOAT | RW | °C |  |  |
| 1692 | `ext_humidity` | FLOAT | RW | % | 0..100 |  |
| 1694 | `ext_demand_temp_heating` | UCHAR | RW | °C | 20..65 | EEPROM |
| 1695 | `ext_demand_temp_cooling` | UCHAR | RW | °C | 10..25 | EEPROM |
| 1696 | `glt_temp_demand_heating` | FLOAT | RW | °C |  | cyclic write required |
| 1698 | `glt_temp_demand_cooling` | FLOAT | RW | °C |  | cyclic write required |
| 1710 | `demand_heating` | BOOL | RW | - |  |  |
| 1711 | `demand_cooling` | BOOL | RW | - |  |  |
| 1712 | `demand_dhw_charging` | BOOL | RW | - |  |  |
| 1713 | `demand_onetime_dhw` | BOOL | RW | - |  |  |
| 1714 | `ext_demand_groundwater_pump_m15` | UCHAR | RW | % | 0..100 |  |
| 1715 | `ext_demand_groundwater_pump_m15_sw_max` | UCHAR | RW | % | 0..100 |  |
| 1716 | `glt_heat_storage_temp` | FLOAT | RW | °C |  |  |
| 1718 | `glt_cold_storage_temp` | FLOAT | RW | °C |  |  |
| 1720 | `glt_dhw_temp_bottom` | FLOAT | RW | °C |  |  |
| 1722 | `glt_dhw_temp_top` | FLOAT | RW | °C |  |  |
| 1748 | `energy_heating` | FLOAT | RO | kWh |  |  |
| 1750 | `energy_total` | FLOAT | RO | kWh |  |  |
| 1752 | `energy_cooling` | FLOAT | RO | kWh |  |  |
| 1754 | `energy_dhw` | FLOAT | RO | kWh |  |  |
| 1756 | `energy_defrost` | FLOAT | RO | kWh |  |  |
| 1758 | `energy_passive_cooling` | FLOAT | RO | kWh |  |  |
| 1760 | `energy_solar` | FLOAT | RO | kWh |  |  |
| 1762 | `energy_electric_heater` | FLOAT | RO | kWh |  |  |
| 1790 | `current_power` | FLOAT | RO | kW |  |  |
| 1792 | `current_power_solar` | FLOAT | RO | kW |  |  |
| 1850 | `solar_collector_temp` | FLOAT | RO | °C |  |  |
| 1852 | `solar_return_temp` | FLOAT | RO | °C |  |  |
| 1854 | `solar_charging_temp` | FLOAT | RO | °C |  |  |
| 1856 | `solar_mode` | UCHAR | RW | - | 0..4 | EEPROM, 0=Automatic; 1=DHW; 2=Heating; 3=DHW + Heating; 4=Heat Source / Pool |
| 1857 | `solar_wq_pool_temp` | FLOAT | RO | °C |  |  |
| 1870 | `isc_charging_temp_cooling` | FLOAT | RO | °C |  |  |
| 1872 | `isc_recooling_temp` | FLOAT | RO | °C |  |  |
| 1874 | `isc_mode` | UCHAR | RO | - |  | 0=No Waste Heat; 1=Heating; 4=DHW; 8=Heat Source; 255=Not configured / Unavailable |
| 1999 | `error_acknowledge` | UCHAR | W | - |  |  |
| 4001 | `booster_fault` | UCHAR | RO | - |  | 0=No fault; 1=Booster A fault; 2=Booster B fault; 3=Booster A + B fault |
| 4002 | `booster_interlock` | UCHAR | RO | - |  |  |
| 4010 | `booster_a_source_inlet_temp` | FLOAT | RO | °C |  |  |
| 4012 | `booster_a_source_outlet_temp` | FLOAT | RO | °C |  |  |
| 4014 | `booster_a_storage_temp` | FLOAT | RO | °C |  |  |
| 4016 | `booster_a_flow_temp` | FLOAT | RO | °C |  |  |
| 4018 | `booster_a_return_temp` | FLOAT | RO | °C |  |  |
| 4020 | `booster_a_source_pump` | INT16 | RO | % |  |  |
| 4021 | `booster_a_charging_pump` | INT16 | RO | % |  |  |
| 4022 | `booster_a_compressor` | UCHAR | RO | - |  |  |
| 4040 | `booster_b_source_inlet_temp` | FLOAT | RO | °C |  |  |
| 4042 | `booster_b_source_outlet_temp` | FLOAT | RO | °C |  |  |
| 4044 | `booster_b_storage_temp` | FLOAT | RO | °C |  |  |
| 4046 | `booster_b_flow_temp` | FLOAT | RO | °C |  |  |
| 4048 | `booster_b_return_temp` | FLOAT | RO | °C |  |  |
| 4050 | `booster_b_source_pump` | INT16 | RO | % |  |  |
| 4051 | `booster_b_charging_pump` | INT16 | RO | % |  |  |
| 4052 | `booster_b_compressor` | UCHAR | RO | - |  |  |
| 4108 | `power_limit_hp` | FLOAT | RW | kW |  |  |
| 4112 | `power_limit_cascade` | FLOAT | RW | kW |  |  |
| 4120 | `firmware_version` | FLOAT | RO | - | not enabled by default; use local web `software_version` where available |  |
| 4122 | `power_consumption_hp` | FLOAT | RO | kW |  |  |
| 4124 | `power_consumption_hp_smartfox` | FLOAT | RO | kW |  |  |
| 4126 | `thermal_power_flow_sensor` | FLOAT | RO | kW |  |  |
| 4128 | `total_heat_energy` | FLOAT | RO | kWh |  |  |

## Heating Circuits A–G

Per-circuit registers (index: A=0 … G=6):

| Base address | Step | Name pattern | Type | Access | Unit | Range |
|--------------|------|--------------|------|--------|------|-------|
| 1350 | 2 | `hc_X_flow_temp` | FLOAT | RO | °C |  |
| 1364 | 2 | `hc_X_room_temp` | FLOAT | RO | °C |  |
| 1378 | 2 | `hc_X_setpoint_flow_temp` | FLOAT | RO | °C |  |
| 1393 | 1 | `hc_X_mode` | UCHAR | RW | - | 0..5 |
| 1401 | 2 | `hc_X_room_setpoint_heat_normal` | FLOAT | RW | °C | 15..30 |
| 1415 | 2 | `hc_X_room_setpoint_heat_eco` | FLOAT | RW | °C | 10..25 |
| 1429 | 2 | `hc_X_heating_curve` | FLOAT | RW | - | 0.1..3.5 |
| 1442 | 1 | `hc_X_heating_limit` | UCHAR | RW | °C | 0..50 |
| 1449 | 1 | `hc_X_setpoint_flow_constant` | UCHAR | RW | °C | 20..90 |
| 1457 | 2 | `hc_X_room_setpoint_cool_normal` | FLOAT | RW | °C | 15..30 |
| 1471 | 2 | `hc_X_room_setpoint_cool_eco` | FLOAT | RW | °C | 15..30 |
| 1484 | 1 | `hc_X_cooling_limit` | UCHAR | RW | °C | 0..36 |
| 1491 | 1 | `hc_X_setpoint_flow_cooling` | UCHAR | RW | °C | 8..30 |
| 1498 | 1 | `hc_X_active_mode` | UCHAR | RO | - |  |
| 1505 | 1 | `hc_X_parallel_shift` | UCHAR | RW | °C | 0..30 |
| 1650 | 2 | `hc_X_ext_room_temp` | FLOAT | RW | °C | 15..30 |

## Zone Modules 1–10 (Single Room Control)

Base addresses: 2000, 2065, 2130, 2195, 2260, 2325, 2390, 2455, 2520, 2585
(zone module N base = 2000 + (N-1) × 65). Each module supports up to 8
configurable rooms (6 is the current Navigator 10 default); each room block is
**7 registers** wide, starting at base+2.

| Offset | Name pattern | Type | Access | Unit | Notes |
|--------|--------------|------|--------|------|-------|
| base+0 | `zmN_mode_heat_cool` | UCHAR | RO | - | 0=Cooling, 1=Heating |
| base+1 | `zmN_dehumidification` | UCHAR | RO | - | 0=Off, 1=On |
| base+2+(room-1)×7 | `zmN_roomR_temp` | FLOAT | RW/RO | °C | RW with external (GLT) sensors |
| +2 | `zmN_roomR_setpoint` | FLOAT | RW | °C | 0.5 °C steps only |
| +4 | `zmN_roomR_humidity` | UCHAR | RW/RO | % | RW with external (GLT) sensors |
| +5 | `zmN_roomR_mode` | UCHAR | RW | - | 0=Off, 1=Automatic, 2=Eco, 3=Normal, 4=Comfort |
| +6 | `zmN_roomR_relay` | UCHAR | RO | - | 0=Off, 1=On |

Example (zone module 1): room 1 temperature = 2002, setpoint = 2004, humidity = 2006,
mode = 2007, relay = 2008; room 2 starts at 2009.

## Navigator 1.7

The Navigator 1.0/1.7 controllers use a separate protocol family. The library
exposes their FC04 input blocks and the complete official FC03/06 RW holding
block (2000-2152) below. The mapped momentary commands are c3000
(error acknowledgement) and c3003 (priority charge). They require a
transport with `IdmCoilTransportExtension`. Coils c3001 and c3002 trigger
actions and cannot be polled as heating or cooling status. They are
unmapped. See [Register-Map Invariants](Register-Map-Invariants).

Source: official iDM Modbus TCP documentation for Navigator 1.0/1.7
(`ma_de_812049` Rev.1, register table dated 2016-06-13); the operating modes
2000/2002 and the float word order were additionally confirmed by a working
FHEM configuration against a real Navigator 1.7 (idm-heatpump-hass issue
#319, September 2026).

Same physical layer as the shared family: Modbus TCP port **502**, unit ID 1,
IEEE-754 `FLOAT` values in two registers, low word first. The data points
differ from the shared 2.0/10/Pro table address by address — for example 1002
is the heat-pump flow temperature and 1046 the humidity sensor — so these
addresses must never be served from the shared map.

| Address | Name | Type | Access | Unit | Notes |
|---------|------|------|--------|------|-------|
| 1000 | `outdoor_temp` | FLOAT | RO | °C |  |
| 1002 | `hp_flow_temp` | FLOAT | RO | °C |  |
| 1004 | `hgl_flow_temp` | FLOAT | RO | °C |  |
| 1006 | `heat_source_outlet_temp` | FLOAT | RO | °C |  |
| 1008 | `storage_temp` | FLOAT | RO | °C | Heat-pump return / storage temperature |
| 1010 | `cold_storage_temp` | FLOAT | RO | °C |  |
| 1012 | `dhw_temp` | FLOAT | RO | °C | Domestic hot water temperature |
| 1014 | `dhw_tapping_temp` | FLOAT | RO | °C | Fresh-water tapping temperature |
| 1016 | `hc_a_flow_temp` | FLOAT | RO | °C | Heating-circuit A flow temperature |
| 1018 | `hc_b_flow_temp` | FLOAT | RO | °C |  |
| 1020 | `hc_c_flow_temp` | FLOAT | RO | °C |  |
| 1022 | `hc_d_flow_temp` | FLOAT | RO | °C |  |
| 1024 | `hc_e_flow_temp` | FLOAT | RO | °C |  |
| 1026 | `hc_f_flow_temp` | FLOAT | RO | °C |  |
| 1028 | `hc_g_flow_temp` | FLOAT | RO | °C |  |
| 1030 | `hc_a_room_device_temp` | FLOAT | RO | °C | Room device A |
| 1032 | `hc_b_room_device_temp` | FLOAT | RO | °C |  |
| 1034 | `hc_c_room_device_temp` | FLOAT | RO | °C |  |
| 1036 | `hc_d_room_device_temp` | FLOAT | RO | °C |  |
| 1038 | `hc_e_room_device_temp` | FLOAT | RO | °C |  |
| 1040 | `hc_f_room_device_temp` | FLOAT | RO | °C |  |
| 1042 | `hc_g_room_device_temp` | FLOAT | RO | °C |  |
| 1044 | `hot_gas_temp` | FLOAT | RO | °C |  |
| 1046 | `humidity_sensor` | FLOAT | RO | % | 0..100 |
| 1048 | `air_intake_temp` | FLOAT | RO | °C |  |
| 1050 | `air_heat_exchanger_temp` | FLOAT | RO | °C |  |
| 1052 | `solar_collector_temp` | FLOAT | RO | °C |  |
| 1054 | `solar_charging_temp` | FLOAT | RO | °C |  |
| 1056 | `solar_collector_return_temp` | FLOAT | RO | °C |  |
| 1058 | `solar_pool_temp` | FLOAT | RO | °C | Heat-source reference / pool |
| 1060 | `outdoor_temp_avg` | FLOAT | RO | °C | Averaged outdoor temperature |
| 1062 | `heat_source_inlet_temp` | FLOAT | RO | °C |  |
| 1064 | `isc_cooling_charge_temp` | FLOAT | RO | °C | ISC cooling charge sensor |
| 1066 | `isc_recooling_temp` | FLOAT | RO | °C | ISC recooling sensor |
| 1068 | `thermal_power_hp_flow` | FLOAT | RO | kW |  |
| 1070 | `thermal_power_hgl_flow` | FLOAT | RO | kW |  |
| 1072 | `thermal_power_total` | FLOAT | RO | kW | Current total thermal power |
| 1074 | `thermal_power_solar` | FLOAT | RO | kW |  |
| 1076 | `energy_total` | FLOAT | RO | kWh | Cumulative |
| 1078 | `energy_heating` | FLOAT | RO | kWh | Cumulative |
| 1080 | `energy_hgl` | FLOAT | RO | kWh | Cumulative |
| 1082 | `energy_cooling` | FLOAT | RO | kWh | Cumulative |
| 1084 | `energy_solar` | FLOAT | RO | kWh | Cumulative |
| 1086 | `groundwater_pump_flow_total` | FLOAT | RO | - | Flow counter; unit undocumented |
| 1088 | `heat_source_pump_operating_hours` | FLOAT | RO | h | Cumulative |
| 1500 | `error_number` | UINT16 | RO | - | Current fault number |
| 1501 | `hp_operating_mode` | UCHAR | RO | - | 0=Standby; 1=Heating; 2=Cooling; 4=DHW; 8=Defrost; firmware doubles the byte into the word |
| 1502 | `hc_a_status` | UINT16 | RO | - | Heating-circuit A status |
| 1503 | `hc_b_status` | UINT16 | RO | - |  |
| 1504 | `hc_c_status` | UINT16 | RO | - |  |
| 1505 | `hc_d_status` | UINT16 | RO | - |  |
| 1506 | `hc_e_status` | UINT16 | RO | - |  |
| 1507 | `hc_f_status` | UINT16 | RO | - |  |
| 1508 | `hc_g_status` | UINT16 | RO | - |  |
| 1509 | `compressor_status_1` | UINT16 | RO | - | 0=off, 1=on |
| 1510 | `compressor_status_2` | UINT16 | RO | - | 0=off, 1=on |
| 1511 | `compressor_status_3` | UINT16 | RO | - | 0=off, 1=on |
| 1512 | `compressor_status_4` | UINT16 | RO | - | 0=off, 1=on |
| 1513 | `charging_pump_status` | UINT16 | RO | - | 0=Off, 1=Running, 2=Fault |
| 1514 | `heat_source_pump_status` | UINT16 | RO | - | 0=Off, 1=Running, 2=Fault |
| 1515 | `intermediate_circuit_pump_status` | UINT16 | RO | - | 0=Off, 1=Running, 2=Fault |
| 1516 | `isc_cold_storage_pump_status` | UINT16 | RO | - | 0=Off, 1=Running, 2=Fault |
| 1517 | `isc_recooling_pump_status` | UINT16 | RO | - | 0=Off, 1=Running, 2=Fault |
| 1518 | `compressor_stages_heating` | UINT16 | RO | - | Running compressor stages |
| 1519 | `compressor_stages_cooling` | UINT16 | RO | - |  |
| 1520 | `compressor_stages_dhw` | UINT16 | RO | - | DHW priority stages |
| 1521 | `cascade_mode` | UINT16 | RO | - | Value set undocumented |
| 1522 | `solar_mode` | UINT16 | RO | - | Value set undocumented |
| 1523 | `smart_grid_status` | UINT16 | RO | - | Value set undocumented |
| 1524 | `isc_mode` | UINT16 | RO | - | Value set undocumented |

### FC03/FC06 holding block (RW, EEPROM-sensitive)

Every register of this block is writable and EEPROM-sensitive: the official
document allows at most 300,000 write cycles per register and skips identical
values. The byte-sized parameters are mapped as whole-register UINT16 values
(the official table reserves a full register per value); the bivalence points
are signed INT16. Per-circuit parameters reuse the shared family's register
names because the official ranges are identical — the 2.0/10/Pro holding
block is the direct successor of this table. The system/circuit/solar modes
carry their own names because their value sets differ from the shared
family's enums.

| Address | Name | Type | Access | Unit | Notes |
|---------|------|------|--------|------|-------|
| 2000 | `system_mode_17` | UINT16 | RW | - | System mode (PROG0): 0=Standby, 1=Automatic, 2=Hot Water, 3=Hot Water Once; EEPROM-sensitive |
| 2002 | `hc_a_operating_mode` | UINT16 | RW | - | Heating-circuit A operating mode (HKA01): 0=Off, 1=Time Program, 2=Normal, 3=ECO, 4=Heating Only; EEPROM-sensitive |
| 2004 | `hc_b_operating_mode` | UINT16 | RW | - | Heating-circuit B operating mode (HKB01): 0=Off, 1=Time Program, 2=Normal, 3=ECO, 4=Heating Only; EEPROM-sensitive |
| 2006 | `hc_c_operating_mode` | UINT16 | RW | - | Heating-circuit C operating mode (HKC01): 0=Off, 1=Time Program, 2=Normal, 3=ECO, 4=Heating Only; EEPROM-sensitive |
| 2008 | `hc_d_operating_mode` | UINT16 | RW | - | Heating-circuit D operating mode (HKD01): 0=Off, 1=Time Program, 2=Normal, 3=ECO, 4=Heating Only; EEPROM-sensitive |
| 2010 | `hc_e_operating_mode` | UINT16 | RW | - | Heating-circuit E operating mode (HKE01): 0=Off, 1=Time Program, 2=Normal, 3=ECO, 4=Heating Only; EEPROM-sensitive |
| 2012 | `hc_f_operating_mode` | UINT16 | RW | - | Heating-circuit F operating mode (HKF01): 0=Off, 1=Time Program, 2=Normal, 3=ECO, 4=Heating Only; EEPROM-sensitive |
| 2014 | `hc_g_operating_mode` | UINT16 | RW | - | Heating-circuit G operating mode (HKG01): 0=Off, 1=Time Program, 2=Normal, 3=ECO, 4=Heating Only; EEPROM-sensitive |
| 2016 | `hc_a_room_setpoint_heat_normal` | FLOAT | RW | °C | Room setpoint heating normal (HKA04), 15..30; EEPROM-sensitive |
| 2018 | `hc_b_room_setpoint_heat_normal` | FLOAT | RW | °C | Room setpoint heating normal (HKB04), 15..30; EEPROM-sensitive |
| 2020 | `hc_c_room_setpoint_heat_normal` | FLOAT | RW | °C | Room setpoint heating normal (HKC04), 15..30; EEPROM-sensitive |
| 2022 | `hc_d_room_setpoint_heat_normal` | FLOAT | RW | °C | Room setpoint heating normal (HKD04), 15..30; EEPROM-sensitive |
| 2024 | `hc_e_room_setpoint_heat_normal` | FLOAT | RW | °C | Room setpoint heating normal (HKE04), 15..30; EEPROM-sensitive |
| 2026 | `hc_f_room_setpoint_heat_normal` | FLOAT | RW | °C | Room setpoint heating normal (HKF04), 15..30; EEPROM-sensitive |
| 2028 | `hc_g_room_setpoint_heat_normal` | FLOAT | RW | °C | Room setpoint heating normal (HKG04), 15..30; EEPROM-sensitive |
| 2030 | `hc_a_room_setpoint_heat_eco` | FLOAT | RW | °C | Room setpoint heating ECO (HKA05), 10..25; EEPROM-sensitive |
| 2032 | `hc_b_room_setpoint_heat_eco` | FLOAT | RW | °C | Room setpoint heating ECO (HKB05), 10..25; EEPROM-sensitive |
| 2034 | `hc_c_room_setpoint_heat_eco` | FLOAT | RW | °C | Room setpoint heating ECO (HKC05), 10..25; EEPROM-sensitive |
| 2036 | `hc_d_room_setpoint_heat_eco` | FLOAT | RW | °C | Room setpoint heating ECO (HKD05), 10..25; EEPROM-sensitive |
| 2038 | `hc_e_room_setpoint_heat_eco` | FLOAT | RW | °C | Room setpoint heating ECO (HKE05), 10..25; EEPROM-sensitive |
| 2040 | `hc_f_room_setpoint_heat_eco` | FLOAT | RW | °C | Room setpoint heating ECO (HKF05), 10..25; EEPROM-sensitive |
| 2042 | `hc_g_room_setpoint_heat_eco` | FLOAT | RW | °C | Room setpoint heating ECO (HKG05), 10..25; EEPROM-sensitive |
| 2044 | `hc_a_heating_curve` | FLOAT | RW | - | Heating curve (HKA10), 0.1..3.5, step 0.1; EEPROM-sensitive |
| 2046 | `hc_b_heating_curve` | FLOAT | RW | - | Heating curve (HKB10), 0.1..3.5, step 0.1; EEPROM-sensitive |
| 2048 | `hc_c_heating_curve` | FLOAT | RW | - | Heating curve (HKC10), 0.1..3.5, step 0.1; EEPROM-sensitive |
| 2050 | `hc_d_heating_curve` | FLOAT | RW | - | Heating curve (HKD10), 0.1..3.5, step 0.1; EEPROM-sensitive |
| 2052 | `hc_e_heating_curve` | FLOAT | RW | - | Heating curve (HKE10), 0.1..3.5, step 0.1; EEPROM-sensitive |
| 2054 | `hc_f_heating_curve` | FLOAT | RW | - | Heating curve (HKF10), 0.1..3.5, step 0.1; EEPROM-sensitive |
| 2056 | `hc_g_heating_curve` | FLOAT | RW | - | Heating curve (HKG10), 0.1..3.5, step 0.1; EEPROM-sensitive |
| 2058 | `hc_a_heating_limit` | UINT16 | RW | °C | Heating limit (HKA08, Heizgrenze), 0..50; EEPROM-sensitive |
| 2060 | `hc_b_heating_limit` | UINT16 | RW | °C | Heating limit (HKB08, Heizgrenze), 0..50; EEPROM-sensitive |
| 2062 | `hc_c_heating_limit` | UINT16 | RW | °C | Heating limit (HKC08, Heizgrenze), 0..50; EEPROM-sensitive |
| 2064 | `hc_d_heating_limit` | UINT16 | RW | °C | Heating limit (HKD08, Heizgrenze), 0..50; EEPROM-sensitive |
| 2066 | `hc_e_heating_limit` | UINT16 | RW | °C | Heating limit (HKE08, Heizgrenze), 0..50; EEPROM-sensitive |
| 2068 | `hc_f_heating_limit` | UINT16 | RW | °C | Heating limit (HKF08, Heizgrenze), 0..50; EEPROM-sensitive |
| 2070 | `hc_g_heating_limit` | UINT16 | RW | °C | Heating limit (HKG08, Heizgrenze), 0..50; EEPROM-sensitive |
| 2072 | `hc_a_setpoint_flow_constant` | UINT16 | RW | °C | Heating flow setpoint, constant-flow circuits only (HKA03), 20..90; EEPROM-sensitive |
| 2074 | `hc_b_setpoint_flow_constant` | UINT16 | RW | °C | Heating flow setpoint, constant-flow circuits only (HKB03), 20..90; EEPROM-sensitive |
| 2076 | `hc_c_setpoint_flow_constant` | UINT16 | RW | °C | Heating flow setpoint, constant-flow circuits only (HKC03), 20..90; EEPROM-sensitive |
| 2078 | `hc_d_setpoint_flow_constant` | UINT16 | RW | °C | Heating flow setpoint, constant-flow circuits only (HKD03), 20..90; EEPROM-sensitive |
| 2080 | `hc_e_setpoint_flow_constant` | UINT16 | RW | °C | Heating flow setpoint, constant-flow circuits only (HKE03), 20..90; EEPROM-sensitive |
| 2082 | `hc_f_setpoint_flow_constant` | UINT16 | RW | °C | Heating flow setpoint, constant-flow circuits only (HKF03), 20..90; EEPROM-sensitive |
| 2084 | `hc_g_setpoint_flow_constant` | UINT16 | RW | °C | Heating flow setpoint, constant-flow circuits only (HKG03), 20..90; EEPROM-sensitive |
| 2086 | `hc_a_room_setpoint_cool_normal` | FLOAT | RW | °C | Room setpoint cooling normal (HKA50), 15..30; EEPROM-sensitive |
| 2088 | `hc_b_room_setpoint_cool_normal` | FLOAT | RW | °C | Room setpoint cooling normal (HKB50), 15..30; EEPROM-sensitive |
| 2090 | `hc_c_room_setpoint_cool_normal` | FLOAT | RW | °C | Room setpoint cooling normal (HKC50), 15..30; EEPROM-sensitive |
| 2092 | `hc_d_room_setpoint_cool_normal` | FLOAT | RW | °C | Room setpoint cooling normal (HKD50), 15..30; EEPROM-sensitive |
| 2094 | `hc_e_room_setpoint_cool_normal` | FLOAT | RW | °C | Room setpoint cooling normal (HKE50), 15..30; EEPROM-sensitive |
| 2096 | `hc_f_room_setpoint_cool_normal` | FLOAT | RW | °C | Room setpoint cooling normal (HKF50), 15..30; EEPROM-sensitive |
| 2098 | `hc_g_room_setpoint_cool_normal` | FLOAT | RW | °C | Room setpoint cooling normal (HKG50), 15..30; EEPROM-sensitive |
| 2100 | `hc_a_room_setpoint_cool_eco` | FLOAT | RW | °C | Room setpoint cooling ECO (HKA51), 15..30; EEPROM-sensitive |
| 2102 | `hc_b_room_setpoint_cool_eco` | FLOAT | RW | °C | Room setpoint cooling ECO (HKB51), 15..30; EEPROM-sensitive |
| 2104 | `hc_c_room_setpoint_cool_eco` | FLOAT | RW | °C | Room setpoint cooling ECO (HKC51), 15..30; EEPROM-sensitive |
| 2106 | `hc_d_room_setpoint_cool_eco` | FLOAT | RW | °C | Room setpoint cooling ECO (HKD51), 15..30; EEPROM-sensitive |
| 2108 | `hc_e_room_setpoint_cool_eco` | FLOAT | RW | °C | Room setpoint cooling ECO (HKE51), 15..30; EEPROM-sensitive |
| 2110 | `hc_f_room_setpoint_cool_eco` | FLOAT | RW | °C | Room setpoint cooling ECO (HKF51), 15..30; EEPROM-sensitive |
| 2112 | `hc_g_room_setpoint_cool_eco` | FLOAT | RW | °C | Room setpoint cooling ECO (HKG51), 15..30; EEPROM-sensitive |
| 2114 | `hc_a_cooling_limit` | UINT16 | RW | °C | Cooling limit (HKA58, Kühlgrenze), 0..36; 0 disables the limit; EEPROM-sensitive |
| 2116 | `hc_b_cooling_limit` | UINT16 | RW | °C | Cooling limit (HKB58, Kühlgrenze), 0..36; 0 disables the limit; EEPROM-sensitive |
| 2118 | `hc_c_cooling_limit` | UINT16 | RW | °C | Cooling limit (HKC58, Kühlgrenze), 0..36; 0 disables the limit; EEPROM-sensitive |
| 2120 | `hc_d_cooling_limit` | UINT16 | RW | °C | Cooling limit (HKD58, Kühlgrenze), 0..36; 0 disables the limit; EEPROM-sensitive |
| 2122 | `hc_e_cooling_limit` | UINT16 | RW | °C | Cooling limit (HKE58, Kühlgrenze), 0..36; 0 disables the limit; EEPROM-sensitive |
| 2124 | `hc_f_cooling_limit` | UINT16 | RW | °C | Cooling limit (HKF58, Kühlgrenze), 0..36; 0 disables the limit; EEPROM-sensitive |
| 2126 | `hc_g_cooling_limit` | UINT16 | RW | °C | Cooling limit (HKG58, Kühlgrenze), 0..36; 0 disables the limit; EEPROM-sensitive |
| 2128 | `hc_a_setpoint_flow_cooling` | UINT16 | RW | °C | Cooling flow setpoint (HKA53), 8..30; EEPROM-sensitive |
| 2130 | `hc_b_setpoint_flow_cooling` | UINT16 | RW | °C | Cooling flow setpoint (HKB53), 8..30; EEPROM-sensitive |
| 2132 | `hc_c_setpoint_flow_cooling` | UINT16 | RW | °C | Cooling flow setpoint (HKC53), 8..30; EEPROM-sensitive |
| 2134 | `hc_d_setpoint_flow_cooling` | UINT16 | RW | °C | Cooling flow setpoint (HKD53), 8..30; EEPROM-sensitive |
| 2136 | `hc_e_setpoint_flow_cooling` | UINT16 | RW | °C | Cooling flow setpoint (HKE53), 8..30; EEPROM-sensitive |
| 2138 | `hc_f_setpoint_flow_cooling` | UINT16 | RW | °C | Cooling flow setpoint (HKF53), 8..30; EEPROM-sensitive |
| 2140 | `hc_g_setpoint_flow_cooling` | UINT16 | RW | °C | Cooling flow setpoint (HKG53), 8..30; EEPROM-sensitive |
| 2142 | `external_demand_temp_heating` | UINT16 | RW | °C | External demand temperature heating (PH003), 20..65; EEPROM-sensitive |
| 2144 | `external_demand_temp_cooling` | UINT16 | RW | °C | External demand temperature cooling (PC004), 10..25; EEPROM-sensitive |
| 2146 | `bivalence_point_1_17` | INT16 | RW | °C | Bivalence point 1 (BV002), -20..20; EEPROM-sensitive |
| 2148 | `bivalence_point_2_17` | INT16 | RW | °C | Bivalence point 2 (BV003), -20..20; EEPROM-sensitive |
| 2150 | `solar_operating_mode_17` | UINT16 | RW | - | Solar operating mode (SC002): 0=Automatic, 1=Domestic Water, 2=Heat Storage, 3=DHW+Heat Storage, 4=Heat Source/Pool; EEPROM-sensitive |
| 2152 | `dhw_setpoint` | FLOAT | RW | °C | Freshwater DHW setpoint (FW030, Frischwasser-Solltemperatur), 35..60; EEPROM-sensitive. The Rev.1 table types it as a single-byte value, but a hardware capture (idm-heatpump-hass issue #364) proved it is an IEEE-754 float pair spanning 2152-2153, low word first |

Updated 1.x firmware carries a post-2016 PV supplement (iDM support
documentation; not in the 2016 table). When the detection probe at address 74
responds, these registers join the 1.7 map — the four PV values accept the
same volatile GLT writes as on the shared family:

| Address | Name | Type | Access | Unit | Notes |
|---------|------|------|--------|------|-------|
| 74 | `pv_surplus` | FLOAT | RW | kW | PV surplus written by the energy manager |
| 76 | `electric_heater_power` | FLOAT | RW | kW |  |
| 78 | `pv_production` | FLOAT | RW | kW |  |
| 82 | `house_consumption` | FLOAT | RW | kW |  |
| 4122 | `power_consumption_hp` | FLOAT | RO | kW | Current power draw; probed on its own, also present on units without the PV block and then possibly only via FC03 |

## Notes

- Address 1004 (internal message): message numbers 020–999 — read as 16-bit value.
- Address 1050/1052 are not readable on systems with a separating heat exchanger (TWT); use 1068/1070 instead.
- Address 1072 (flow rate heat sink) is only available with a separating heat exchanger (TWT).
  The official IDM doc lists UCHAR, but field reads (idm-heatpump-hass discussion #516) show a
  word-swapped FLOAT32 like the sibling temperatures; plants without a TWT answer `-1.0`.
- Address 1712 (DHW charge demand): write 0 to end the charge — it does not stop on storage temperature.
- Address 1999 (error acknowledge) must not be written permanently.
- Addresses 1710/1711 (heat/cool demand) should be written cyclically so demands survive a restart.
