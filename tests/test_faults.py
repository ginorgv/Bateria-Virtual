"""Tests de la inyección de fallos y de sus efectos en el BMS."""

from __future__ import annotations

import pytest

from app.bms.codes import FaultBits, WarningBits
from app.bms.faults import BY_CODE, BY_KEY, CATALOG
from app.config import Settings
from app.simulation.engine import SimulationEngine


def make_engine() -> SimulationEngine:
    return SimulationEngine(Settings(modbus_enabled=False))


def run(engine: SimulationEngine, seconds: float, dt: float = 0.5) -> None:
    steps = max(1, int(round(seconds / dt)))
    for _ in range(steps):
        engine.step(dt)


def test_catalogo_coherente() -> None:
    codes = [spec.code for spec in CATALOG]
    keys = [spec.key for spec in CATALOG]
    assert len(codes) == len(set(codes))
    assert len(keys) == len(set(keys))
    assert set(BY_CODE) == set(codes)
    assert set(BY_KEY) == set(keys)


def test_cell_ov_dispara_ovp() -> None:
    engine = make_engine()
    engine.injector.inject("cell_ov", cell=3, duration_s=0)
    run(engine, 3.0)
    assert FaultBits.OVP in engine.bms.faults
    assert engine.bms.contactor_closed is False
    assert engine.battery.current_a == 0.0


def test_overtemp_dispara_otp() -> None:
    engine = make_engine()
    engine.injector.inject("overtemp")
    run(engine, 5.0)
    assert FaultBits.OTP in engine.bms.faults


def test_ocp_descarga_dispara_docp() -> None:
    engine = make_engine()
    engine.injector.inject("ocp_discharge", duration_s=0)
    run(engine, 2.0)
    assert FaultBits.DOCP in engine.bms.faults


def test_contactor_soldado_sigue_dando_corriente() -> None:
    engine = make_engine()
    engine.controls.current_a = -30.0
    run(engine, 1.0)  # deja terminar la pre-carga
    engine.controls.contactor_closed = False
    engine.injector.inject("contactor_welded", duration_s=0)
    run(engine, 2.0)
    assert FaultBits.CONTACTOR_WELDED in engine.bms.faults
    assert engine.battery.current_a == pytest.approx(-30.0)


def test_precarga_fallida() -> None:
    engine = make_engine()
    engine.injector.inject("precharge_fail", duration_s=0)
    run(engine, 4.0)
    assert FaultBits.PRECHARGE_FAIL in engine.bms.faults
    assert engine.bms.contactor_closed is False


def test_sensor_de_temperatura_fuera_de_rango() -> None:
    engine = make_engine()
    engine.injector.inject("temp_sensor_fault", duration_s=0)
    run(engine, 1.0)
    assert FaultBits.SENSOR_FAULT in engine.bms.faults


def test_comm_timeout_es_solo_aviso() -> None:
    engine = make_engine()
    engine.injector.inject("comm_timeout", duration_s=0)
    run(engine, 1.0)
    assert WarningBits.COMM_TIMEOUT in engine.bms.warnings
    assert engine.bms.faults == FaultBits.NONE


def test_fallo_temporal_expira() -> None:
    engine = make_engine()
    engine.injector.inject("overtemp", duration_s=1.0)
    run(engine, 3.0)
    assert engine.injector.active == []
    assert FaultBits.OTP not in engine.bms.faults


def test_clear_elimina_efectos() -> None:
    engine = make_engine()
    engine.injector.inject("overtemp", duration_s=0)
    run(engine, 1.0)
    engine.injector.clear()
    assert engine.injector.active == []
    run(engine, 0.5)
    assert engine.battery.extra_temp_c == 0.0


def test_codigo_desconocido() -> None:
    engine = make_engine()
    with pytest.raises(KeyError):
        engine.injector.inject(999)
