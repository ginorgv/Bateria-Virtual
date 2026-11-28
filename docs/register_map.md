# Mapa de registros Modbus TCP

> Generado desde `app/protocols/register_map.py` (fuente única).
> Servidor: `0.0.0.0:<puerto>` · *unit id* configurable (`BMS_MODBUS_UNIT_ID`, por defecto 1).
> Funciones soportadas: `03` (holding), `04` (input), `06` y `16` (escritura).

## Registros de entrada (FC4) — telemetría (16 celdas)

| Dirección | Nombre | Descripción | Escala | Unidad | Acceso |
|---|---|---|---|---|---|
| `0x0000` | `cell_1_voltage` | Tensión de la celda 1 | 0.001 | V | R |
| `0x0001` | `cell_2_voltage` | Tensión de la celda 2 | 0.001 | V | R |
| `0x0002` | `cell_3_voltage` | Tensión de la celda 3 | 0.001 | V | R |
| `0x0003` | `cell_4_voltage` | Tensión de la celda 4 | 0.001 | V | R |
| `0x0004` | `cell_5_voltage` | Tensión de la celda 5 | 0.001 | V | R |
| `0x0005` | `cell_6_voltage` | Tensión de la celda 6 | 0.001 | V | R |
| `0x0006` | `cell_7_voltage` | Tensión de la celda 7 | 0.001 | V | R |
| `0x0007` | `cell_8_voltage` | Tensión de la celda 8 | 0.001 | V | R |
| `0x0008` | `cell_9_voltage` | Tensión de la celda 9 | 0.001 | V | R |
| `0x0009` | `cell_10_voltage` | Tensión de la celda 10 | 0.001 | V | R |
| `0x000A` | `cell_11_voltage` | Tensión de la celda 11 | 0.001 | V | R |
| `0x000B` | `cell_12_voltage` | Tensión de la celda 12 | 0.001 | V | R |
| `0x000C` | `cell_13_voltage` | Tensión de la celda 13 | 0.001 | V | R |
| `0x000D` | `cell_14_voltage` | Tensión de la celda 14 | 0.001 | V | R |
| `0x000E` | `cell_15_voltage` | Tensión de la celda 15 | 0.001 | V | R |
| `0x000F` | `cell_16_voltage` | Tensión de la celda 16 | 0.001 | V | R |
| `0x0010` | `temp_1` | Temperatura de celdas | 0.1 | °C | R |
| `0x0011` | `temp_2` | Temperatura sensor 2 | 0.1 | °C | R |
| `0x0012` | `temp_3` | Temperatura sensor 3 | 0.1 | °C | R |
| `0x0013` | `temp_4` | Temperatura sensor 4 | 0.1 | °C | R |
| `0x0020` | `pack_voltage` | Tensión del pack | 0.01 | V | R |
| `0x0021` | `pack_current` | Corriente del pack (+carga / -descarga) | 0.1 | A | R |
| `0x0022` | `soc` | Estado de carga | 0.1 | % | R |
| `0x0023` | `soh` | Estado de salud | 0.1 | % | R |
| `0x0024` | `cell_vmax` | Tensión de la celda más alta | 0.001 | V | R |
| `0x0025` | `cell_vmin` | Tensión de la celda más baja | 0.001 | V | R |
| `0x0026` | `cell_delta` | Diferencia entre celda máxima y mínima | 0.001 | V | R |
| `0x0027` | `cell_tmax` | Temperatura máxima | 0.1 | °C | R |
| `0x0028` | `cycles` | Ciclos equivalentes | 1 | ciclos | R |
| `0x0029` | `balancing_mask` | Bitmask de celdas en balanceo | 1 | - | R |
| `0x002A` | `bms_state` | Estado del BMS | 1 | - | R |
| `0x002B` | `warnings` | Avisos activos (bitfield) | 1 | - | R |
| `0x002C` | `faults` | Fallos activos (bitfield) | 1 | - | R |
| `0x0030` | `ccl` | Límite de corriente de carga | 0.1 | A | R |
| `0x0031` | `dcl` | Límite de corriente de descarga | 0.1 | A | R |
| `0x0032` | `cvl` | Tensión objetivo de carga | 0.01 | V | R |
| `0x0033` | `dvl` | Tensión mínima de descarga | 0.01 | V | R |
| `0x0034` | `ambient` | Temperatura ambiente | 0.1 | °C | R |
| `0x0035` | `contactor` | Estado del contactor (1 cerrado) | 1 | - | R |
| `0x0036` | `sim_speed` | Factor de velocidad de simulación | 0.1 | x | R |

## Registros de control (FC3/FC6/FC16)

> Los registros `0x0000-0x00FF` también se publican en *holding* (mismos valores,
> solo lectura práctica) para clientes que únicamente implementan FC3. Se
> sobrescriben en cada tick, así que **no** escribas en ellos.

| Dirección | Nombre | Descripción | Escala | Unidad | Acceso |
|---|---|---|---|---|---|
| `0x0100` | `contactor_cmd` | Comando de contactor (1 = cerrar) | 1 | - | R/W |
| `0x0101` | `fault_reset` | Escribir 1 para reponer fallos | 1 | - | W |
| `0x0110` | `sim_speed_cmd` | Velocidad de simulación (x10) | 0.1 | x | R/W |
| `0x0120` | `current_setpoint` | Corriente impuesta (+carga / -descarga) | 0.1 | A | R/W |
| `0x0130` | `fault_inject` | Código de fallo a inyectar (ver catálogo) | 1 | - | W |
| `0x0131` | `fault_clear` | Escribir 1 para limpiar los fallos inyectados | 1 | - | W |
| `0x0140` | `ambient_cmd` | Temperatura ambiente impuesta | 0.1 | °C | R/W |

## Bitfields

### Warnings (`0x002B`)

| Bit | Nombre | Significado |
|---|---|---|
| 0 | `CELL_OV` | Celda cerca de sobretensión |
| 1 | `CELL_UV` | Celda cerca de subtensión |
| 2 | `OVERTEMP` | Temperatura alta (aviso) |
| 3 | `UNDERTEMP` | Temperatura baja |
| 4 | `OCP_CHARGE` | Corriente de carga alta |
| 5 | `OCP_DISCHARGE` | Corriente de descarga alta |
| 6 | `IMBALANCE` | Desbalance entre celdas |
| 7 | `COMM_TIMEOUT` | Timeout de comunicación |

### Faults (`0x002C`)

| Bit | Nombre | Significado |
|---|---|---|
| 0 | `OVP` | Sobretensión |
| 1 | `UVP` | Subtensión |
| 2 | `OTP` | Sobretemperatura |
| 3 | `UTP` | Subtemperatura |
| 4 | `OCCP` | Sobrecorriente de carga |
| 5 | `DOCP` | Sobrecorriente de descarga |
| 6 | `SHORT_CIRCUIT` | Cortocircuito |
| 7 | `CONTACTOR_WELDED` | Contactor soldado |
| 8 | `SENSOR_FAULT` | Sensor de temperatura defectuoso |
| 9 | `PRECHARGE_FAIL` | Fallo de pre-carga |

### Estados (`0x002A`) — `INIT`=0, `STANDBY`=1, `CHARGE`=2, `DISCHARGE`=3, `FAULT`=4, `OFF`=5
