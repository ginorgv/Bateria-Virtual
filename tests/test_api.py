"""Tests de la API HTTP (sin abrir el puerto Modbus)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def make_client(token: str | None = None) -> TestClient:
    return TestClient(create_app(Settings(modbus_enabled=False, api_token=token)))


def test_health() -> None:
    with make_client() as client:
        payload = client.get("/health").json()
        assert payload["status"] == "ok"
        assert payload["modbus"]["enabled"] is False
        assert payload["cells"] == 16


def test_state_y_celdas() -> None:
    with make_client() as client:
        state = client.get("/api/v1/state").json()
        assert 0.0 <= state["soc_pct"] <= 100.0
        assert state["cells"]["count"] == 16
        assert state["state_name"] in {"INIT", "STANDBY", "CHARGE", "DISCHARGE", "FAULT", "OFF"}
        assert len(state["cells"]["voltages_v"]) == 16

        cells = client.get("/api/v1/cells").json()
        assert cells["count"] == state["cells"]["count"]


def test_mapa_de_registros() -> None:
    with make_client() as client:
        payload = client.get("/api/v1/register-map").json()
        assert payload["modbus"]["functions"] == ["03", "04", "06", "16"]
        names = {register["name"] for register in payload["registers"]}
        assert {"cell_1_voltage", "pack_voltage", "soc", "ccl", "contactor_cmd"} <= names


def test_comando_contactor() -> None:
    with make_client() as client:
        response = client.post("/api/v1/control/contactor", json={"closed": False})
        assert response.status_code == 200
        assert response.json()["contactor_closed"] is False


def test_modelo_fisico() -> None:
    with make_client() as client:
        payload = client.get("/api/v1/model").json()
        assert payload["cells_series"] == 16
        assert payload["energy_wh"] == pytest.approx(5120, rel=1e-3)
        assert payload["chemistry"]["tau_s"] > 10
        assert len(payload["ocv_curve"]) >= 15
        curve = payload["ocv_curve"]
        assert all(b[1] >= a[1] for a, b in zip(curve, curve[1:]))


def test_protecciones_expuestas() -> None:
    with make_client() as client:
        payload = client.get("/api/v1/protections").json()
        keys = {item["key"] for item in payload["items"]}
        assert {"ovp", "uvp", "otp", "utp", "occp", "docp", "short", "sensor"} <= keys
        assert payload["active"] is False
        state = client.get("/api/v1/state").json()
        assert "reasons" in state["limits"]
        assert state["limits"]["ccl_a"] > 0


def test_fallos_inyectar_y_limpiar() -> None:
    with make_client() as client:
        catalog = client.get("/api/v1/faults").json()["catalog"]
        assert any(item["key"] == "cell_ov" for item in catalog)

        injected = client.post(
            "/api/v1/faults/inject",
            json={"code": "cell_ov", "cell": 3, "duration_s": 0},
        )
        assert injected.status_code == 200
        assert injected.json()["active"][0]["key"] == "cell_ov"

        cleared = client.post("/api/v1/faults/clear", json={})
        assert cleared.status_code == 200
        assert cleared.json()["active"] == []

        bad = client.post("/api/v1/faults/inject", json={"code": 999})
        assert bad.status_code == 400


def test_token_obligatorio_si_configurado() -> None:
    with make_client(token="secreto") as client:
        assert client.post("/api/v1/control/current", json={"current_a": 10}).status_code == 401
        authorized = client.post(
            "/api/v1/control/current",
            json={"current_a": 10},
            headers={"X-API-Token": "secreto"},
        )
        assert authorized.status_code == 200
