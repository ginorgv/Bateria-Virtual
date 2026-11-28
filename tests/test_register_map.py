"""Tests del mapa de registros (contrato Modbus)."""

from __future__ import annotations

import pytest

from app.protocols.register_map import (
    CELL_BASE,
    HOLDING_DEFS,
    PACK_CURRENT,
    SIM_SPEED,
    SOC,
    TELEMETRY_SIZE,
    build_input_registers,
    decode_raw,
    encode_raw,
    input_register_defs,
)
from app.simulation.snapshot import Snapshot


def make_snapshot(**overrides: object) -> Snapshot:
    values: dict[str, object] = {
        "timestamp": 0.0,
        "uptime_s": 0.0,
        "cell_voltages_v": tuple([3.3] * 16),
        "cell_temps_c": (25.0, 25.5, 24.5, 26.0),
        "pack_voltage_v": 52.8,
        "pack_current_a": -40.0,
        "soc_pct": 62.5,
        "soh_pct": 100.0,
        "cycles": 12.0,
        "balancing_mask": 0b101,
        "state": 3,
        "warnings": 0,
        "faults": 0,
        "ccl_a": 100.0,
        "dcl_a": 100.0,
        "cvl_v": 55.2,
        "dvl_v": 44.8,
        "ambient_c": 22.0,
        "contactor_closed": True,
        "sim_speed": 1.0,
    }
    values.update(overrides)
    return Snapshot(**values)  # type: ignore[arg-type]


def test_encode_u16_satura() -> None:
    assert encode_raw(10.0) == 10
    assert encode_raw(-1.0) == 0
    assert encode_raw(70000.0) == 0xFFFF
    assert encode_raw(3.3, 0.001) == 3300


def test_encode_s16_dos_complementos() -> None:
    # -40.0 A con escala 0.1 A/cuenta => -400 cuentas => 0x10000 - 400
    assert encode_raw(-40.0, 0.1, signed=True) == 0x10000 - 400
    assert encode_raw(-5, 1.0, signed=True) == 0xFFFB
    assert decode_raw(0xFFFB, 1.0, signed=True) == -5
    assert decode_raw(encode_raw(-40.0, 0.1, signed=True), 0.1, signed=True) == pytest.approx(-40.0)


def test_escala_invalida() -> None:
    with pytest.raises(ValueError):
        encode_raw(1.0, 0.0)


def test_build_input_registers_longitud_y_valores() -> None:
    registers = build_input_registers(make_snapshot())
    assert len(registers) == TELEMETRY_SIZE
    assert registers[CELL_BASE] == 3300
    assert registers[PACK_CURRENT] == 0x10000 - 400
    assert decode_raw(registers[PACK_CURRENT], 0.1, signed=True) == pytest.approx(-40.0)
    assert registers[SOC] == 625
    assert registers[SIM_SPEED] == 10


def test_sin_direcciones_duplicadas() -> None:
    addresses = [d.address for d in input_register_defs(16)] + [d.address for d in HOLDING_DEFS]
    assert len(addresses) == len(set(addresses))


def test_celdas_fuera_de_rango() -> None:
    with pytest.raises(ValueError):
        input_register_defs(17)


def test_snapshot_con_menos_celdas_no_desborda() -> None:
    registers = build_input_registers(make_snapshot(cell_voltages_v=(3.2, 3.25)))
    assert registers[CELL_BASE] == 3200
    assert registers[CELL_BASE + 1] == 3250
    assert registers[CELL_BASE + 2] == 0
