"""Comprobación rápida del modelo: reposo → descarga → reposo → carga."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.battery.pack import BatteryPack  # noqa: E402


def main() -> None:
    pack = BatteryPack(cells=16, capacity_ah=100.0, soc_pct=62.0, ambient_c=22.0, seed=42)

    def linea(etiqueta: str) -> str:
        snapshot = pack.snapshot(0.0, 0.0)
        delta_mv = (max(snapshot.cell_voltages_v) - min(snapshot.cell_voltages_v)) * 1000
        return (
            f"{etiqueta:<20} V={snapshot.pack_voltage_v:6.2f} V  "
            f"I={snapshot.pack_current_a:6.1f} A  "
            f"SoC={snapshot.soc_pct:6.2f} %  "
            f"T={pack.temp_c:5.2f} C  dV={delta_mv:5.1f} mV"
        )

    print(linea("reposo inicial"))
    pack.set_current(-50.0)
    pack.step(1.0)
    print(linea("descarga 1 s"))
    for _ in range(599):
        pack.step(1.0)
    print(linea("descarga 10 min"))

    pack.set_current(0.0)
    for _ in range(1800):
        pack.step(1.0)
    print(linea("reposo 30 min"))

    pack.set_current(50.0)
    for _ in range(600):
        pack.step(1.0)
    print(linea("carga 10 min"))

    ccl, dcl, cvl, dvl = pack.limits()
    print(f"CCL={ccl:.1f} A  DCL={dcl:.1f} A  CVL={cvl:.1f} V  DVL={dvl:.1f} V")
    print(f"tau RC={pack.chemistry.tau_s:.1f} s  R0(25C)={pack.chemistry.r0_25c_ohm * 1000:.3f} mOhm")


if __name__ == "__main__":
    main()
