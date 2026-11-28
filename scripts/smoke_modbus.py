"""Prueba de humo del servidor Modbus TCP con un cliente real.

Uso:
    python scripts/smoke_modbus.py [host] [puerto]

Assume que el servidor está arrancado con ``BMS_MODBUS_PORT`` accesible.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pymodbus.client import ModbusTcpClient  # noqa: E402

from app.protocols.register_map import decode_raw  # noqa: E402

HOST = sys.argv[1] if len(sys.argv) > 1 else "127.0.0.1"
PORT = int(sys.argv[2]) if len(sys.argv) > 2 else 5020


def main() -> int:
    client = ModbusTcpClient(HOST, port=PORT, timeout=3)
    if not client.connect():
        print(f"ERROR: no se pudo conectar a {HOST}:{PORT}")
        return 1

    def read(address: int, count: int = 1) -> list[int]:
        result = client.read_input_registers(address, count=count, slave=1)
        if result.isError():
            raise RuntimeError(f"Error leyendo 0x{address:04X}: {result}")
        return list(result.registers)

    try:
        cells = read(0x0000, 16)
        print(f"Celdas (mV):  {cells}")
        print(f"Pack:         {decode_raw(read(0x0020)[0], 0.01):.2f} V")
        print(f"Corriente:    {decode_raw(read(0x0021)[0], 0.1, signed=True):.2f} A")
        print(f"SoC:          {decode_raw(read(0x0022)[0], 0.1):.2f} %")
        print(f"SoH:          {decode_raw(read(0x0023)[0], 0.1):.2f} %")
        print(f"CCL / DCL:    {decode_raw(read(0x0030)[0], 0.1):.0f} / "
              f"{decode_raw(read(0x0031)[0], 0.1):.0f} A")
        print(f"Estado:       {read(0x002A)[0]}")

        # Escritura de control: descarga de 50 A en el registro 0x0120
        raw = int(round(-50.0 / 0.1)) & 0xFFFF
        write = client.write_register(0x0120, raw, slave=1)
        print(f"Setpoint -50 A: {'ok' if not write.isError() else write}")
        time.sleep(2.0)
        print(f"Corriente 2 s después: "
              f"{decode_raw(read(0x0021)[0], 0.1, signed=True):.2f} A "
              f"(SoC {decode_raw(read(0x0022)[0], 0.1):.2f} %)")
    finally:
        client.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
