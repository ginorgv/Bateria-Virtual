"""Catálogo de protecciones del BMS.

Cada protección tiene umbral de disparo, umbral de reposición (histéresis),
retardo de disparo y retardo de reposición. El disparo es **enclavado**: aunque
la magnitud se recupere, el fallo permanece hasta que se repone manualmente o
se cumple el tiempo de reposición.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.bms.codes import FaultBits, WarningBits


@dataclass(frozen=True)
class ProtectionSpec:
    key: str
    fault: FaultBits
    warning: WarningBits | None
    trip_delay_s: float
    reset_delay_s: float
    description: str


PROTECTIONS: tuple[ProtectionSpec, ...] = (
    ProtectionSpec(
        key="ovp",
        fault=FaultBits.OVP,
        warning=WarningBits.CELL_OV,
        trip_delay_s=1.0,
        reset_delay_s=3.0,
        description="Sobretensión de celda",
    ),
    ProtectionSpec(
        key="uvp",
        fault=FaultBits.UVP,
        warning=WarningBits.CELL_UV,
        trip_delay_s=1.0,
        reset_delay_s=3.0,
        description="Subtensión de celda",
    ),
    ProtectionSpec(
        key="otp",
        fault=FaultBits.OTP,
        warning=WarningBits.OVERTEMP,
        trip_delay_s=2.0,
        reset_delay_s=10.0,
        description="Sobretemperatura",
    ),
    ProtectionSpec(
        key="utp",
        fault=FaultBits.UTP,
        warning=WarningBits.UNDERTEMP,
        trip_delay_s=2.0,
        reset_delay_s=10.0,
        description="Carga con batería bajo cero",
    ),
    ProtectionSpec(
        key="occp",
        fault=FaultBits.OCCP,
        warning=WarningBits.OCP_CHARGE,
        trip_delay_s=0.5,
        reset_delay_s=3.0,
        description="Sobrecorriente de carga",
    ),
    ProtectionSpec(
        key="docp",
        fault=FaultBits.DOCP,
        warning=WarningBits.OCP_DISCHARGE,
        trip_delay_s=0.5,
        reset_delay_s=3.0,
        description="Sobrecorriente de descarga",
    ),
    ProtectionSpec(
        key="short",
        fault=FaultBits.SHORT_CIRCUIT,
        warning=None,
        trip_delay_s=0.05,
        reset_delay_s=5.0,
        description="Cortocircuito (corriente extrema)",
    ),
    ProtectionSpec(
        key="sensor",
        fault=FaultBits.SENSOR_FAULT,
        warning=None,
        trip_delay_s=0.2,
        reset_delay_s=5.0,
        description="Sensor de temperatura fuera de rango",
    ),
    ProtectionSpec(
        key="weld",
        fault=FaultBits.CONTACTOR_WELDED,
        warning=None,
        trip_delay_s=0.5,
        reset_delay_s=5.0,
        description="Contactor soldado (circula corriente con el contacto abierto)",
    ),
    ProtectionSpec(
        key="precharge",
        fault=FaultBits.PRECHARGE_FAIL,
        warning=None,
        trip_delay_s=0.5,
        reset_delay_s=5.0,
        description="Fallo de pre-carga (el contactor no cierra)",
    ),
)
