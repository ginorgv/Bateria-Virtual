"""Ejecuta un escenario YAML y genera traza CSV.

Uso:
    python scripts/run_scenario.py scenarios/ciclo_solar.yaml
    python scripts/run_scenario.py scenarios/fallo_termico.yaml --out data/fallo.csv
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.simulation.scenario import (  # noqa: E402
    load_scenario,
    run_scenario,
    write_csv,
    write_summary,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="Ejecuta un escenario YAML del BMS virtual")
    parser.add_argument("scenario", help="Ruta al YAML del escenario")
    parser.add_argument("--out", default=None, help="CSV de salida (por defecto data/<nombre>.csv)")
    parser.add_argument("--summary", default=None, help="JSON de resumen (por defecto junto al CSV)")
    args = parser.parse_args()

    scenario = load_scenario(args.scenario)
    result = run_scenario(scenario)

    csv_path = Path(args.out) if args.out else Path("data") / f"{scenario.name}.csv"
    write_csv(result, csv_path)
    summary_path = (
        Path(args.summary) if args.summary else csv_path.with_suffix(".summary.json")
    )
    write_summary(result, summary_path)

    print(json.dumps(result.summary, indent=2, ensure_ascii=False))
    print(f"\nCSV: {csv_path} ({len(result.rows)} filas)")
    print(f"Resumen: {summary_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
