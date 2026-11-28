"""Tests de escenarios YAML: ejecución, CSV y línea de tiempo de fallos."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.simulation.scenario import (
    ProfileStep,
    Scenario,
    ScheduledFault,
    load_scenario,
    run_scenario,
    write_csv,
)

ROOT = Path(__file__).resolve().parents[1]


def test_carga_de_ejemplo() -> None:
    scenario = load_scenario(ROOT / "scenarios" / "ciclo_solar.yaml")
    assert scenario.name == "ciclo_solar"
    assert scenario.duration_h == 24
    assert len(scenario.profile) == 4
    assert scenario.faults == ()


def test_ejemplo_con_fallo() -> None:
    scenario = load_scenario(ROOT / "scenarios" / "fallo_termico.yaml")
    assert len(scenario.faults) == 1
    assert scenario.faults[0].code == "overtemp"


def test_escenario_invalido(tmp_path) -> None:
    path = tmp_path / "malo.yaml"
    path.write_text("name: malo\nduration_h: 0\n", encoding="utf-8")
    with pytest.raises(ValueError):
        load_scenario(path)


def test_escenario_corto_genera_traza_y_fallo(tmp_path) -> None:
    scenario = Scenario(
        name="prueba",
        duration_h=0.05,  # 180 s
        dt_s=1.0,
        profile=(ProfileStep(until_h=1.0, current_a=-40.0),),
        faults=(ScheduledFault(t_h=0.02, code="cell_ov", cell=3, duration_s=30.0),),
        log_every_s=10.0,
    )
    result = run_scenario(scenario)

    assert result.rows
    assert result.summary["soc_end_pct"] < result.summary["soc_start_pct"]
    timeline = result.summary["fault_timeline"]
    assert timeline, "el escenario no registró fallos"
    assert any(entry["state"] == "FAULT" for entry in timeline)
    assert any("OVP" in entry["faults"] for entry in timeline)

    destination = write_csv(result, tmp_path / "traza.csv")
    content = destination.read_text(encoding="utf-8").splitlines()
    assert len(content) == len(result.rows) + 1
    assert "soc_pct" in content[0]
    assert "faults" in content[0]
