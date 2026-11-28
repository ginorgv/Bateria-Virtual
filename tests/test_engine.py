"""Tests del modelo demo y del motor de simulación."""

from __future__ import annotations

import pytest

from app.config import Settings
from app.simulation.engine import SimulationEngine


def make_engine() -> SimulationEngine:
    return SimulationEngine(Settings(modbus_enabled=False))


def test_descarga_baja_soc() -> None:
    engine = make_engine()
    engine.controls.current_a = -50.0
    initial = engine.battery.soc_pct
    for _ in range(60):  # 60 pasos de 60 s = 1 h
        engine.step(60.0)
    assert engine.battery.soc_pct == pytest.approx(initial - 50.0, abs=1.5)
    assert engine.snapshot.pack_current_a == pytest.approx(-50.0)


def test_carga_sube_soc_y_satura_al_100() -> None:
    engine = make_engine()
    engine.controls.current_a = 50.0
    for _ in range(60):
        engine.step(60.0)
    # La corriente se limita al acercarse al 100 %: el pack queda practicamente lleno.
    assert 99.0 <= engine.battery.soc_pct <= 100.0


def test_contactor_abierto_corta_corriente() -> None:
    engine = make_engine()
    engine.controls.current_a = -50.0
    engine.controls.contactor_closed = False
    engine.step(1.0)
    assert engine.snapshot.pack_current_a == 0.0
    assert engine.snapshot.contactor_closed is False


def test_simulacion_determinista() -> None:
    first, second = make_engine(), make_engine()
    for engine in (first, second):
        engine.controls.current_a = -25.0
        for _ in range(120):
            engine.step(1.0)
    assert first.snapshot.soc_pct == second.snapshot.soc_pct
    assert first.snapshot.pack_voltage_v == second.snapshot.pack_voltage_v


def test_snapshot_publica_limites_y_celdas() -> None:
    engine = make_engine()
    snapshot = engine.snapshot
    assert len(snapshot.cell_voltages_v) == 16
    assert snapshot.cvl_v > snapshot.dvl_v
    assert snapshot.ccl_a > 0 and snapshot.dcl_a > 0
