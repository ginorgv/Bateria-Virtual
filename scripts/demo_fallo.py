"""Demostración: provocar un cortocircuito, ver el disparo y reponer el BMS.

Uso:
    python scripts/demo_fallo.py [host] [puerto]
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
        current = decode_raw(read(0x0021), 0.1, signed=True)
        faults = read(0x002C)
        state = BmsState(read(0x002A)).name
        contactor = read(0x0035)
        print(
            f"{etiqueta:<24} I={current:7.1f} A  estado={state:<10} "
            f"contactor={contactor}  faults={faults:3d} {flag_names(FaultBits, faults)}"
        )

    try:
        resumen("inicio")
        time.sleep(1.0)  # pre-carga del contactor

        # Corriente extrema: el BMS debe disparar por cortocircuito.
        client.write_register(0x0120, int(round(-400.0 / 0.1)) & 0xFFFF, slave=1)
        time.sleep(1.0)
        resumen("tras 400 A de descarga")

        # Quitar la carga y reponer el fallo.
        client.write_register(0x0120, 0, slave=1)
        client.write_register(0x0101, 1, slave=1)
        time.sleep(1.5)
        resumen("tras reset")
    finally:
        client.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
