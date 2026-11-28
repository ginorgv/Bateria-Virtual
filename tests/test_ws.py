"""Tests del WebSocket de telemetría."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.config import Settings
from app.main import create_app


def test_websocket_envia_estado() -> None:
    with TestClient(create_app(Settings(modbus_enabled=False))) as client:
        with client.websocket_connect("/api/v1/ws") as socket:
            first = socket.receive_json()
            assert first["cells"]["count"] == 16
            assert first["pack"]["voltage_v"] > 0
            second = socket.receive_json()
            assert second["seq"] >= first["seq"]


def test_websocket_exige_token_si_configurado() -> None:
    with TestClient(create_app(Settings(modbus_enabled=False, api_token="secreto"))) as client:
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect("/api/v1/ws") as socket:
                socket.receive_json()

        with client.websocket_connect("/api/v1/ws?token=secreto") as socket:
            assert socket.receive_json()["cells"]["count"] == 16


def test_dos_clientes_ws_simultaneos() -> None:
    with TestClient(create_app(Settings(modbus_enabled=False, stream_hz=4.0))) as client:
        with client.websocket_connect("/api/v1/ws") as first:
            with client.websocket_connect("/api/v1/ws") as second:
                assert first.receive_json()["soc_pct"] > 0
                assert second.receive_json()["soc_pct"] > 0


def test_health_reporta_clientes_ws() -> None:
    with TestClient(create_app(Settings(modbus_enabled=False))) as client:
        with client.websocket_connect("/api/v1/ws") as socket:
            socket.receive_json()
            payload = client.get("/health").json()
            assert payload["stream"]["clients"] == 1


def test_dashboard_se_sirve() -> None:
    with TestClient(create_app(Settings(modbus_enabled=False))) as client:
        response = client.get("/")
        assert response.status_code == 200
        assert "BMS Virtual" in response.text
        assert "/api/v1/ws" in response.text
