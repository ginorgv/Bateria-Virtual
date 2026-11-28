"""Tests de integración con el servidor Modbus TCP real (sockets)."""

from __future__ import annotations

import socket
import time
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from pymodbus.client import ModbusTcpClient

from app.config import Settings
from app.main import create_app
from app.protocols.register_map import decode_raw


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@pytest.fixture()
def modbus_app() -> Iterator[tuple[TestClient, int]]:
    """App real con Modbus TCP en un puerto libre (misma instancia para HTTP y TCP)."""
    port = free_port()
    settings = Settings(
        modbus_enabled=True,
        modbus_host="127.0.0.1",
        modbus_port=port,
        persist=False,
        sim_dt_ms=50,
    )
    with TestClient(create_app(settings)) as client:
        yield client, port


def wait_for(predicate: Callable[[], bool], timeout: float = 5.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.05)
    return False


def test_diez_clientes_simultaneos(modbus_app: tuple[TestClient, int]) -> None:
    _, port = modbus_app

    def worker(_: int) -> list[int]:
        client = ModbusTcpClient("127.0.0.1", port=port, timeout=3)
        assert client.connect()
        try:
            result = client.read_input_registers(0x0020, count=4, slave=1)
            assert not result.isError()
            return list(result.registers)
        finally:
            client.close()

    with ThreadPoolExecutor(max_workers=10) as pool:
        results = list(pool.map(worker, range(10)))

    assert len(results) == 10
    assert all(len(registers) == 4 for registers in results)
    assert all(registers[0] > 0 for registers in results)


def test_reconexion_repetida(modbus_app: tuple[TestClient, int]) -> None:
    _, port = modbus_app
    for _ in range(3):
        client = ModbusTcpClient("127.0.0.1", port=port, timeout=3)
        assert client.connect()
        try:
            result = client.read_input_registers(0x0022, count=1, slave=1)
            assert not result.isError()
        finally:
            client.close()
        time.sleep(0.05)


def test_escritura_de_control_se_aplica(modbus_app: tuple[TestClient, int]) -> None:
    _, port = modbus_app
    client = ModbusTcpClient("127.0.0.1", port=port, timeout=3)
    assert client.connect()
    try:

        def contactor_closed() -> bool:
            result = client.read_input_registers(0x0035, count=1, slave=1)
            return not result.isError() and result.registers[0] == 1

        assert wait_for(contactor_closed), "el contactor no cerró tras la pre-carga"

        client.write_register(0x0120, int(round(-50.0 / 0.1)) & 0xFFFF, slave=1)

        def current() -> float:
            result = client.read_input_registers(0x0021, count=1, slave=1)
            return decode_raw(result.registers[0], 0.1, signed=True)

        assert wait_for(lambda: abs(current() + 50.0) < 1.5), f"corriente={current()}"
    finally:
        client.close()


def test_escritura_fuera_de_rango_se_limita(modbus_app: tuple[TestClient, int]) -> None:
    _, port = modbus_app
    client = ModbusTcpClient("127.0.0.1", port=port, timeout=3)
    assert client.connect()
    try:
        # 999.9 °C: el registro debe quedar limitado a 60.0 °C.
        client.write_register(0x0140, 9999, slave=1)

        def ambient() -> float:
            result = client.read_holding_registers(0x0140, count=1, slave=1)
            return decode_raw(result.registers[0], 0.1)

        assert wait_for(lambda: abs(ambient() - 60.0) < 0.2), f"ambiente={ambient()}"
    finally:
        client.close()


def test_estado_http_coherente_con_modbus(modbus_app: tuple[TestClient, int]) -> None:
    http, port = modbus_app
    client = ModbusTcpClient("127.0.0.1", port=port, timeout=3)
    assert client.connect()
    try:
        result = client.read_input_registers(0x0022, count=1, slave=1)
        soc_modbus = decode_raw(result.registers[0], 0.1)
    finally:
        client.close()

    payload = http.get("/api/v1/state").json()
    assert payload["soc_pct"] == pytest.approx(soc_modbus, abs=0.5)
    assert payload["cells"]["count"] == 16
