"""Tests del BMS: protecciones, contactor, balanceo y límites."""

from __future__ import annotations

from dataclasses import replace

from app.battery.chemistry import default_chemistry
from app.battery.pack import BatteryPack
from app.bms.codes import BmsState, FaultBits
from app.bms.controller import PRECHARGE_S, BmsController


def make_bms(soc_pct: float = 62.0, ambient_c: float = 22.0, **chem_changes: float) -> BmsController:
    chemistry = default_chemistry(100.0)
    if chem_changes:
        chemistry = replace(chemistry, **chem_changes)  # type: ignore[arg-type]
    pack = BatteryPack(
        chemistry=chemistry,
        cells=16,
        capacity_ah=100.0,
        soc_pct=soc_pct,
        ambient_c=ambient_c,
        seed=42,
    )
    return BmsController(pack)


def tick(bms: BmsController, seconds: float = 1.0, dt: float = 1.0) -> None:
    """Avanza BMS y pack en el mismo orden que el motor."""
    steps = max(1, int(round(seconds / dt)))
    for _ in range(steps):
        bms.step(dt)
        bms.pack.step(dt)


def test_precarga_cierra_el_contactor() -> None:
    bms = make_bms()
    assert bms.contactor_closed is False
    tick(bms, PRECHARGE_S + 0.5, dt=0.1)
    assert bms.contactor_closed is True
    assert bms.state is BmsState.STANDBY


def test_comando_abierto_abre_el_contactor() -> None:
    bms = make_bms()
    tick(bms, 1.0)
    bms.contactor_cmd = False
    tick(bms, 1.0)
    assert bms.contactor_closed is False
    assert bms.state is BmsState.OFF
    bms.pack.step(1.0)
    assert bms.pack.current_a == 0.0


def test_ovp_dispara_abre_y_corta_corriente() -> None:
    # Química con límite de sobretensión bajo para forzar el disparo.
    bms = make_bms(soc_pct=99.0, v_max=3.35)
    bms.pack.set_current(10.0)
    tick(bms, 3.0)

    assert FaultBits.OVP in bms.faults
    assert bms.state is BmsState.FAULT
    assert bms.contactor_closed is False
    assert bms.pack.current_a == 0.0
    assert bms.limits()[0] == 0.0
    assert "fault" in bms.snapshot(0.0, 0.0).limit_reasons


def test_uvp_dispara() -> None:
    bms = make_bms(soc_pct=1.0, v_min=3.30)
    tick(bms, 3.0)
    assert FaultBits.UVP in bms.faults
    assert bms.state is BmsState.FAULT


def test_otp_dispara_y_no_repone_hasta_enfriar() -> None:
    bms = make_bms()
    bms.pack.temp_c = 66.0
    tick(bms, 3.0)
    assert FaultBits.OTP in bms.faults

    bms.pack.temp_c = 58.0  # por debajo del umbral de reposición (55)
    tick(bms, 3.0)
    assert FaultBits.OTP in bms.faults

    bms.pack.temp_c = 50.0
    tick(bms, 12.0)
    assert FaultBits.OTP not in bms.faults


def test_occp_y_docp() -> None:
    charge = make_bms()
    charge.pack.set_current(70.0)
    tick(charge, 1.5)
    assert FaultBits.OCCP in charge.faults

    discharge = make_bms()
    discharge.pack.set_current(-130.0)
    tick(discharge, 1.5)
    assert FaultBits.DOCP in discharge.faults


def test_cortocircuito_dispara_rapido() -> None:
    bms = make_bms()
    tick(bms, 1.0)  # termina la pre-carga del contactor
    bms.pack.set_current(-400.0)
    tick(bms, 0.2, dt=0.1)
    assert FaultBits.SHORT_CIRCUIT in bms.faults


def test_reset_limpia_el_fallo_y_retripa_si_persiste() -> None:
    bms = make_bms(soc_pct=99.0, v_max=3.35)
    tick(bms, 3.0)
    assert bms.has_faults

    bms.request_reset()
    tick(bms, 0.0, dt=0.1)  # consume la petición sin avanzar tiempo
    assert not bms.has_faults

    tick(bms, 3.0)  # la condición sigue: vuelve a disparar
    assert bms.has_faults


def test_balanceo_solo_con_carga_o_reposo() -> None:
    bms = make_bms(soc_pct=100.0)
    bms.pack.current_a = -20.0
    bms.step(0.0)
    assert bms.balancing_mask == 0

    bms.pack.current_a = 0.0
    bms.step(0.0)
    assert bms.balancing_mask != 0
    before = bms.pack.soc_pct
    bms.pack.step(60.0)
    assert bms.pack.soc_pct < before


def test_derrateo_por_temperatura_y_soc() -> None:
    cold = make_bms(ambient_c=-10.0)
    cold.pack.temp_c = -5.0
    assert cold.limits()[0] == 0.0
    assert cold.limits()[1] > 0.0

    hot = make_bms()
    hot.pack.temp_c = 50.0
    ccl, dcl = hot.limits()[:2]
    assert 0.0 < ccl < 50.0
    assert 0.0 < dcl < 100.0
    assert "high_temp" in hot.snapshot(0.0, 0.0).limit_reasons

    full = make_bms(soc_pct=100.0)
    full.step(0.0)
    assert "soc_high" in full.snapshot(0.0, 0.0).limit_reasons


def test_informe_de_protecciones() -> None:
    bms = make_bms()
    report = {item["key"]: item for item in bms.protections_report()}
    assert set(report) == {
        "ovp", "uvp", "otp", "utp", "occp", "docp", "short", "sensor", "weld", "precharge",
    }
    assert report["otp"]["tripped"] is False
    assert report["ovp"]["trip_delay_s"] == 1.0
