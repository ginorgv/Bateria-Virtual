"""Escenarios YAML reproducibles (ejecución offline, más rápida que tiempo real).

Un escenario define un perfil de potencia/corriente, temperatura ambiente y
fallos programados. El resultado es una traza CSV más un resumen con la línea
de tiempo de fallos.
"""

from __future__ import annotations

import csv
import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from app.bms.codes import BmsState, FaultBits, WarningBits, flag_names
from app.config import Settings
from app.simulation.engine import SimulationEngine


@dataclass(frozen=True)
class ProfileStep:
    until_h: float
    power_w: float | None = None
    current_a: float | None = None
    ambient_c: float | None = None


@dataclass(frozen=True)
class ScheduledFault:
    t_h: float
    code: str
    duration_s: float | None = None
    cell: int = 0
    magnitude: float | None = None


@dataclass(frozen=True)
class Scenario:
    name: str
    duration_h: float
    dt_s: float = 1.0
    seed: int = 42
    initial_soc_pct: float | None = None
    ambient_c: float = 22.0
    profile: tuple[ProfileStep, ...] = ()
    faults: tuple[ScheduledFault, ...] = ()
    log_every_s: float = 60.0


@dataclass
class ScenarioResult:
    summary: dict[str, Any]
    rows: list[dict[str, Any]]


def load_scenario(path: str | Path) -> Scenario:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("El escenario debe ser un objeto YAML")

    duration_h = float(data.get("duration_h", 1.0))
    dt_s = float(data.get("dt_s", 1.0))
    if duration_h <= 0 or dt_s <= 0:
        raise ValueError("duration_h y dt_s deben ser mayores que 0")

    profile = tuple(
        sorted(
            (
                ProfileStep(
                    until_h=float(step["until_h"]),
                    power_w=None if step.get("power_w") is None else float(step["power_w"]),
                    current_a=None if step.get("current_a") is None else float(step["current_a"]),
                    ambient_c=None if step.get("ambient_c") is None else float(step["ambient_c"]),
                )
                for step in data.get("profile", [])
            ),
            key=lambda step: step.until_h,
        )
    )
    faults = tuple(
        sorted(
            (
                ScheduledFault(
                    t_h=float(item["t_h"]),
                    code=str(item["code"]),
                    duration_s=None if item.get("duration_s") is None else float(item["duration_s"]),
                    cell=int(item.get("cell", 0)),
                    magnitude=None if item.get("magnitude") is None else float(item["magnitude"]),
                )
                for item in data.get("faults", [])
            ),
            key=lambda fault: fault.t_h,
        )
    )

    initial_soc = data.get("initial_soc_pct")
    return Scenario(
        name=str(data.get("name") or Path(path).stem),
        duration_h=duration_h,
        dt_s=dt_s,
        seed=int(data.get("seed", 42)),
        initial_soc_pct=None if initial_soc is None else float(initial_soc),
        ambient_c=float(data.get("ambient_c", 22.0)),
        profile=profile,
        faults=faults,
        log_every_s=float(data.get("log_every_s", 60.0)),
    )


def run_scenario(scenario: Scenario) -> ScenarioResult:
    settings = Settings(
        modbus_enabled=False,
        persist=False,
        sim_dt_ms=max(10, int(round(scenario.dt_s * 1000.0))),
        seed=scenario.seed,
        initial_soc_pct=scenario.initial_soc_pct if scenario.initial_soc_pct is not None else 62.0,
        ambient_c=scenario.ambient_c,
    )
    engine = SimulationEngine(settings)
    engine.controls.ambient_c = scenario.ambient_c

    total_steps = max(1, int(round(scenario.duration_h * 3600.0 / scenario.dt_s)))
    log_every = max(1, int(round(scenario.log_every_s / scenario.dt_s)))
    profile = list(scenario.profile)
    pending = list(scenario.faults)
    profile_index = 0

    rows: list[dict[str, Any]] = []
    timeline: list[dict[str, Any]] = []
    last_faults = 0
    energy_charge_wh = 0.0
    energy_discharge_wh = 0.0
    cell_v_min = math.inf
    cell_v_max = -math.inf
    cell_t_max = -math.inf

    for step in range(total_steps):
        t_s = step * scenario.dt_s
        t_h = t_s / 3600.0

        while profile_index + 1 < len(profile) and t_h > profile[profile_index].until_h:
            profile_index += 1
        if profile:
            current_step = profile[profile_index]
            if current_step.ambient_c is not None:
                engine.controls.ambient_c = current_step.ambient_c
            if current_step.current_a is not None:
                engine.controls.current_a = current_step.current_a
            elif current_step.power_w is not None:
                voltage = engine.snapshot.pack_voltage_v or 3.2 * engine.battery.cells
                engine.controls.current_a = current_step.power_w / voltage

        while pending and pending[0].t_h <= t_h + 1e-9:
            fault = pending.pop(0)
            engine.injector.inject(fault.code, fault.duration_s, fault.cell, fault.magnitude)

        snapshot = engine.step()
        power_w = snapshot.pack_voltage_v * snapshot.pack_current_a
        delta_wh = power_w * scenario.dt_s / 3600.0
        if delta_wh >= 0:
            energy_charge_wh += delta_wh
        else:
            energy_discharge_wh += -delta_wh

        cell_v_min = min(cell_v_min, min(snapshot.cell_voltages_v))
        cell_v_max = max(cell_v_max, max(snapshot.cell_voltages_v))
        cell_t_max = max(cell_t_max, max(snapshot.cell_temps_c))

        if snapshot.faults != last_faults:
            timeline.append(
                {
                    "t_h": round(t_h, 3),
                    "faults": flag_names(FaultBits, snapshot.faults),
                    "state": BmsState(snapshot.state).name,
                }
            )
            last_faults = snapshot.faults

        if step % log_every == 0 or step == total_steps - 1:
            rows.append(
                {
                    "t_h": round(t_h, 4),
                    "soc_pct": round(snapshot.soc_pct, 3),
                    "soh_pct": round(snapshot.soh_pct, 4),
                    "pack_v": round(snapshot.pack_voltage_v, 3),
                    "pack_a": round(snapshot.pack_current_a, 2),
                    "power_w": round(power_w, 1),
                    "cell_v_min": round(min(snapshot.cell_voltages_v), 4),
                    "cell_v_max": round(max(snapshot.cell_voltages_v), 4),
                    "cell_t_max": round(max(snapshot.cell_temps_c), 2),
                    "state": BmsState(snapshot.state).name,
                    "warnings": "|".join(flag_names(WarningBits, snapshot.warnings)),
                    "faults": "|".join(flag_names(FaultBits, snapshot.faults)),
                    "ccl_a": round(snapshot.ccl_a, 1),
                    "dcl_a": round(snapshot.dcl_a, 1),
                }
            )

    summary = {
        "name": scenario.name,
        "duration_h": scenario.duration_h,
        "dt_s": scenario.dt_s,
        "steps": total_steps,
        "soc_start_pct": rows[0]["soc_pct"],
        "soc_end_pct": rows[-1]["soc_pct"],
        "soh_end_pct": rows[-1]["soh_pct"],
        "cell_v_min": round(cell_v_min, 4),
        "cell_v_max": round(cell_v_max, 4),
        "cell_t_max": round(cell_t_max, 2),
        "energy_charge_wh": round(energy_charge_wh, 1),
        "energy_discharge_wh": round(energy_discharge_wh, 1),
        "final_state": rows[-1]["state"],
        "fault_timeline": timeline,
    }
    return ScenarioResult(summary=summary, rows=rows)


def write_csv(result: ScenarioResult, path: str | Path) -> Path:
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    if not result.rows:
        raise ValueError("El resultado no tiene filas")
    with destination.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(result.rows[0].keys()))
        writer.writeheader()
        writer.writerows(result.rows)
    return destination


def write_summary(result: ScenarioResult, path: str | Path) -> Path:
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(result.summary, indent=2, ensure_ascii=False), encoding="utf-8")
    return destination
