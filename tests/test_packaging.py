"""Guarda contra regresiones de empaquetado (contexto de Docker).

Un patrón ``data`` sin anclar en ``.dockerignore`` excluía ``app/battery/data``
y el contenedor arrancaba sin la curva OCV.
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_la_curva_ocv_existe_en_el_paquete() -> None:
    assert (ROOT / "app" / "battery" / "data" / "lfp_ocv.csv").is_file()


def test_dockerignore_no_excluye_la_curva_ocv() -> None:
    patterns = {
        line.strip()
        for line in (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    }
    # Patrones sin anclar que afectarían a app/battery/data
    assert not patterns & {"data", "app", "battery", "*.csv", "**/data", "*"}


def test_dockerfile_comprueba_la_curva() -> None:
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "test -f app/battery/data/lfp_ocv.csv" in dockerfile
