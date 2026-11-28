"""Punto de entrada: FastAPI + servidor Modbus TCP en el mismo proceso."""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager, suppress
from typing import Any, AsyncIterator

from fastapi import FastAPI, Request, Response
from fastapi.responses import HTMLResponse

from app.api import router as api_router, state_payload
from app.config import Settings, get_settings
from app.protocols.modbus_server import ModbusTcpServer
from app.realtime import SnapshotHub
from app.simulation.engine import SimulationEngine
from app.web import DASHBOARD_HTML

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-8s %(name)s: %(message)s",
)
log = logging.getLogger("bms")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        engine = SimulationEngine(settings)
        modbus = ModbusTcpServer(settings, engine)
        hub = SnapshotHub(min_interval_s=1.0 / max(0.1, settings.stream_hz))
        engine.on_before_step(modbus.apply_controls)
        engine.on_snapshot(modbus.publish)
        engine.on_snapshot(lambda snapshot: hub.publish(state_payload(snapshot, engine)))
        app.state.engine = engine
        app.state.modbus = modbus
        app.state.hub = hub

        await modbus.start()
        task = asyncio.create_task(engine.run(), name="sim-engine")
        log.info(
            "BMS virtual iniciado: %s · %d celdas · %.0f Ah · SoC %.1f%%",
            settings.pack_name,
            engine.battery.cells,
            engine.battery.capacity_ah,
            engine.battery.soc_pct,
        )
        try:
            yield
        finally:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
            engine.save_state()
            await modbus.stop()
            log.info("BMS virtual detenido")

    app = FastAPI(
        title="BMS Virtual",
        version="0.1.0",
        description=(
            "Simulador de batería LiFePO4 16S + BMS, consumible por **Modbus TCP** y **HTTP**.\n\n"
            "- `GET /api/v1/state` — estado completo\n"
            "- `GET /api/v1/register-map` — contrato Modbus\n"
            "- `POST /api/v1/control/*` — mandos del banco de pruebas\n\n"
            "Fase 0: contrato de comunicaciones + modelo de demostración."
        ),
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.include_router(api_router)

    @app.get("/health", tags=["sistema"], summary="Healthcheck (Railway)")
    def health(request: Request, response: Response) -> dict[str, Any]:
        engine: SimulationEngine | None = getattr(request.app.state, "engine", None)
        if engine is None:
            response.status_code = 503
            return {"status": "starting"}
        modbus: ModbusTcpServer = request.app.state.modbus
        hub: SnapshotHub = request.app.state.hub
        host, port = modbus.address
        return {
            "status": "ok",
            "uptime_s": round(engine.uptime_s, 1),
            "ticks": engine.ticks,
            "cells": engine.battery.cells,
            "soc_pct": round(engine.snapshot.soc_pct, 2),
            "sim": {
                "period_ms": round(engine.period_s * 1000.0, 1),
                "last_step_ms": round(engine.last_step_ms, 2),
                "max_step_ms": round(engine.max_step_ms, 2),
            },
            "modbus": {"enabled": modbus.enabled, "host": host, "port": port},
            "stream": {"hz": request.app.state.settings.stream_hz, "clients": hub.subscribers},
        }

    @app.get("/", include_in_schema=False)
    def index() -> HTMLResponse:
        return HTMLResponse(DASHBOARD_HTML)

    return app


app = create_app()
