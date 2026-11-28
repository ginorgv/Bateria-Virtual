"""Mapa de registros Modbus: **única fuente de verdad**.

De aquí salen los valores que publica el servidor Modbus, el documento
``docs/register_map.md`` y el endpoint ``/api/v1/register-map``.

Si tu app espera el mapa de un BMS comercial concreto, se cambian las
direcciones/escalas en este módulo y el resto del sistema no se toca.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from app.bms.codes import BmsState
from app.simulation.snapshot import Snapshot

U16_MIN, U16_MAX = 0, 0xFFFF
S16_MIN, S16_MAX = -32768, 32767


def encode_raw(value: float, scale: float = 1.0, signed: bool = False) -> int:
    """Convierte un valor físico a un registro de 16 bits (dos complementos si es signed)."""
    if scale <= 0:
        raise ValueError("scale debe ser > 0")
    raw = int(round(value / scale))
    if signed:
        raw = max(S16_MIN, min(S16_MAX, raw))
        return raw & 0xFFFF
    return max(U16_MIN, min(U16_MAX, raw))


def decode_raw(raw: int, scale: float = 1.0, signed: bool = False) -> float:
    """Inversa de :func:`encode_raw`."""
    value = int(raw) & 0xFFFF
    if signed and value > S16_MAX:
        value -= 0x10000
    return value * scale


# --- Bloques de direcciones ------------------------------------------------
CELL_BASE = 0x0000
CELL_MAX = 16
TEMP_BASE = 0x0010
TEMP_COUNT = 4

PACK_VOLTAGE = 0x0020
PACK_CURRENT = 0x0021
SOC = 0x0022
SOH = 0x0023
CELL_VMAX = 0x0024
CELL_VMIN = 0x0025
CELL_DELTA = 0x0026
CELL_TMAX = 0x0027
CYCLES = 0x0028
BALANCING = 0x0029
STATE = 0x002A
WARNINGS = 0x002B
FAULTS = 0x002C
CCL = 0x0030
DCL = 0x0031
CVL = 0x0032
DVL = 0x0033
T_AMBIENT = 0x0034
CONTACTOR_STATE = 0x0035
SIM_SPEED = 0x0036

# --- Registros de control (holding, lectura/escritura) ---------------------
HR_CONTACTOR_CMD = 0x0100
HR_FAULT_RESET = 0x0101
HR_SIM_SPEED = 0x0110  # factor x10 (10 = 1.0x)
HR_CURRENT_SETPOINT = 0x0120  # 0.1 A, int16 (+ carga / - descarga)
HR_FAULT_INJECT = 0x0130  # código de fallo a inyectar (0 = nada)
HR_FAULT_CLEAR = 0x0131  # escribir 1 para limpiar los fallos inyectados
HR_AMBIENT = 0x0140  # 0.1 °C

TELEMETRY_SIZE = 0x0100  # registros 0x0000-0x00FF
DATA_SIZE = 0x0200  # bloque completo del datastore (incluye control)


@dataclass(frozen=True)
class RegisterDef:
    address: int
    name: str
    description: str
    scale: float
    unit: str
    access: str = "R"
    signed: bool = False
    value: Callable[[Snapshot], float] | None = None


def _cell_defs(cells: int) -> list[RegisterDef]:
    return [
        RegisterDef(
            address=CELL_BASE + i,
            name=f"cell_{i + 1}_voltage",
            description=f"Tensión de la celda {i + 1}",
            scale=0.001,
            unit="V",
            value=lambda s, i=i: s.cell_voltages_v[i] if i < len(s.cell_voltages_v) else 0.0,
        )
        for i in range(cells)
    ]


def _temp_defs() -> list[RegisterDef]:
    return [
        RegisterDef(
            address=TEMP_BASE + i,
            name=f"temp_{i + 1}",
            description=("Temperatura de celdas" if i == 0 else f"Temperatura sensor {i + 1}"),
            scale=0.1,
            unit="°C",
            value=lambda s, i=i: (
                s.cell_temps_c[i] if i < len(s.cell_temps_c) else s.ambient_c
            ),
        )
        for i in range(TEMP_COUNT)
    ]


_FIXED_INPUT_DEFS: tuple[RegisterDef, ...] = (
    RegisterDef(PACK_VOLTAGE, "pack_voltage", "Tensión del pack", 0.01, "V", value=lambda s: s.pack_voltage_v),
    RegisterDef(PACK_CURRENT, "pack_current", "Corriente del pack (+carga / -descarga)", 0.1, "A", signed=True, value=lambda s: s.pack_current_a),
    RegisterDef(SOC, "soc", "Estado de carga", 0.1, "%", value=lambda s: s.soc_pct),
    RegisterDef(SOH, "soh", "Estado de salud", 0.1, "%", value=lambda s: s.soh_pct),
    RegisterDef(CELL_VMAX, "cell_vmax", "Tensión de la celda más alta", 0.001, "V", value=lambda s: max(s.cell_voltages_v, default=0.0)),
    RegisterDef(CELL_VMIN, "cell_vmin", "Tensión de la celda más baja", 0.001, "V", value=lambda s: min(s.cell_voltages_v, default=0.0)),
    RegisterDef(CELL_DELTA, "cell_delta", "Diferencia entre celda máxima y mínima", 0.001, "V", value=lambda s: (max(s.cell_voltages_v, default=0.0) - min(s.cell_voltages_v, default=0.0))),
    RegisterDef(CELL_TMAX, "cell_tmax", "Temperatura máxima", 0.1, "°C", value=lambda s: max(s.cell_temps_c, default=s.ambient_c)),
    RegisterDef(CYCLES, "cycles", "Ciclos equivalentes", 1.0, "ciclos", value=lambda s: s.cycles),
    RegisterDef(BALANCING, "balancing_mask", "Bitmask de celdas en balanceo", 1.0, "-", value=lambda s: s.balancing_mask),
    RegisterDef(STATE, "bms_state", "Estado del BMS", 1.0, "-", value=lambda s: s.state),
    RegisterDef(WARNINGS, "warnings", "Avisos activos (bitfield)", 1.0, "-", value=lambda s: s.warnings),
    RegisterDef(FAULTS, "faults", "Fallos activos (bitfield)", 1.0, "-", value=lambda s: s.faults),
    RegisterDef(CCL, "ccl", "Límite de corriente de carga", 0.1, "A", value=lambda s: s.ccl_a),
    RegisterDef(DCL, "dcl", "Límite de corriente de descarga", 0.1, "A", value=lambda s: s.dcl_a),
    RegisterDef(CVL, "cvl", "Tensión objetivo de carga", 0.01, "V", value=lambda s: s.cvl_v),
    RegisterDef(DVL, "dvl", "Tensión mínima de descarga", 0.01, "V", value=lambda s: s.dvl_v),
    RegisterDef(T_AMBIENT, "ambient", "Temperatura ambiente", 0.1, "°C", value=lambda s: s.ambient_c),
    RegisterDef(CONTACTOR_STATE, "contactor", "Estado del contactor (1 cerrado)", 1.0, "-", value=lambda s: 1.0 if s.contactor_closed else 0.0),
    RegisterDef(SIM_SPEED, "sim_speed", "Factor de velocidad de simulación", 0.1, "x", value=lambda s: s.sim_speed),
)

HOLDING_DEFS: tuple[RegisterDef, ...] = (
    RegisterDef(HR_CONTACTOR_CMD, "contactor_cmd", "Comando de contactor (1 = cerrar)", 1.0, "-", access="R/W"),
    RegisterDef(HR_FAULT_RESET, "fault_reset", "Escribir 1 para reponer fallos", 1.0, "-", access="W"),
    RegisterDef(HR_SIM_SPEED, "sim_speed_cmd", "Velocidad de simulación (x10)", 0.1, "x", access="R/W"),
    RegisterDef(HR_CURRENT_SETPOINT, "current_setpoint", "Corriente impuesta (+carga / -descarga)", 0.1, "A", access="R/W", signed=True),
    RegisterDef(HR_FAULT_INJECT, "fault_inject", "Código de fallo a inyectar (ver catálogo)", 1.0, "-", access="W"),
    RegisterDef(HR_FAULT_CLEAR, "fault_clear", "Escribir 1 para limpiar los fallos inyectados", 1.0, "-", access="W"),
    RegisterDef(HR_AMBIENT, "ambient_cmd", "Temperatura ambiente impuesta", 0.1, "°C", access="R/W"),
)


def input_register_defs(cells: int = CELL_MAX) -> tuple[RegisterDef, ...]:
    """Definiciones de los registros de entrada (FC4) para ``cells`` celdas."""
    if not 1 <= cells <= CELL_MAX:
        raise ValueError(f"cells debe estar entre 1 y {CELL_MAX}")
    return (*_cell_defs(cells), *_temp_defs(), *_FIXED_INPUT_DEFS)


def build_input_registers(snapshot: Snapshot) -> list[int]:
    """Array de ``TELEMETRY_SIZE`` registros listo para el datastore."""
    registers = [0] * TELEMETRY_SIZE
    for definition in input_register_defs(len(snapshot.cell_voltages_v)):
        if definition.value is None or definition.address >= TELEMETRY_SIZE:
            continue
        registers[definition.address] = encode_raw(
            definition.value(snapshot), definition.scale, definition.signed
        )
    return registers


def register_map_payload(cells: int = CELL_MAX) -> list[dict[str, object]]:
    """Mapa serializable (API) de registros de entrada y de control."""
    payload: list[dict[str, object]] = []
    for definition in input_register_defs(cells):
        payload.append(
            {
                "address": definition.address,
                "hex": f"0x{definition.address:04X}",
                "name": definition.name,
                "description": definition.description,
                "type": "input",
                "access": definition.access,
                "scale": definition.scale,
                "unit": definition.unit,
                "signed": definition.signed,
            }
        )
    for definition in HOLDING_DEFS:
        payload.append(
            {
                "address": definition.address,
                "hex": f"0x{definition.address:04X}",
                "name": definition.name,
                "description": definition.description,
                "type": "holding",
                "access": definition.access,
                "scale": definition.scale,
                "unit": definition.unit,
                "signed": definition.signed,
            }
        )
    return payload


def register_map_markdown(cells: int = CELL_MAX) -> str:
    """Documento Markdown generado a partir de las definiciones."""

    def table(definitions: tuple[RegisterDef, ...] | list[RegisterDef]) -> list[str]:
        rows = [
            "| Dirección | Nombre | Descripción | Escala | Unidad | Acceso |",
            "|---|---|---|---|---|---|",
        ]
        for d in definitions:
            rows.append(
                f"| `0x{d.address:04X}` | `{d.name}` | {d.description} | "
                f"{d.scale:g} | {d.unit} | {d.access} |"
            )
        return rows

    lines = [
        "# Mapa de registros Modbus TCP",
        "",
        "> Generado desde `app/protocols/register_map.py` (fuente única).",
        "> Servidor: `0.0.0.0:<puerto>` · *unit id* configurable (`BMS_MODBUS_UNIT_ID`, por defecto 1).",
        "> Funciones soportadas: `03` (holding), `04` (input), `06` y `16` (escritura).",
        "",
        f"## Registros de entrada (FC4) — telemetría ({cells} celdas)",
        "",
        *table(input_register_defs(cells)),
        "",
        "## Registros de control (FC3/FC6/FC16)",
        "",
        "> Los registros `0x0000-0x00FF` también se publican en *holding* (mismos valores,",
        "> solo lectura práctica) para clientes que únicamente implementan FC3. Se\n"
        "> sobrescriben en cada tick, así que **no** escribas en ellos.",
        "",
        *table(HOLDING_DEFS),
        "",
        "## Bitfields",
        "",
        "### Warnings (`0x002B`)",
        "",
        "| Bit | Nombre | Significado |",
        "|---|---|---|",
        "| 0 | `CELL_OV` | Celda cerca de sobretensión |",
        "| 1 | `CELL_UV` | Celda cerca de subtensión |",
        "| 2 | `OVERTEMP` | Temperatura alta (aviso) |",
        "| 3 | `UNDERTEMP` | Temperatura baja |",
        "| 4 | `OCP_CHARGE` | Corriente de carga alta |",
        "| 5 | `OCP_DISCHARGE` | Corriente de descarga alta |",
        "| 6 | `IMBALANCE` | Desbalance entre celdas |",
        "| 7 | `COMM_TIMEOUT` | Timeout de comunicación |",
        "",
        "### Faults (`0x002C`)",
        "",
        "| Bit | Nombre | Significado |",
        "|---|---|---|",
        "| 0 | `OVP` | Sobretensión |",
        "| 1 | `UVP` | Subtensión |",
        "| 2 | `OTP` | Sobretemperatura |",
        "| 3 | `UTP` | Subtemperatura |",
        "| 4 | `OCCP` | Sobrecorriente de carga |",
        "| 5 | `DOCP` | Sobrecorriente de descarga |",
        "| 6 | `SHORT_CIRCUIT` | Cortocircuito |",
        "| 7 | `CONTACTOR_WELDED` | Contactor soldado |",
        "| 8 | `SENSOR_FAULT` | Sensor de temperatura defectuoso |",
        "| 9 | `PRECHARGE_FAIL` | Fallo de pre-carga |",
        "",
        f"### Estados (`0x002A`) — `{BmsState.INIT.name}`={BmsState.INIT.value}, "
        f"`{BmsState.STANDBY.name}`={BmsState.STANDBY.value}, "
        f"`{BmsState.CHARGE.name}`={BmsState.CHARGE.value}, "
        f"`{BmsState.DISCHARGE.name}`={BmsState.DISCHARGE.value}, "
        f"`{BmsState.FAULT.name}`={BmsState.FAULT.value}, "
        f"`{BmsState.OFF.name}`={BmsState.OFF.value}",
        "",
    ]
    return "\n".join(lines)
