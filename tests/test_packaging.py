"""Guarda contra regresiones de empaquetado (contexto de Docker).

Un patrón ``data`` sin anclar en ``.dockerignore`` excluía ``app/battery/data``
y el contenedor arrancaba sin la curva OCV.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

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


def test_gitignore_no_excluye_la_curva_ocv() -> None:
    patterns = {
        line.strip()
        for line in (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    }
    assert not patterns & {"data", "data/", "app", "app/", "*.csv", "**/data"}


def test_la_curva_ocv_esta_versionada() -> None:
    git = shutil.which("git")
    if git is None or not (ROOT / ".git").exists():
        pytest.skip("sin git disponible")

    result = subprocess.run(
        [git, "ls-files", "--error-unmatch", "app/battery/data/lfp_ocv.csv"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, "la curva OCV no está versionada en git"


def test_dockerfile_comprueba_la_curva() -> None:
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "test -f app/battery/data/lfp_ocv.csv" in dockerfile
