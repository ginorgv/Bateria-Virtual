"""Tests de la química y de la curva OCV."""

from __future__ import annotations

import pytest

from app.battery.chemistry import (
    DEFAULT_OCV_CSV,
    default_chemistry,
    interpolate,
    load_ocv_csv,
)


def test_curva_por_defecto_es_monotona() -> None:
    points = load_ocv_csv(DEFAULT_OCV_CSV)
    assert len(points) >= 15
    assert points[0][0] == 0.0
    assert points[-1][0] == 100.0
    for (_, v0), (_, v1) in zip(points, points[1:]):
        assert v1 >= v0


def test_interpolacion_extremos_planos() -> None:
    points = ((0.0, 3.0), (50.0, 3.3), (100.0, 3.45))
    assert interpolate(points, -10.0) == 3.0
    assert interpolate(points, 50.0) == pytest.approx(3.3)
    assert interpolate(points, 150.0) == 3.45
    assert interpolate(points, 25.0) == pytest.approx(3.15)


def test_r0_sube_en_frio_y_baja_el_soc() -> None:
    chemistry = default_chemistry(100.0)
    warm = chemistry.r0(50.0, 25.0)
    cold = chemistry.r0(50.0, 0.0)
    low_soc = chemistry.r0(5.0, 25.0)
    assert cold > warm
    assert low_soc > warm


def test_parametros_coherentes() -> None:
    chemistry = default_chemistry(100.0)
    assert chemistry.tau_s > 10.0
    assert chemistry.charge_target_v < chemistry.v_max
    assert chemistry.discharge_min_v > chemistry.v_min


def test_csv_inexistente() -> None:
    with pytest.raises(FileNotFoundError):
        load_ocv_csv("no_existe.csv")
