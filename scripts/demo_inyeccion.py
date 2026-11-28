"""Demuestra la inyección de un fallo por Modbus (0x0130) y su limpieza (0x0131).

Uso:
    python scripts/demo_inyeccion.py [host] [puerto]
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pymodbus.client import ModbusTcpClient  # noqa: E402

from app.bms.codes import BmsState, FaultBits, flag_names  # noqa: E402
from app.protocols.register_map import decode_raw  # noqa: E402

HOST = sys.argv[1] if len(sys.argv) > 1 else "127.0.0.1"
PORT = int(sys.argv[2]) if len(sys.argv) > 2 else 502

CODE_OVERTEMP = 4


def main() -> int:
    client = ModbusTcpClient(HOST, port=PORT, timeout=3)
    if not client.connect():
        print(f"ERROR: no se pudo conectar a {HOST}:{PORT}")
        return 1

    def read(address: int) -> int:
        result = client.read_input_registers(address, count=1, slave=1)
        if result.isError():
            raise RuntimeError(f"Error leyendo 0x{address:04X}: {result}")
        return int(result.registers[0])

    def resumen(etiqueta: str) -> None:
        faults = read(0x002C)
        print(
            f"{etiqueta:<26} estado={BmsState(read(0x002A)).name:<10} "
            f"contactor={read(0x0035)}  T={decode_raw(read(0x0027), 0.1):5.1f} °C  "
            f"faults={faults:3d} {flag_names(FaultBits, faults)}"
        )

    def wait_for(predicate, timeout: float) -> bool:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if predicate():
                return True
            time.sleep(0.5)
        return False

    try:
        assert wait_for(lambda: read(0x0035) == 1, 5.0), "el contactor no cerró"
        resumen("inicio")

        # Código 4 = overtemp (+42 °C en los sensores)
        client.write_register(0x0130, CODE_OVERTEMP, slave=1)
        tripped = wait_for(lambda: read(0x002C) != 0, 8.0)
        resumen("tras inyectar overtemp")
        print(f"  disparo detectado: {tripped}")

        client.write_register(0x0131, 1, slave=1)
        recovered = wait_for(lambda: read(0x002C) == 0, 20.0)
        time.sleep(1.0)  # deja terminar la pre-carga del contactor
        resumen("tras limpiar")
        print(f"  recuperado: {recovered}")
    finally:
        client.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
