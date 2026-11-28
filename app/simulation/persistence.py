"""Persistencia del estado de la batería entre reinicios (JSON atómico).

Se guarda solo lo que no se puede reconstruir: SoC de cada celda, SoH, ciclos,
Ah acumulados y temperatura. El archivo vive en ``BMS_DATA_DIR`` (en Railway,
un volumen montado en ``/data``).
"""

from __future__ import annotations

import json
import logging
import time
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

STATE_VERSION = 1


class StateStore:
    def __init__(self, path: str | Path, max_age_s: float = 24 * 3600) -> None:
        self.path = Path(path)
        self.max_age_s = max_age_s

    def load(self) -> dict[str, Any] | None:
        """Devuelve el estado guardado si existe, es válido y no es demasiado antiguo."""
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None
        except (OSError, json.JSONDecodeError) as exc:
            log.warning("Estado guardado ilegible (%s): %s", self.path, exc)
            return None

        if not isinstance(data, dict) or data.get("version") != STATE_VERSION:
            log.warning("Estado guardado con versión desconocida: %s", type(data))
            return None

        saved_at = data.get("saved_at")
        if not isinstance(saved_at, (int, float)):
            return None
        age = time.time() - float(saved_at)
        if age > self.max_age_s or age < 0:
            log.info("Estado guardado hace %.1f h: se ignora", age / 3600.0)
            return None
        return data

    def save(self, state: dict[str, Any]) -> None:
        """Escribe de forma atómica (temporal + ``replace``)."""
        payload = {"version": STATE_VERSION, "saved_at": time.time(), **state}
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
            tmp.replace(self.path)
        except OSError:
            log.exception("No se pudo guardar el estado en %s", self.path)
