"""Estados, warnings y faults del BMS (bitfields compatibles con registros u16)."""

from __future__ import annotations

from enum import IntEnum, IntFlag


class BmsState(IntEnum):
    """Estado publicado en el registro 0x002A."""

    INIT = 0
    STANDBY = 1
    CHARGE = 2
    DISCHARGE = 3
    FAULT = 4
    OFF = 5


class WarningBits(IntFlag):
    """Avisos (registro 0x002B): informan, no abren el contactor."""

    NONE = 0
    CELL_OV = 1 << 0
    CELL_UV = 1 << 1
    OVERTEMP = 1 << 2
    UNDERTEMP = 1 << 3
    OCP_CHARGE = 1 << 4
    OCP_DISCHARGE = 1 << 5
    IMBALANCE = 1 << 6
    COMM_TIMEOUT = 1 << 7


class FaultBits(IntFlag):
    """Fallos (registro 0x002C): en la Fase 2 abrirán el contactor y quedarán enclavados."""

    NONE = 0
    OVP = 1 << 0
    UVP = 1 << 1
    OTP = 1 << 2
    UTP = 1 << 3
    OCCP = 1 << 4
    DOCP = 1 << 5
    SHORT_CIRCUIT = 1 << 6
    CONTACTOR_WELDED = 1 << 7
    SENSOR_FAULT = 1 << 8
    PRECHARGE_FAIL = 1 << 9


def flag_names(flag_cls: type[IntFlag], value: int) -> list[str]:
    """Nombres de los bits activos (para la API y los logs)."""
    return [member.name for member in flag_cls if member.value & value]
