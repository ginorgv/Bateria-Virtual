"""Química de la celda y parámetros del circuito equivalente 1-RC."""

from __future__ import annotations

import csv
import logging
from dataclasses import dataclass, field
from pathlib import Path

log = logging.getLogger(__name__)

DEFAULT_OCV_CSV = Path(__file__).parent / "data" / "lfp_ocv.csv"

# Respaldo si el CSV no está disponible en el despliegue (misma curva que el archivo).
BUILTIN_OCV_POINTS: tuple[tuple[float, float], ...] = (
    (0.0, 3.000),
    (5.0, 3.150),
    (10.0, 3.210),
    (15.0, 3.240),
    (20.0, 3.260),
    (25.0, 3.270),
    (30.0, 3.280),
    (35.0, 3.285),
    (40.0, 3.290),
    (45.0, 3.295),
    (50.0, 3.300),
    (55.0, 3.305),
    (60.0, 3.310),
    (65.0, 3.315),
    (70.0, 3.320),
    (75.0, 3.325),
    (80.0, 3.330),
    (85.0, 3.335),
    (90.0, 3.345),
    (95.0, 3.380),
    (98.0, 3.420),
    (100.0, 3.450),
)


def load_ocv_csv(path: str | Path) -> tuple[tuple[float, float], ...]:
    """Lee una curva ``soc,ocv_v`` ignorando comentarios y cabecera."""
    csv_path = Path(path)
    if not csv_path.is_file():
        raise FileNotFoundError(f"No existe la curva OCV: {csv_path}")

    points: list[tuple[float, float]] = []
    with csv_path.open("r", encoding="utf-8", newline="") as handle:
        for row in csv.reader(handle):
            if not row:
                continue
            first = row[0].strip()
            if not first or first.startswith("#") or first.lower().startswith("soc"):
                continue
            try:
                soc = float(first)
                ocv = float(row[1])
            except (IndexError, ValueError) as exc:
                raise ValueError(f"Fila OCV inválida: {row}") from exc
            points.append((min(100.0, max(0.0, soc)), ocv))

    if len(points) < 2:
        raise ValueError("La curva OCV necesita al menos 2 puntos")
    points.sort(key=lambda point: point[0])
    return tuple(points)


def interpolate(points: tuple[tuple[float, float], ...], x: float) -> float:
    """Interpolación lineal con extremos planos."""
    if x <= points[0][0]:
        return points[0][1]
    if x >= points[-1][0]:
        return points[-1][1]
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        if x <= x1:
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return points[-1][1]


@dataclass(frozen=True)
class Chemistry:
    """Parámetros de una celda (valores por celda, no del pack)."""

    name: str
    ocv_points: tuple[tuple[float, float], ...]
    nominal_v: float = 3.2
    v_min: float = 2.50
    v_max: float = 3.65
    charge_target_v: float = 3.45
    discharge_min_v: float = 2.80

    # Resistencia óhmica (R0) y rama RC (R1·C1)
    r0_25c_ohm: float = 0.00060
    r0_soc_factor: float = 0.30  # R0 sube al bajar el SoC
    r0_temp_coeff: float = 0.015  # +1.5 %/°C por debajo de 25 °C
    r1_ohm: float = 0.00035
    c1_f: float = 150_000.0

    # Histéresis de OCV (carga/descarga)
    hysteresis_v: float = 0.030
    hysteresis_tau_s: float = 900.0

    # Límites de corriente en C
    max_charge_c: float = 0.5
    max_discharge_c: float = 1.0

    extra: dict[str, float] = field(default_factory=dict)

    def ocv(self, soc_pct: float) -> float:
        """Tensión de circuito abierto en reposo para un SoC dado."""
        return interpolate(self.ocv_points, soc_pct)

    def r0(self, soc_pct: float, temp_c: float) -> float:
        """Resistencia óhmica en ohmios según SoC y temperatura."""
        soc = max(0.0, min(100.0, soc_pct))
        base = self.r0_25c_ohm * (1.0 + self.r0_soc_factor * (1.0 - soc / 100.0) ** 2)
        return base * self._temp_factor(temp_c)

    def r1(self, soc_pct: float, temp_c: float) -> float:
        """Resistencia de la rama RC (misma dependencia térmica que R0)."""
        soc = max(0.0, min(100.0, soc_pct))
        base = self.r1_ohm * (1.0 + 0.5 * self.r0_soc_factor * (1.0 - soc / 100.0) ** 2)
        return base * self._temp_factor(temp_c)

    @property
    def tau_s(self) -> float:
        return self.r1_ohm * self.c1_f

    def _temp_factor(self, temp_c: float) -> float:
        return max(0.30, 1.0 + self.r0_temp_coeff * (25.0 - temp_c))


def default_chemistry(capacity_ah: float = 100.0, ocv_csv: str | Path | None = None) -> Chemistry:
    """Química LFP con la curva OCV del CSV (o la incluida por defecto)."""
    if ocv_csv:
        # Ruta explícita: si no existe, es un error de configuración.
        points = load_ocv_csv(ocv_csv)
    else:
        try:
            points = load_ocv_csv(DEFAULT_OCV_CSV)
        except FileNotFoundError:
            log.warning(
                "No se encontró %s; se usa la curva OCV incluida en el código",
                DEFAULT_OCV_CSV,
            )
            points = BUILTIN_OCV_POINTS

    # Las resistencias escalan inversamente con la capacidad (celdas mayores = menos R).
    scale = 100.0 / max(1.0, capacity_ah)
    return Chemistry(
        name=f"LFP_{capacity_ah:.0f}Ah",
        ocv_points=points,
        r0_25c_ohm=0.00060 * scale,
        r1_ohm=0.00035 * scale,
        c1_f=150_000.0 * capacity_ah / 100.0,
    )
