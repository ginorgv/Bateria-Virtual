"""Tests de persistencia: export/import del pack y restauración del motor."""

from __future__ import annotations

import json
import time

import pytest

from app.battery.pack import BatteryPack
from app.config import Settings
from app.simulation.engine import SimulationEngine
from app.simulation.persistence import StateStore


def test_export_import_roundtrip() -> None:
    pack = BatteryPack(cells=16, capacity_ah=100.0, soc_pct=62.0, ambient_c=22.0, seed=42)
    pack.set_current(-20.0)
    for _ in range(60):
        pack.step(60.0)
    state = pack.export_state()

    other = BatteryPack(cells=16, capacity_ah=100.0, soc_pct=50.0, ambient_c=22.0, seed=42)
    assert other.import_state(state)
    assert other.soc_pct == pytest.approx(pack.soc_pct, abs=1e-4)
    assert other.soh_pct == pytest.approx(pack.soh_pct)
    assert other.cycles == pytest.approx(pack.cycles)


def test_import_rechaza_estados_invalidos() -> None:
    pack = BatteryPack(cells=16)
    assert not pack.import_state({"cells_soc_pct": [50.0]})  # faltan celdas
    assert not pack.import_state({})
    assert not pack.import_state({"cells_soc_pct": ["x"] * 16})


def test_import_satura_valores_absurdos() -> None:
    pack = BatteryPack(cells=16)
    state = {
        "cells_soc_pct": [150.0] + [50.0] * 15,
        "soh_pct": 10.0,
        "cycles": -5.0,
        "throughput_ah": -1.0,
        "temp_c": 500.0,
    }
    assert pack.import_state(state)
    assert pack.cell_states[0].soc_pct == 100.0
    assert pack.soh_pct == 80.0
    assert pack.cycles == 0.0
    assert pack.temp_c <= 80.0


def test_store_guarda_y_carga(tmp_path) -> None:
    store = StateStore(tmp_path / "state.json", max_age_s=3600)
    assert store.load() is None

    store.save({"cells_soc_pct": [1.0, 2.0]})
    data = store.load()
    assert data is not None
    assert data["cells_soc_pct"] == [1.0, 2.0]
    assert data["version"] == 1


def test_store_ignora_estado_caducado(tmp_path) -> None:
    path = tmp_path / "state.json"
    path.write_text(
        json.dumps({"version": 1, "saved_at": time.time() - 10 * 3600, "cells_soc_pct": [1.0]}),
        encoding="utf-8",
    )
    assert StateStore(path, max_age_s=3600).load() is None


def test_store_ignora_json_corrupto(tmp_path) -> None:
    path = tmp_path / "state.json"
    path.write_text("{esto no es json", encoding="utf-8")
    assert StateStore(path).load() is None


def test_motor_restaura_el_soc_tras_reinicio(tmp_path) -> None:
    settings = Settings(
        modbus_enabled=False,
        persist=True,
        persist_interval_s=1.0,
        data_dir=str(tmp_path),
        seed=42,
    )
    engine = SimulationEngine(settings)
    engine.controls.current_a = -40.0
    for _ in range(60):
        engine.step(60.0)
    soc = engine.battery.soc_pct
    assert soc < 60.0
    engine.save_state()

    restarted = SimulationEngine(settings)
    assert restarted.battery.soc_pct == pytest.approx(soc, abs=0.02)


def test_motor_sin_estado_arranca_en_el_soc_inicial(tmp_path) -> None:
    settings = Settings(modbus_enabled=False, persist=True, data_dir=str(tmp_path), initial_soc_pct=55.0)
    engine = SimulationEngine(settings)
    assert engine.battery.soc_pct == pytest.approx(55.0, abs=0.5)
