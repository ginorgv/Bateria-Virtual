"""Motor de simulación: bucle de paso fijo y publicación de snapshots."""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from app.battery.pack import BatteryPack
from app.bms.controller import BmsController
from app.bms.faults import FaultInjector
from app.config import Settings
from app.simulation.persistence import StateStore
from app.simulation.snapshot import Snapshot

log = logging.getLogger(__name__)


@dataclass
class ControlState:
    """Mandos que comparten todos los adaptadores (Modbus, REST, MQTT).

    Es la **única** fuente de los setpoints, para que un adaptador no pise lo
    que ha escrito otro.
    """

    contactor_closed: bool = True
    current_a: float = 0.0  # + carga, - descarga
    ambient_c: float = 22.0
    speed: float = 1.0
    reset_requested: bool = False


class SimulationEngine:
    def __init__(self, settings: Settings, battery: BatteryPack | None = None) -> None:
        self.settings = settings
        self.battery = battery or BatteryPack(
            cells=settings.cells_series,
            capacity_ah=settings.cell_capacity_ah,
            soc_pct=settings.initial_soc_pct,
            ambient_c=settings.ambient_c,
            seed=settings.seed,
            ocv_csv=settings.ocv_csv,
        )
        self.controls = ControlState(ambient_c=settings.ambient_c, speed=settings.sim_speed)
        self.battery.set_speed(settings.sim_speed)
        self.bms = BmsController(self.battery)
        self.injector = FaultInjector(self.battery, self.bms)

        self._period_s = max(0.01, settings.sim_dt_ms / 1000.0)
        self._started = time.monotonic()
        self._ticks = 0
        self._last_step_ms = 0.0
        self._max_step_ms = 0.0
        self._state_store: StateStore | None = None
        self._last_save = time.monotonic()

        if settings.persist:
            state_path = Path(settings.data_dir) / "bms_state.json"
            self._state_store = StateStore(state_path, max_age_s=settings.state_max_age_h * 3600.0)
            restored = self._state_store.load()
            if restored and self.battery.import_state(restored):
                log.info(
                    "Estado restaurado desde %s: SoC %.1f %% · SoH %.1f %% · %.1f ciclos",
                    state_path,
                    self.battery.soc_pct,
                    self.battery.soh_pct,
                    self.battery.cycles,
                )
            else:
                log.info("Sin estado previo válido; arranque en SoC %.1f %%", self.battery.soc_pct)

        self._snapshot = self.bms.snapshot(time.time(), 0.0)
        self._listeners: list[Callable[[Snapshot], None]] = []
        self._before_step: list[Callable[[], None]] = []

    # --- Hooks ------------------------------------------------------------
    def on_snapshot(self, callback: Callable[[Snapshot], None]) -> None:
        """Se invoca tras cada paso con el snapshot recién calculado."""
        self._listeners.append(callback)

    def on_before_step(self, callback: Callable[[], None]) -> None:
        """Se invoca antes de cada paso (p. ej. para leer mandos de Modbus)."""
        self._before_step.append(callback)

    # --- Estado -----------------------------------------------------------
    @property
    def snapshot(self) -> Snapshot:
        return self._snapshot

    @property
    def ticks(self) -> int:
        return self._ticks

    @property
    def uptime_s(self) -> float:
        return time.monotonic() - self._started

    @property
    def period_s(self) -> float:
        return self._period_s

    @property
    def last_step_ms(self) -> float:
        return self._last_step_ms

    @property
    def max_step_ms(self) -> float:
        return self._max_step_ms

    # --- Operación --------------------------------------------------------
    def reset_faults(self) -> None:
        self.bms.request_reset()

    def save_state(self) -> None:
        """Guarda el estado si la persistencia está activa."""
        if self._state_store is not None:
            self._state_store.save(self.battery.export_state())
            self._last_save = time.monotonic()

    def step(self, dt: float | None = None) -> Snapshot:
        dt = self._period_s if dt is None else dt
        started = time.perf_counter()
        for callback in self._before_step:
            try:
                callback()
            except Exception:  # noqa: BLE001 - un adaptador no debe tumbar el motor
                log.exception("Error en hook on_before_step")

        self.battery.set_current(self.controls.current_a)
        self.battery.set_ambient(self.controls.ambient_c)
        self.battery.set_speed(self.controls.speed)

        self.bms.contactor_cmd = self.controls.contactor_closed
        if self.controls.reset_requested:
            self.controls.reset_requested = False
            self.bms.request_reset()

        sim_dt = dt * self.battery.speed
        self.injector.apply(sim_dt)
        self.bms.step(sim_dt)
        self.battery.step(sim_dt)
        # Segunda evaluación sin avanzar tiempo: el estado publicado (CHARGE/DISCHARGE,
        # contactor, límites) queda coherente con las medidas recién calculadas.
        self.bms.step(0.0)
        self._ticks += 1
        self._snapshot = self.bms.snapshot(time.time(), self.uptime_s)
        for callback in self._listeners:
            try:
                callback(self._snapshot)
            except Exception:  # noqa: BLE001
                log.exception("Error en listener on_snapshot")

        elapsed_ms = (time.perf_counter() - started) * 1000.0
        self._last_step_ms = elapsed_ms
        self._max_step_ms = max(self._max_step_ms, elapsed_ms)
        return self._snapshot

    async def run(self) -> None:
        """Bucle principal con paso fijo (compensa el tiempo de cálculo)."""
        while True:
            started = time.monotonic()
            self.step()
            if (
                self._state_store is not None
                and started - self._last_save >= self.settings.persist_interval_s
            ):
                self.save_state()
            elapsed = time.monotonic() - started
            await asyncio.sleep(max(0.001, self._period_s - elapsed))
