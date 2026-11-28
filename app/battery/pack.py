"""Pack de celdas en serie con modelo eléctrico 1-RC por celda y térmico.

Solo **física**: no decide protecciones ni balanceo (eso es `app/bms/controller.py`).
El BMS escribe `balancing_mask` y `contactor_closed` antes de cada paso.

Por cada celda *i*:

    V_i      = OCV(soc_i) + h_i + I·R0_i(soc_i, T) + V_RC,i
    dV_RC/dt = I/C1 − V_RC/(R1_i·C1)
    dh/dt    = (h_objetivo(I) − h) / τ_h
    soc_i    = soc_i + (I − I_balanceo)·dt / 3600 / C_i · 100

Térmico (un nodo para el pack + gradiente entre celdas):

    C_th·dT/dt = Σ(I²·R0_i + V_RC,i²/R1_i) + P_balanceo − K·(T − T_amb)

Convenio de signos: **I > 0 carga**, I < 0 descarga.
"""

from __future__ import annotations

import math
import random
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.battery.chemistry import Chemistry, default_chemistry

BALANCE_CURRENT_A = 0.08
TEMP_SENSOR_COUNT = 4
MAX_PACK_TEMP_C = 80.0


@dataclass
class CellState:
    """Estado interno de una celda."""

    soc_pct: float
    capacity_ah: float
    r0_scale: float = 1.0
    r1_scale: float = 1.0
    v_rc: float = 0.0
    hyst_v: float = 0.0
    balancing: bool = False


class BatteryPack:
    """Pack de ``cells`` celdas en serie con desbalance y dispersión deterministas."""

    def __init__(
        self,
        chemistry: Chemistry | None = None,
        cells: int = 16,
        capacity_ah: float = 100.0,
        soc_pct: float = 62.0,
        ambient_c: float = 22.0,
        seed: int = 42,
        ocv_csv: str | Path | None = None,
    ) -> None:
        if not 1 <= cells <= 16:
            raise ValueError("cells debe estar entre 1 y 16 (bloque de registros de celdas)")

        self.chemistry = chemistry or default_chemistry(capacity_ah, ocv_csv)
        self.cells = cells
        self.capacity_ah = capacity_ah
        self.ambient_c = ambient_c
        self.temp_c = ambient_c + 1.0
        self.speed = 1.0
        self.current_a = 0.0
        self.setpoint_a = 0.0
        self.contactor_closed = True
        self.balancing_mask = 0
        self.soh_pct = 100.0
        self.cycles = 12.0

        # Efectos inyectables (Fase 6). El FaultInjector los refresca en cada paso.
        self.voltage_bias_by_cell: dict[int, float] = {}
        self.extra_temp_c = 0.0
        self.temp_override_c: float | None = None
        self.extra_current_a = 0.0
        self.contactor_welded = False
        self.precharge_blocked = False

        self.heat_capacity_j_k = 45_000.0 * capacity_ah / 100.0
        self.dissipation_w_k = 15.0 * capacity_ah / 100.0

        self._throughput_ah = 0.0
        self._heat_w = 0.0
        self._elapsed_s = 0.0

        rng = random.Random(seed)
        self.cell_states: list[CellState] = [
            CellState(
                soc_pct=min(100.0, max(0.0, soc_pct + rng.uniform(-0.4, 0.4))),
                capacity_ah=capacity_ah * (1.0 + rng.uniform(-0.015, 0.015)),
                r0_scale=1.0 + rng.uniform(-0.10, 0.10),
                r1_scale=1.0 + rng.uniform(-0.10, 0.10),
            )
            for _ in range(cells)
        ]

    # --- Comandos ---------------------------------------------------------
    def set_current(self, amps: float) -> None:
        self.setpoint_a = amps

    def set_ambient(self, celsius: float) -> None:
        self.ambient_c = celsius

    def set_speed(self, factor: float) -> None:
        self.speed = max(0.1, min(60.0, factor))

    # --- Propiedades ------------------------------------------------------
    @property
    def soc_pct(self) -> float:
        return sum(cell.soc_pct for cell in self.cell_states) / len(self.cell_states)

    def effective_capacity_ah(self, cell: CellState) -> float:
        return cell.capacity_ah * self.soh_pct / 100.0

    # --- Persistencia -----------------------------------------------------
    def export_state(self) -> dict[str, Any]:
        """Estado que sobrevive a un reinicio (no incluye regímenes transitorios)."""
        return {
            "cells_soc_pct": [round(cell.soc_pct, 4) for cell in self.cell_states],
            "soh_pct": round(self.soh_pct, 4),
            "cycles": round(self.cycles, 3),
            "throughput_ah": round(self._throughput_ah, 3),
            "temp_c": round(self.temp_c, 3),
        }

    def import_state(self, state: Mapping[str, Any]) -> bool:
        """Restaura un estado exportado. Devuelve ``False`` si no es válido."""
        try:
            socs = [float(value) for value in state["cells_soc_pct"]]  # type: ignore[index]
        except (KeyError, TypeError, ValueError):
            return False
        if len(socs) != self.cells:
            return False

        try:
            soh = float(state.get("soh_pct", 100.0))
            cycles = float(state.get("cycles", 12.0))
            throughput = float(state.get("throughput_ah", 0.0))
            temp = float(state.get("temp_c", self.ambient_c + 1.0))
        except (TypeError, ValueError):
            return False

        for cell, soc in zip(self.cell_states, socs):
            cell.soc_pct = min(100.0, max(0.0, soc))
            cell.v_rc = 0.0
            cell.hyst_v = 0.0
        self.soh_pct = min(100.0, max(80.0, soh))
        self.cycles = max(0.0, cycles)
        self._throughput_ah = max(0.0, throughput)
        self.temp_c = min(MAX_PACK_TEMP_C, max(self.ambient_c, temp))
        return True

    # --- Dinámica ---------------------------------------------------------
    def step(self, dt: float) -> None:
        """Avanza ``dt`` segundos de tiempo simulado."""
        dt = max(0.0, dt)
        self._elapsed_s += dt

        for index, cell in enumerate(self.cell_states):
            cell.balancing = bool(self.balancing_mask & (1 << index))

        # Un contactor soldado no corta la corriente; la corriente parásita es un fallo externo.
        closed = self.contactor_closed or self.contactor_welded
        current = self.setpoint_a if closed else 0.0
        current += self.extra_current_a
        if dt > 0.0:
            current = self._limit_by_soc(current, dt)
        self.current_a = current

        if dt <= 0.0:
            return

        hours = dt / 3600.0
        for cell in self.cell_states:
            net_a = current - (BALANCE_CURRENT_A if cell.balancing else 0.0)
            capacity = self.effective_capacity_ah(cell)
            cell.soc_pct = min(
                100.0,
                max(0.0, cell.soc_pct + net_a * hours / capacity * 100.0),
            )
            self._update_rc(cell, current, dt)
            self._update_hysteresis(cell, current, dt)

        heat_w = self._heat_generation(current)
        self._heat_w = heat_w
        dissipated = self.dissipation_w_k * (self.temp_c - self.ambient_c)
        self.temp_c = min(
            MAX_PACK_TEMP_C,
            max(self.ambient_c, self.temp_c + (heat_w - dissipated) * dt / self.heat_capacity_j_k),
        )

        self._throughput_ah += abs(current) * hours
        self.soh_pct = max(80.0, 100.0 - 2.5e-5 * self._throughput_ah)
        self.cycles = 12.0 + self._throughput_ah / (2.0 * self.capacity_ah)

    def _limit_by_soc(self, current: float, dt: float) -> float:
        """Impide que una celda se salga de 0–100 % de SoC en este paso."""
        hours = dt / 3600.0
        if current > 0.0:
            headroom = min(
                (100.0 - cell.soc_pct) / 100.0 * self.effective_capacity_ah(cell)
                for cell in self.cell_states
            )
            return min(current, max(0.0, headroom / hours))
        if current < 0.0:
            available = min(
                cell.soc_pct / 100.0 * self.effective_capacity_ah(cell)
                for cell in self.cell_states
            )
            return max(current, -max(0.0, available / hours))
        return 0.0

    def _update_rc(self, cell: CellState, current: float, dt: float) -> None:
        r1 = self._r1(cell)
        tau = max(1e-6, r1 * self.chemistry.c1_f)
        alpha = math.exp(-dt / tau)
        cell.v_rc = cell.v_rc * alpha + current * r1 * (1.0 - alpha)

    def _update_hysteresis(self, cell: CellState, current: float, dt: float) -> None:
        if abs(current) > 1.0:
            target = math.copysign(self.chemistry.hysteresis_v / 2.0, current)
        elif abs(current) < 0.2:
            target = 0.0  # en reposo la histéresis se relaja lentamente
        else:
            target = cell.hyst_v
        beta = math.exp(-dt / self.chemistry.hysteresis_tau_s)
        cell.hyst_v = target + (cell.hyst_v - target) * beta

    def _heat_generation(self, current: float) -> float:
        heat = 0.0
        for cell in self.cell_states:
            r0 = self._r0(cell)
            r1 = self._r1(cell)
            heat += current**2 * r0 + (cell.v_rc**2) / r1
            if cell.balancing:
                heat += BALANCE_CURRENT_A * self.chemistry.charge_target_v
        return heat

    # --- Derivados --------------------------------------------------------
    def _r0(self, cell: CellState) -> float:
        return self.chemistry.r0(cell.soc_pct, self.temp_c) * cell.r0_scale

    def _r1(self, cell: CellState) -> float:
        return self.chemistry.r1(cell.soc_pct, self.temp_c) * cell.r1_scale

    def cell_voltages_v(self) -> tuple[float, ...]:
        voltages: list[float] = []
        for index, cell in enumerate(self.cell_states):
            voltage = (
                self.chemistry.ocv(cell.soc_pct)
                + cell.hyst_v
                + self.current_a * self._r0(cell)
                + cell.v_rc
            )
            voltages.append(voltage + self.voltage_bias_by_cell.get(index, 0.0))
        return tuple(voltages)

    def cell_temps_c(self) -> tuple[float, ...]:
        """Temperatura de los 4 sensores (gradiente mayor en el centro del pack)."""
        if self.temp_override_c is not None:
            return tuple(self.temp_override_c for _ in range(TEMP_SENSOR_COUNT))

        count = self.cells
        center = (count - 1) / 2.0 if count > 1 else 0.0
        gradient = min(1.5, self._heat_w / 60.0)
        base_temp = self.temp_c + self.extra_temp_c
        per_cell = [
            base_temp + (gradient * (1.0 - abs(i - center) / center) if center else 0.0)
            for i in range(count)
        ]
        sensors: list[float] = []
        for sensor in range(TEMP_SENSOR_COUNT):
            start = sensor * count // TEMP_SENSOR_COUNT
            end = (sensor + 1) * count // TEMP_SENSOR_COUNT
            chunk = per_cell[start:end] or [base_temp]
            sensors.append(sum(chunk) / len(chunk))
        return tuple(sensors)
