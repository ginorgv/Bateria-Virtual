"""Fallos inyectables: catálogo y aplicación de efectos al pack/BMS.

Un fallo inyectado modifica **magnitudes medidas** (tensiones, temperaturas,
corriente) o **estado de hardware** (contactor soldado, pre-carga bloqueada),
de forma que el BMS reacciona como ante un fallo real.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.battery.pack import BatteryPack
from app.bms.codes import WarningBits
from app.bms.controller import BmsController


@dataclass(frozen=True)
class FaultSpec:
    code: int
    key: str
    label: str
    description: str
    default_duration_s: float  # 0 = permanente hasta limpiar
    magnitude: float = 0.0
    unit: str = "-"
    per_cell: bool = False


CATALOG: tuple[FaultSpec, ...] = (
    FaultSpec(1, "cell_ov", "Sobretensión de celda", "Suma un offset a la tensión medida de una celda", 60.0, 0.45, "V", True),
    FaultSpec(2, "cell_uv", "Subtensión de celda", "Resta un offset a la tensión medida de una celda", 60.0, 0.95, "V", True),
    FaultSpec(3, "cell_imbalance", "Desbalance de celda", "Aumenta la tensión de una celda para crear ΔV", 120.0, 0.06, "V", True),
    FaultSpec(4, "overtemp", "Sobretemperatura", "Suma un offset a los sensores de temperatura", 120.0, 42.0, "°C"),
    FaultSpec(5, "undertemp", "Baja temperatura", "Resta un offset a los sensores de temperatura", 120.0, 30.0, "°C"),
    FaultSpec(6, "ocp_discharge", "Sobrecorriente de descarga", "Añade corriente de descarga parásita", 30.0, 150.0, "A"),
    FaultSpec(7, "ocp_charge", "Sobrecorriente de carga", "Añade corriente de carga parásita", 30.0, 75.0, "A"),
    FaultSpec(8, "short_circuit", "Cortocircuito", "Añade corriente extrema de descarga", 10.0, 400.0, "A"),
    FaultSpec(9, "contactor_welded", "Contactor soldado", "La corriente sigue fluyendo con el contactor abierto", 0.0),
    FaultSpec(10, "precharge_fail", "Fallo de pre-carga", "El contactor nunca llega a cerrar", 0.0),
    FaultSpec(11, "temp_sensor_fault", "Sensor de temperatura averiado", "Fuerza una lectura de temperatura fuera de rango", 120.0, 150.0, "°C"),
    FaultSpec(12, "comm_timeout", "Pérdida de comunicación", "Activa el aviso COMM_TIMEOUT", 0.0),
)

BY_KEY: dict[str, FaultSpec] = {spec.key: spec for spec in CATALOG}
BY_CODE: dict[int, FaultSpec] = {spec.code: spec for spec in CATALOG}


@dataclass
class ActiveFault:
    spec: FaultSpec
    cell: int
    magnitude: float
    remaining_s: float | None  # None = permanente
    started_at_s: float


class FaultInjector:
    def __init__(self, pack: BatteryPack, bms: BmsController) -> None:
        self._pack = pack
        self._bms = bms
        self._active: dict[str, ActiveFault] = {}
        self._elapsed_s = 0.0

    # --- Consulta ---------------------------------------------------------
    @property
    def active(self) -> list[ActiveFault]:
        return list(self._active.values())

    def active_payload(self) -> list[dict[str, object]]:
        return [
            {
                "code": fault.spec.code,
                "key": fault.spec.key,
                "label": fault.spec.label,
                "cell": fault.cell,
                "magnitude": fault.magnitude,
                "remaining_s": None if fault.remaining_s is None else round(fault.remaining_s, 1),
                "elapsed_s": round(self._elapsed_s - fault.started_at_s, 1),
            }
            for fault in self._active.values()
        ]

    # --- Control ----------------------------------------------------------
    def inject(
        self,
        code: int | str,
        duration_s: float | None = None,
        cell: int = 0,
        magnitude: float | None = None,
    ) -> ActiveFault:
        spec = BY_CODE.get(code) if isinstance(code, int) else BY_KEY.get(str(code))
        if spec is None:
            raise KeyError(f"Fallo desconocido: {code}")

        duration = spec.default_duration_s if duration_s is None else max(0.0, duration_s)
        fault = ActiveFault(
            spec=spec,
            cell=max(0, min(cell, self._pack.cells - 1)),
            magnitude=spec.magnitude if magnitude is None else magnitude,
            remaining_s=None if duration == 0 else duration,
            started_at_s=self._elapsed_s,
        )
        self._active[spec.key] = fault
        return fault

    def clear(self, code: int | str | None = None) -> int:
        if code is None:
            removed = len(self._active)
            self._active.clear()
        else:
            spec = BY_CODE.get(code) if isinstance(code, int) else BY_KEY.get(str(code))
            removed = 1 if spec and self._active.pop(spec.key, None) else 0
        self._reset_effects()
        return removed

    # --- Ciclo ------------------------------------------------------------
    def apply(self, dt: float) -> None:
        """Aplica los efectos activos y descuenta su duración."""
        self._elapsed_s += max(0.0, dt)
        self._reset_effects()
        for fault in self._active.values():
            self._apply_effect(fault)

        for key in list(self._active):
            fault = self._active[key]
            if fault.remaining_s is None:
                continue
            fault.remaining_s -= max(0.0, dt)
            if fault.remaining_s <= 0.0:
                del self._active[key]
                self._reset_effects()
                for remaining in self._active.values():
                    self._apply_effect(remaining)

    def _reset_effects(self) -> None:
        pack = self._pack
        pack.voltage_bias_by_cell.clear()
        pack.extra_temp_c = 0.0
        pack.temp_override_c = None
        pack.extra_current_a = 0.0
        pack.contactor_welded = False
        pack.precharge_blocked = False
        self._bms.external_warning = WarningBits.NONE

    def _apply_effect(self, fault: ActiveFault) -> None:
        pack = self._pack
        key = fault.spec.key
        magnitude = abs(fault.magnitude)

        if key == "cell_ov":
            pack.voltage_bias_by_cell[fault.cell] = (
                pack.voltage_bias_by_cell.get(fault.cell, 0.0) + magnitude
            )
        elif key == "cell_uv":
            pack.voltage_bias_by_cell[fault.cell] = (
                pack.voltage_bias_by_cell.get(fault.cell, 0.0) - magnitude
            )
        elif key == "cell_imbalance":
            pack.voltage_bias_by_cell[fault.cell] = (
                pack.voltage_bias_by_cell.get(fault.cell, 0.0) + magnitude
            )
        elif key == "overtemp":
            pack.extra_temp_c += magnitude
        elif key == "undertemp":
            pack.extra_temp_c -= magnitude
        elif key == "ocp_discharge":
            pack.extra_current_a -= magnitude
        elif key == "ocp_charge":
            pack.extra_current_a += magnitude
        elif key == "short_circuit":
            pack.extra_current_a -= magnitude
        elif key == "contactor_welded":
            pack.contactor_welded = True
        elif key == "precharge_fail":
            pack.precharge_blocked = True
        elif key == "temp_sensor_fault":
            pack.temp_override_c = magnitude
        elif key == "comm_timeout":
            self._bms.external_warning |= WarningBits.COMM_TIMEOUT
