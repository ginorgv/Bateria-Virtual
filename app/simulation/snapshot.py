"""Snapshot inmutable del estado de la batería.

Todos los adaptadores (Modbus, REST, MQTT) publican **este mismo objeto** en el
mismo instante, de modo que cualquier consumidor ve valores coherentes.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Snapshot:
    """Foto del estado del pack en un instante concreto."""

    timestamp: float  # epoch (s)
    uptime_s: float
    cell_voltages_v: tuple[float, ...]
    cell_temps_c: tuple[float, ...]  # sensores del pack (no una por celda)
    pack_voltage_v: float
    pack_current_a: float  # + carga, - descarga
    soc_pct: float
    soh_pct: float
    cycles: float
    balancing_mask: int
    state: int
    warnings: int
    faults: int
    ccl_a: float  # límite de corriente de carga
    dcl_a: float  # límite de corriente de descarga
    cvl_v: float  # tensión objetivo de carga
    dvl_v: float  # tensión mínima de descarga
    ambient_c: float
    contactor_closed: bool
    sim_speed: float
    limit_reasons: tuple[str, ...] = ()
