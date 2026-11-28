"""Regenera ``docs/register_map.md`` a partir del código (fuente única)."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.protocols.register_map import register_map_markdown  # noqa: E402

if __name__ == "__main__":
    target = ROOT / "docs" / "register_map.md"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(register_map_markdown(16), encoding="utf-8")
    print(f"Escrito {target}")
