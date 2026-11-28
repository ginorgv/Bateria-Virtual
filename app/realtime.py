"""Distribución de snapshots a los clientes WebSocket.

El motor publica a ritmo de simulación (10 Hz); el hub limita la salida a
``STREAM_HZ`` y descarta el mensaje más antiguo si un cliente se queda atrás
(backpressure sin bloquear el motor).
"""

from __future__ import annotations

import asyncio
import json
import time
from typing import Any


class SnapshotHub:
    def __init__(self, min_interval_s: float = 0.5) -> None:
        self._min_interval_s = max(0.0, min_interval_s)
        self._subscribers: set[asyncio.Queue[str]] = set()
        self._last_publish = 0.0
        self._sequence = 0

    @property
    def subscribers(self) -> int:
        return len(self._subscribers)

    def subscribe(self) -> asyncio.Queue[str]:
        queue: asyncio.Queue[str] = asyncio.Queue(maxsize=8)
        self._subscribers.add(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue[str]) -> None:
        self._subscribers.discard(queue)

    def publish(self, payload: dict[str, Any]) -> None:
        now = time.monotonic()
        if self._last_publish and now - self._last_publish < self._min_interval_s:
            return
        self._last_publish = now
        self._sequence += 1
        message = json.dumps({"seq": self._sequence, **payload}, separators=(",", ":"))

        for queue in list(self._subscribers):
            if queue.full():
                try:
                    queue.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            try:
                queue.put_nowait(message)
            except asyncio.QueueFull:
                pass
