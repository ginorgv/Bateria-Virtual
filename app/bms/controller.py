"""Controlador del BMS: protecciones, estados, contactor, balanceo y límites.

Es la capa que decide **como un BMS real**:

- evalúa protecciones con retardo de disparo y reposición (enclavadas);
- abre el contactor ante un fallo y lo cierra con pre-carga cuando se le manda;
- habilita el balanceo pasivo solo cuando procede;
- publica límites dinámicos (CCL/DCL/CVL/DVL) con el motivo del derrateo.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.battery.pack import BatteryPack
from app.bms.codes import BmsState, FaultBits, WarningBits
from app.bms.protections import PROTECTIONS, ProtectionSpec
from app.simulation.snapshot import Snapshot

PRECHARGE_S = 0.5
PRECHARGE_TIMEOUT_S = 2.0
BALANCE_START_V = 3.42
BALANCE_STOP_V = 3.40

OTP_TRIP_C = 60.0
OTP_RESET_C = 55.0
OTP_WARN_C = 50.0
UTP_TRIP_C = 0.0
UTP_RESET_C = 5.0
UTP_WARN_C = 2.0

TEMP_SENSOR_MIN_C = -40.0
TEMP_SENSOR_MAX_C = 100.0
IMBALANCE_WARN_V = 0.050
OCP_TRIP_FACTOR = 1.20
SHORT_FACTOR = 3.0


@dataclass(frozen=True)
class Measurement:
    """Magnitudes del pack en el instante de evaluar protecciones."""

    voltages: tuple[float, ...]
    temps: tuple[float, ...]
    current: float
    soc_pct: float
    temp_c: float


@dataclass
class _ProtectionState:
    spec: ProtectionSpec
    tripped: bool = False
    over_s: float = 0.0  # tiempo acumulado con la condición de disparo
    recover_s: float = 0.0  # tiempo acumulado con la condición de reposición


class BmsController:
    def __init__(self, pack: BatteryPack) -> None:
        self.pack = pack
        self.state = BmsState.OFF  # hasta que termine la pre-carga del contactor
        self.contactor_cmd = True
        self.contactor_closed = False
        self.warnings = WarningBits.NONE
        self.faults = FaultBits.NONE
        self.balancing_mask = 0
        self.external_warning = WarningBits.NONE  # avisos inyectados (p. ej. COMM_TIMEOUT)

        self._protections = {spec.key: _ProtectionState(spec) for spec in PROTECTIONS}
        self._precharge_s = 0.0
        self._reset_pending = False

    # --- Mandos -----------------------------------------------------------
    def request_reset(self) -> None:
        """Pide reposición de fallos (se aplica en el siguiente paso)."""
        self._reset_pending = True

    @property
    def has_faults(self) -> bool:
        return self.faults != FaultBits.NONE

    # --- Ciclo ------------------------------------------------------------
    def step(self, dt: float) -> None:
        """Evalúa protecciones y actualiza contactor, estado y balanceo."""
        dt = max(0.0, dt)
        measurement = self.measure()

        if self._reset_pending:
            self._reset_pending = False
            for protection in self._protections.values():
                protection.tripped = False
                protection.over_s = 0.0
                protection.recover_s = 0.0
            self._precharge_s = 0.0

        self._update_protections(measurement, dt)
        self._update_contactor(dt)
        self._update_warnings(measurement)
        self._update_state(measurement)
        self._update_balancing(measurement)

        self.pack.balancing_mask = self.balancing_mask

    def measure(self) -> Measurement:
        pack = self.pack
        return Measurement(
            voltages=pack.cell_voltages_v(),
            temps=pack.cell_temps_c(),
            current=pack.current_a,
            soc_pct=pack.soc_pct,
            temp_c=pack.temp_c,
        )

    # --- Protecciones -----------------------------------------------------
    def _conditions(self, m: Measurement) -> dict[str, tuple[bool, bool]]:
        """(condición de disparo, condición de reposición) por protección."""
        chemistry = self.pack.chemistry
        vmax, vmin = max(m.voltages), min(m.voltages)
        tmax, tmin = max(m.temps), min(m.temps)
        current = m.current
        base_ccl, base_dcl = self._base_limits()
        short_a = self.pack.capacity_ah * chemistry.max_discharge_c * SHORT_FACTOR

        return {
            "ovp": (
                vmax >= chemistry.v_max,
                vmax <= chemistry.v_max - 0.05,
            ),
            "uvp": (
                vmin <= chemistry.v_min,
                vmin >= chemistry.v_min + 0.10,
            ),
            "otp": (tmax >= OTP_TRIP_C, tmax <= OTP_RESET_C),
            "utp": (
                current > 0.5 and tmin <= UTP_TRIP_C,
                current <= 0.5 or tmin >= UTP_RESET_C,
            ),
            "occp": (
                current >= base_ccl * OCP_TRIP_FACTOR,
                current <= base_ccl,
            ),
            "docp": (
                current <= -base_dcl * OCP_TRIP_FACTOR,
                current >= -base_dcl,
            ),
            "short": (
                abs(current) >= short_a,
                abs(current) <= short_a * 0.8,
            ),
            "sensor": (
                tmin < TEMP_SENSOR_MIN_C or tmax > TEMP_SENSOR_MAX_C,
                TEMP_SENSOR_MIN_C <= tmin and tmax <= TEMP_SENSOR_MAX_C,
            ),
            "weld": (
                not self.contactor_cmd and abs(current) > 2.0,
                self.contactor_cmd or abs(current) < 1.0,
            ),
            "precharge": (
                self.contactor_cmd
                and not self.contactor_closed
                and not self.has_faults
                and self._precharge_s > PRECHARGE_TIMEOUT_S,
                not self.contactor_cmd or self.contactor_closed,
            ),
        }

    def _update_protections(self, m: Measurement, dt: float) -> None:
        conditions = self._conditions(m)
        for key, protection in self._protections.items():
            trip, recover = conditions[key]
            if protection.tripped:
                protection.recover_s = protection.recover_s + dt if recover else 0.0
                if protection.recover_s >= protection.spec.reset_delay_s:
                    protection.tripped = False
                    protection.recover_s = 0.0
            else:
                protection.over_s = protection.over_s + dt if trip else 0.0
                if protection.over_s >= protection.spec.trip_delay_s:
                    protection.tripped = True
                    protection.over_s = 0.0

        faults = FaultBits.NONE
        for protection in self._protections.values():
            if protection.tripped:
                faults |= protection.spec.fault
        self.faults = faults

    # --- Contactor --------------------------------------------------------
    def _update_contactor(self, dt: float) -> None:
        if self.has_faults:
            self.contactor_closed = False
            self._precharge_s = 0.0
        elif self.contactor_cmd:
            if not self.contactor_closed:
                self._precharge_s += dt
                if not self.pack.precharge_blocked and self._precharge_s >= PRECHARGE_S:
                    self.contactor_closed = True
        else:
            self.contactor_closed = False
            self._precharge_s = 0.0
        self.pack.contactor_closed = self.contactor_closed

    # --- Estado y avisos --------------------------------------------------
    def _update_warnings(self, m: Measurement) -> None:
        chemistry = self.pack.chemistry
        vmax, vmin = max(m.voltages), min(m.voltages)
        tmax, tmin = max(m.temps), min(m.temps)
        base_ccl, base_dcl = self._base_limits()

        warnings = self.external_warning
        if vmax >= chemistry.charge_target_v + 0.05:
            warnings |= WarningBits.CELL_OV
        if vmin <= chemistry.discharge_min_v + 0.10:
            warnings |= WarningBits.CELL_UV
        if tmax >= OTP_WARN_C:
            warnings |= WarningBits.OVERTEMP
        if m.current > 0.5 and tmin <= UTP_WARN_C:
            warnings |= WarningBits.UNDERTEMP
        if m.current > base_ccl:
            warnings |= WarningBits.OCP_CHARGE
        if m.current < -base_dcl:
            warnings |= WarningBits.OCP_DISCHARGE
        if vmax - vmin > IMBALANCE_WARN_V:
            warnings |= WarningBits.IMBALANCE
        self.warnings = warnings

    def _update_state(self, m: Measurement) -> None:
        if self.has_faults:
            state = BmsState.FAULT
        elif not self.contactor_closed:
            state = BmsState.OFF
        elif m.current > 0.5:
            state = BmsState.CHARGE
        elif m.current < -0.5:
            state = BmsState.DISCHARGE
        else:
            state = BmsState.STANDBY
        self.state = state

    # --- Balanceo ---------------------------------------------------------
    def _update_balancing(self, m: Measurement) -> None:
        allowed = self.state is not BmsState.FAULT and m.current >= -0.5
        mask = 0
        for index, cell in enumerate(self.pack.cell_states):
            threshold = BALANCE_STOP_V if cell.balancing else BALANCE_START_V
            if allowed and m.voltages[index] >= threshold:
                mask |= 1 << index
        self.balancing_mask = mask

    # --- Límites ----------------------------------------------------------
    def _base_limits(self) -> tuple[float, float]:
        """CCL/DCL físicos por temperatura (sin derrateo por tensión ni fallos)."""
        chemistry = self.pack.chemistry
        temp = self.pack.temp_c
        if temp < 0.0:
            charge_factor, discharge_factor = 0.0, 0.3
        elif temp < 10.0:
            charge_factor, discharge_factor = 0.6, 0.8
        elif temp <= 40.0:
            charge_factor, discharge_factor = 1.0, 1.0
        else:
            factor = max(0.0, 1.0 - (temp - 40.0) / 20.0)
            charge_factor = discharge_factor = factor
        return (
            self.pack.capacity_ah * chemistry.max_charge_c * charge_factor,
            self.pack.capacity_ah * chemistry.max_discharge_c * discharge_factor,
        )

    def _compute_limits(
        self, m: Measurement | None = None
    ) -> tuple[float, float, float, float, tuple[str, ...]]:
        chemistry = self.pack.chemistry
        m = m or self.measure()
        ccl, dcl = self._base_limits()
        reasons: list[str] = []

        if m.temp_c < 0.0:
            reasons.append("low_temp")
        elif m.temp_c > 40.0:
            reasons.append("high_temp")

        vmax, vmin = max(m.voltages), min(m.voltages)
        if vmax >= chemistry.charge_target_v - 0.01:
            ccl = min(ccl, self.pack.capacity_ah * 0.05)
            reasons.append("cell_ov")
        if vmin <= chemistry.discharge_min_v + 0.05:
            dcl = min(dcl, self.pack.capacity_ah * 0.05)
            reasons.append("cell_uv")
        if m.soc_pct >= 99.5:
            reasons.append("soc_high")
        if m.soc_pct <= 0.5:
            reasons.append("soc_low")
        if self.has_faults:
            ccl = dcl = 0.0
            reasons.insert(0, "fault")

        cvl = chemistry.charge_target_v * self.pack.cells
        dvl = chemistry.discharge_min_v * self.pack.cells
        return ccl, dcl, cvl, dvl, tuple(reasons)

    def limits(self) -> tuple[float, float, float, float]:
        ccl, dcl, cvl, dvl, _ = self._compute_limits()
        return ccl, dcl, cvl, dvl

    # --- Publicación ------------------------------------------------------
    def snapshot(self, timestamp: float, uptime_s: float) -> Snapshot:
        pack = self.pack
        voltages = pack.cell_voltages_v()
        measure = Measurement(
            voltages=voltages,
            temps=pack.cell_temps_c(),
            current=pack.current_a,
            soc_pct=pack.soc_pct,
            temp_c=pack.temp_c,
        )
        ccl, dcl, cvl, dvl, reasons = self._compute_limits(measure)
        return Snapshot(
            timestamp=timestamp,
            uptime_s=uptime_s,
            cell_voltages_v=voltages,
            cell_temps_c=measure.temps,
            pack_voltage_v=sum(voltages),
            pack_current_a=pack.current_a,
            soc_pct=pack.soc_pct,
            soh_pct=pack.soh_pct,
            cycles=pack.cycles,
            balancing_mask=self.balancing_mask,
            state=int(self.state),
            warnings=int(self.warnings),
            faults=int(self.faults),
            ccl_a=ccl,
            dcl_a=dcl,
            cvl_v=cvl,
            dvl_v=dvl,
            ambient_c=pack.ambient_c,
            contactor_closed=self.contactor_closed,
            sim_speed=pack.speed,
            limit_reasons=reasons,
        )

    def protections_report(self) -> list[dict[str, object]]:
        report: list[dict[str, object]] = []
        for key, protection in self._protections.items():
            report.append(
                {
                    "key": key,
                    "fault": protection.spec.fault.name,
                    "description": protection.spec.description,
                    "trip_delay_s": protection.spec.trip_delay_s,
                    "reset_delay_s": protection.spec.reset_delay_s,
                    "tripped": protection.tripped,
                    "trip_elapsed_s": round(protection.over_s, 2),
                    "recover_elapsed_s": round(protection.recover_s, 2),
                }
            )
        return report
