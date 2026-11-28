"""Tests del pack: solo física (electricidad, térmica y balanceo forzado)."""

from __future__ import annotations

import pytest

from app.battery.pack import BALANCE_CURRENT_A, BatteryPack


def make_pack(**overrides: object) -> BatteryPack:
    params: dict[str, object] = {
        "cells": 16,
        "capacity_ah": 100.0,
        "soc_pct": 62.0,
        "ambient_c": 22.0,
        "seed": 42,
    }
    params.update(overrides)
    return BatteryPack(**params)  # type: ignore[arg-type]


def test_en_reposo_la_tension_es_el_ocv() -> None:
    pack = make_pack()
    pack.step(0.0)
    chemistry = pack.chemistry
    for cell, voltage in zip(pack.cell_states, pack.cell_voltages_v()):
        assert voltage == pytest.approx(chemistry.ocv(cell.soc_pct), abs=1e-9)


def test_carga_sube_la_tension_y_descarga_la_baja() -> None:
    pack = make_pack()
    pack.step(0.0)
    ocv = pack.chemistry.ocv(pack.soc_pct)

    pack.set_current(50.0)
    pack.step(1.0)
    assert pack.cell_voltages_v()[0] > ocv

    pack.set_current(-50.0)
    for _ in range(120):
        pack.step(1.0)
    assert pack.cell_voltages_v()[0] < ocv


def test_tras_reposo_la_tension_vuelve_al_ocv() -> None:
    pack = make_pack()
    pack.set_current(40.0)
    for _ in range(300):
        pack.step(1.0)
    soc = pack.soc_pct

    pack.set_current(0.0)
    for _ in range(3600):  # 1 h: la rama RC (≈52 s) y la histéresis caen
        pack.step(1.0)

    expected = pack.chemistry.ocv(pack.soc_pct)
    assert pack.soc_pct == pytest.approx(soc, abs=1e-6)
    assert pack.cell_voltages_v()[0] == pytest.approx(expected, abs=0.003)


def test_conteo_de_coulombios() -> None:
    pack = make_pack()
    initial = pack.soc_pct
    pack.set_current(-50.0)
    for _ in range(60):  # 1 h a 50 A = 50 Ah
        pack.step(60.0)
    assert pack.soc_pct == pytest.approx(initial - 50.0, abs=0.5)


def test_celdas_se_desbalancean_por_dispersion_de_fabricacion() -> None:
    pack = make_pack()
    pack.set_current(-60.0)
    for _ in range(60):
        pack.step(60.0)
    socs = [round(cell.soc_pct, 4) for cell in pack.cell_states]
    assert len(set(socs)) > 1
    assert not any(cell.balancing for cell in pack.cell_states)


def test_balanceo_descarga_solo_las_celdas_del_mask() -> None:
    pack = make_pack()
    pack.balancing_mask = 0b1
    before = [cell.soc_pct for cell in pack.cell_states]
    pack.step(600.0)
    after = [cell.soc_pct for cell in pack.cell_states]

    lost = (
        BALANCE_CURRENT_A
        * 600.0
        / 3600.0
        / pack.effective_capacity_ah(pack.cell_states[0])
        * 100.0
    )
    assert before[0] - after[0] == pytest.approx(lost, rel=1e-6)
    assert all(before[i] == after[i] for i in range(1, len(before)))


def test_temperatura_sube_con_corriente_y_cae_en_reposo() -> None:
    pack = make_pack()
    ambient = pack.ambient_c
    initial_temp = pack.temp_c

    pack.set_current(-100.0)
    for _ in range(10):  # 600 s
        pack.step(60.0)
    assert pack.temp_c > initial_temp + 0.5

    pack.set_current(0.0)
    for _ in range(240):  # 4 h de reposo
        pack.step(60.0)
    assert pack.temp_c < ambient + 0.05


def test_soc_no_sale_de_rango() -> None:
    pack = make_pack(soc_pct=99.9)
    pack.set_current(200.0)
    for _ in range(60):
        pack.step(60.0)
    assert 0.0 <= pack.soc_pct <= 100.0
    assert pack.soc_pct == pytest.approx(100.0, abs=0.5)


def test_un_pack_con_semilla_es_reproducible() -> None:
    first, second = make_pack(), make_pack()
    for pack in (first, second):
        pack.set_current(-30.0)
        for _ in range(120):
            pack.step(1.0)
    assert first.soc_pct == second.soc_pct
    assert first.cell_voltages_v() == second.cell_voltages_v()
