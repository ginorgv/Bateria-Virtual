"""API HTTP (REST) del BMS virtual."""

from __future__ import annotations

import asyncio
import json
import socket
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, HTTPException, Request, WebSocket
from fastapi import WebSocketDisconnect
from pydantic import BaseModel, Field

from app.bms.codes import BmsState, FaultBits, WarningBits, flag_names
from app.bms.faults import CATALOG
from app.config import Settings
from app.protocols.register_map import register_map_payload
from app.realtime import SnapshotHub
from app.simulation.engine import SimulationEngine
from app.simulation.snapshot import Snapshot

router = APIRouter(prefix="/api/v1", tags=["bms"])


# --- Dependencias ----------------------------------------------------------
def get_engine(request: Request) -> SimulationEngine:
    return request.app.state.engine


EngineDep = Annotated[SimulationEngine, Depends(get_engine)]


def require_write(
    request: Request,
    x_api_token: Annotated[str | None, Header(alias="X-API-Token")] = None,
) -> None:
    """Si ``BMS_API_TOKEN`` está definido, exige la cabecera ``X-API-Token``."""
    expected = request.app.state.settings.api_token
    if expected and x_api_token != expected:
        raise HTTPException(status_code=401, detail="Token de API inválido")


WriteDep = Annotated[None, Depends(require_write)]


# --- Serialización ---------------------------------------------------------
def state_payload(snapshot: Snapshot, engine: SimulationEngine) -> dict[str, Any]:
    voltages = snapshot.cell_voltages_v
    temps = snapshot.cell_temps_c
    vmax = max(voltages, default=0.0)
    vmin = min(voltages, default=0.0)
    return {
        "timestamp": snapshot.timestamp,
        "uptime_s": round(snapshot.uptime_s, 1),
        "state": snapshot.state,
        "state_name": BmsState(snapshot.state).name,
        "contactor_closed": snapshot.contactor_closed,
        "sim_speed": snapshot.sim_speed,
        "pack": {
            "voltage_v": round(snapshot.pack_voltage_v, 2),
            "current_a": round(snapshot.pack_current_a, 2),
            "power_w": round(snapshot.pack_voltage_v * snapshot.pack_current_a, 1),
        },
        "soc_pct": round(snapshot.soc_pct, 2),
        "soh_pct": round(snapshot.soh_pct, 2),
        "cycles": round(snapshot.cycles, 1),
        "limits": {
            "ccl_a": round(snapshot.ccl_a, 1),
            "dcl_a": round(snapshot.dcl_a, 1),
            "cvl_v": round(snapshot.cvl_v, 2),
            "dvl_v": round(snapshot.dvl_v, 2),
            "reasons": list(snapshot.limit_reasons),
        },
        "warnings": {"raw": snapshot.warnings, "names": flag_names(WarningBits, snapshot.warnings)},
        "faults": {"raw": snapshot.faults, "names": flag_names(FaultBits, snapshot.faults)},
        "cells": {
            "count": len(voltages),
            "voltages_v": [round(v, 4) for v in voltages],
            "temps_c": [round(t, 2) for t in temps],
            "vmax_v": round(vmax, 4),
            "vmin_v": round(vmin, 4),
            "delta_mv": round((vmax - vmin) * 1000.0, 1),
            "balancing_mask": snapshot.balancing_mask,
            "balancing": [bool(snapshot.balancing_mask & (1 << i)) for i in range(len(voltages))],
        },
        "temperatures": {
            "ambient_c": round(snapshot.ambient_c, 2),
            "max_c": round(max(temps, default=snapshot.ambient_c), 2),
            "min_c": round(min(temps, default=snapshot.ambient_c), 2),
        },
        "control": {
            "current_a": round(engine.controls.current_a, 2),
            "ambient_c": round(engine.controls.ambient_c, 2),
            "speed": engine.controls.speed,
        },
    }


def refresh(engine: SimulationEngine) -> dict[str, Any]:
    """Recalcula el snapshot tras un cambio de mando (paso de duración 0)."""
    return state_payload(engine.step(0.0), engine)


# --- Streaming (WebSocket) -------------------------------------------------
async def _send_loop(websocket: WebSocket, queue: asyncio.Queue[str]) -> None:
    try:
        while True:
            message = await queue.get()
            await websocket.send_text(message)
    except (WebSocketDisconnect, RuntimeError):
        return


@router.websocket("/ws")
async def websocket_stream(websocket: WebSocket) -> None:
    """Telemetría en vivo (JSON) a ``BMS_STREAM_HZ`` (2 Hz por defecto).

    Si ``BMS_API_TOKEN`` está definido, requiere ``?token=...``.
    """
    settings: Settings = websocket.app.state.settings
    await websocket.accept()

    token = websocket.query_params.get("token")
    if settings.api_token and token != settings.api_token:
        await websocket.close(code=1008, reason="token inválido")
        return

    engine: SimulationEngine = websocket.app.state.engine
    hub: SnapshotHub = websocket.app.state.hub
    queue = hub.subscribe()
    sender: asyncio.Task[None] | None = None
    try:
        await websocket.send_text(
            json.dumps({"seq": 0, **state_payload(engine.snapshot, engine)}, separators=(",", ":"))
        )
        sender = asyncio.create_task(_send_loop(websocket, queue), name="ws-send")
        # El bucle de recepción detecta el cierre de la conexión.
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        hub.unsubscribe(queue)
        if sender is not None:
            sender.cancel()


# --- Lectura ---------------------------------------------------------------
@router.get("/state", summary="Estado completo del pack y del BMS")
def read_state(engine: EngineDep) -> dict[str, Any]:
    return state_payload(engine.snapshot, engine)


@router.get("/cells", summary="Tensiones, temperaturas y balanceo por celda")
def read_cells(engine: EngineDep) -> dict[str, Any]:
    return state_payload(engine.snapshot, engine)["cells"]


@router.get("/limits", summary="Límites dinámicos publicados al inversor/EMS")
def read_limits(engine: EngineDep) -> dict[str, Any]:
    snapshot = engine.snapshot
    return {
        "ccl_a": round(snapshot.ccl_a, 1),
        "dcl_a": round(snapshot.dcl_a, 1),
        "cvl_v": round(snapshot.cvl_v, 2),
        "dvl_v": round(snapshot.dvl_v, 2),
        "soc_pct": round(snapshot.soc_pct, 2),
        "soh_pct": round(snapshot.soh_pct, 2),
        "reasons": list(snapshot.limit_reasons),
    }


@router.get("/protections", summary="Protecciones del BMS y su estado")
def read_protections(engine: EngineDep) -> dict[str, Any]:
    return {
        "state": engine.bms.state.name,
        "active": engine.bms.has_faults,
        "faults": flag_names(FaultBits, int(engine.bms.faults)),
        "warnings": flag_names(WarningBits, int(engine.bms.warnings)),
        "contactor_closed": engine.bms.contactor_closed,
        "items": engine.bms.protections_report(),
    }


def faults_payload(engine: SimulationEngine) -> dict[str, Any]:
    return {
        "state": engine.bms.state.name,
        "faults": flag_names(FaultBits, int(engine.bms.faults)),
        "warnings": flag_names(WarningBits, int(engine.bms.warnings)),
        "active": engine.injector.active_payload(),
        "catalog": [
            {
                "code": spec.code,
                "key": spec.key,
                "label": spec.label,
                "description": spec.description,
                "default_duration_s": spec.default_duration_s,
                "magnitude": spec.magnitude,
                "unit": spec.unit,
                "per_cell": spec.per_cell,
            }
            for spec in CATALOG
        ],
    }


@router.get("/faults", summary="Catálogo de fallos inyectables y fallos activos")
def read_faults(engine: EngineDep) -> dict[str, Any]:
    return faults_payload(engine)


@router.get("/register-map", summary="Mapa de registros Modbus (contrato)")
def read_register_map(engine: EngineDep) -> dict[str, Any]:
    cells = len(engine.snapshot.cell_voltages_v)
    return {
        "modbus": {
            "host": engine.settings.modbus_host,
            "port": engine.settings.modbus_port,
            "unit_id": engine.settings.modbus_unit_id,
            "functions": ["03", "04", "06", "16"],
        },
        "registers": register_map_payload(cells),
    }


@router.get("/network", summary="Direcciones IP donde escuchar el servidor Modbus")
def read_network(request: Request, engine: EngineDep) -> dict[str, Any]:
    host, port = engine.settings.modbus_host, engine.settings.modbus_port
    addresses: set[str] = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            addresses.add(str(info[4][0]))
    except OSError:
        pass
    return {
        "modbus_bind": f"{host}:{port}",
        "local_ipv4": sorted(addresses),
        "hint": (
            "En local/LAN conecta a tcp://<IP-del-host>:<puerto>. "
            "En Railway usa el TCP Proxy (host.proxy.rlwy.net:<puerto>): "
            "Railway no garantiza una IPv4 de entrada fija."
        ),
    }


@router.get("/model", summary="Parámetros del pack y de la celda simulada")
def read_model(engine: EngineDep) -> dict[str, Any]:
    pack = engine.battery
    chemistry = pack.chemistry
    return {
        "pack_name": engine.settings.pack_name,
        "cells_series": pack.cells,
        "capacity_ah": pack.capacity_ah,
        "nominal_voltage_v": round(chemistry.nominal_v * pack.cells, 1),
        "energy_wh": round(chemistry.nominal_v * pack.cells * pack.capacity_ah, 0),
        "voltage_range_v": [
            round(chemistry.v_min * pack.cells, 1),
            round(chemistry.v_max * pack.cells, 1),
        ],
        "chemistry": {
            "name": chemistry.name,
            "v_min_cell": chemistry.v_min,
            "v_max_cell": chemistry.v_max,
            "charge_target_v": chemistry.charge_target_v,
            "discharge_min_v": chemistry.discharge_min_v,
            "r0_25c_mohm": round(chemistry.r0_25c_ohm * 1000.0, 3),
            "r1_mohm": round(chemistry.r1_ohm * 1000.0, 3),
            "c1_f": chemistry.c1_f,
            "tau_s": round(chemistry.tau_s, 1),
            "hysteresis_mv": round(chemistry.hysteresis_v * 1000.0, 1),
            "max_charge_c": chemistry.max_charge_c,
            "max_discharge_c": chemistry.max_discharge_c,
        },
        "thermal": {
            "pack_heat_capacity_j_k": pack.heat_capacity_j_k,
            "dissipation_w_k": pack.dissipation_w_k,
            "ambient_c": pack.ambient_c,
        },
        "ocv_curve": [[soc, ocv] for soc, ocv in chemistry.ocv_points],
    }


# --- Escritura -------------------------------------------------------------
class ContactorCommand(BaseModel):
    closed: bool = Field(description="true = cerrar contactor, false = abrir")


class CurrentCommand(BaseModel):
    current_a: float = Field(ge=-300, le=300, description="+ carga / - descarga (A)")


class AmbientCommand(BaseModel):
    ambient_c: float = Field(ge=-20, le=60, description="Temperatura ambiente (°C)")


class SpeedCommand(BaseModel):
    factor: float = Field(ge=0.1, le=60, description="1.0 = tiempo real, 10 = 10x")


class FaultInjectCommand(BaseModel):
    code: int | str = Field(description="Código 1..12 o clave (p. ej. 'cell_ov')")
    duration_s: float | None = Field(default=None, ge=0, description="0 = permanente, None = por defecto")
    cell: int = Field(default=0, ge=0, le=15, description="Celda afectada")
    magnitude: float | None = Field(default=None, description="Sobrescribe la magnitud por defecto")


class FaultClearCommand(BaseModel):
    code: int | str | None = Field(default=None, description="None = limpiar todos")


@router.post("/control/contactor", summary="Abrir/cerrar el contactor")
def set_contactor(command: ContactorCommand, engine: EngineDep, _: WriteDep = None) -> dict[str, Any]:
    engine.controls.contactor_closed = command.closed
    return refresh(engine)


@router.post("/control/current", summary="Imponer corriente de carga/descarga")
def set_current(command: CurrentCommand, engine: EngineDep, _: WriteDep = None) -> dict[str, Any]:
    engine.controls.current_a = command.current_a
    return refresh(engine)


@router.post("/control/ambient", summary="Imponer temperatura ambiente")
def set_ambient(command: AmbientCommand, engine: EngineDep, _: WriteDep = None) -> dict[str, Any]:
    engine.controls.ambient_c = command.ambient_c
    return refresh(engine)


@router.post("/control/speed", summary="Velocidad de simulación")
def set_speed(command: SpeedCommand, engine: EngineDep, _: WriteDep = None) -> dict[str, Any]:
    engine.controls.speed = command.factor
    return refresh(engine)


@router.post("/reset", summary="Reponer fallos")
def reset(engine: EngineDep, _: WriteDep = None) -> dict[str, Any]:
    engine.reset_faults()
    return refresh(engine)


@router.post("/faults/inject", summary="Inyectar un fallo")
def inject_fault(command: FaultInjectCommand, engine: EngineDep, _: WriteDep = None) -> dict[str, Any]:
    try:
        engine.injector.inject(command.code, command.duration_s, command.cell, command.magnitude)
    except KeyError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    refresh(engine)
    return faults_payload(engine)


@router.post("/faults/clear", summary="Limpiar fallos inyectados")
def clear_faults(command: FaultClearCommand, engine: EngineDep, _: WriteDep = None) -> dict[str, Any]:
    removed = engine.injector.clear(command.code)
    refresh(engine)
    payload = faults_payload(engine)
    payload["removed"] = removed
    return payload
