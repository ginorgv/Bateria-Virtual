"""Servidor Modbus TCP: publica el snapshot y aplica los registros de control."""

from __future__ import annotations

import asyncio
import logging
from contextlib import suppress

from pymodbus.datastore import (
    ModbusSequentialDataBlock,
    ModbusServerContext,
    ModbusSlaveContext,
)
from pymodbus.server import StartAsyncTcpServer

from app.config import Settings
from app.protocols.register_map import (
    DATA_SIZE,
    HR_AMBIENT,
    HR_CONTACTOR_CMD,
    HR_CURRENT_SETPOINT,
    HR_FAULT_CLEAR,
    HR_FAULT_INJECT,
    HR_FAULT_RESET,
    HR_SIM_SPEED,
    build_input_registers,
    decode_raw,
    encode_raw,
)
from app.simulation.engine import SimulationEngine
from app.simulation.snapshot import Snapshot

log = logging.getLogger(__name__)


class ModbusTcpServer:
    """Servidor Modbus TCP multi-cliente sobre un datastore compartido.

    ``publish()`` escribe la telemetría en cada paso y ``apply_controls()`` lee
    los registros de control antes de cada paso. Se usa detección de cambios
    para no sobrescribir lo que escribe el cliente y, a la vez, reflejar los
    cambios hechos por la API REST.
    """

    def __init__(self, settings: Settings, engine: SimulationEngine) -> None:
        self._settings = settings
        self._engine = engine
        self._store = ModbusSlaveContext(
            di=ModbusSequentialDataBlock(0, [0] * DATA_SIZE),
            co=ModbusSequentialDataBlock(0, [0] * DATA_SIZE),
            ir=ModbusSequentialDataBlock(0, [0] * DATA_SIZE),
            hr=ModbusSequentialDataBlock(0, [0] * DATA_SIZE),
            zero_mode=True,
        )
        # single=True: acepta cualquier unit id (útil para herramientas de prueba).
        self._context = ModbusServerContext(slaves=self._store, single=True)
        self._task: asyncio.Task[None] | None = None
        self._mirror: dict[int, int] = {}
        self._max_current_a = max(50.0, engine.battery.capacity_ah * 3.0)
        self._bootstrap_control_registers()

    # --- Ciclo de vida ----------------------------------------------------
    @property
    def enabled(self) -> bool:
        return self._settings.modbus_enabled

    @property
    def address(self) -> tuple[str, int]:
        return (self._settings.modbus_host, self._settings.modbus_port)

    async def start(self) -> None:
        if not self.enabled:
            log.info("Modbus TCP deshabilitado (BMS_MODBUS_ENABLED=0)")
            return
        self._task = asyncio.create_task(self._serve(), name="modbus-tcp")
        await asyncio.sleep(0)  # deja que la tarea intente abrir el socket
        host, port = self.address
        log.info("Modbus TCP escuchando en %s:%s (unit id %s)", host, port, self._settings.modbus_unit_id)

    async def _serve(self) -> None:
        host, port = self.address
        try:
            await StartAsyncTcpServer(context=self._context, address=(host, port))
        except asyncio.CancelledError:
            raise
        except OSError as exc:
            log.error("No se pudo abrir Modbus TCP en %s:%s: %s", host, port, exc)
        except Exception:  # noqa: BLE001
            log.exception("Fallo inesperado del servidor Modbus TCP")

    async def stop(self) -> None:
        if self._task is None:
            return
        self._task.cancel()
        with suppress(asyncio.CancelledError):
            await self._task
        self._task = None
        log.info("Modbus TCP detenido")

    # --- Publicación ------------------------------------------------------
    def publish(self, snapshot: Snapshot) -> None:
        """Escribe la telemetría en FC4 y en el espejo FC3."""
        if not self.enabled:
            return
        values = build_input_registers(snapshot)
        self._store.setValues(4, 0, values)
        self._store.setValues(3, 0, values)

    # --- Control ----------------------------------------------------------
    def apply_controls(self) -> None:
        """Sincroniza los registros de control con :class:`ControlState`."""
        if not self.enabled:
            return
        controls = self._engine.controls

        raw = self._read(HR_CONTACTOR_CMD)
        if raw != self._mirror[HR_CONTACTOR_CMD]:
            controls.contactor_closed = raw != 0
        self._write(HR_CONTACTOR_CMD, 1 if controls.contactor_closed else 0)

        if self._read(HR_FAULT_RESET):
            self._engine.reset_faults()
            self._write(HR_FAULT_RESET, 0)

        raw = self._read(HR_SIM_SPEED)
        if raw != self._mirror[HR_SIM_SPEED] and raw > 0:
            controls.speed = max(0.1, min(60.0, raw / 10.0))
        self._write(HR_SIM_SPEED, encode_raw(controls.speed, 0.1))

        raw = self._read(HR_CURRENT_SETPOINT)
        if raw != self._mirror[HR_CURRENT_SETPOINT]:
            requested = decode_raw(raw, 0.1, signed=True)
            limited = max(-self._max_current_a, min(self._max_current_a, requested))
            if limited != requested:
                log.warning(
                    "Setpoint de corriente fuera de rango: %.1f A → %.1f A",
                    requested,
                    limited,
                )
            controls.current_a = limited
        self._write(HR_CURRENT_SETPOINT, encode_raw(controls.current_a, 0.1, signed=True))

        raw = self._read(HR_AMBIENT)
        if raw != self._mirror[HR_AMBIENT]:
            requested = decode_raw(raw, 0.1)
            limited = max(-20.0, min(60.0, requested))
            if limited != requested:
                log.warning("Temperatura ambiente fuera de rango: %.1f °C → %.1f °C", requested, limited)
            controls.ambient_c = limited
        self._write(HR_AMBIENT, encode_raw(controls.ambient_c, 0.1))

        raw = self._read(HR_FAULT_INJECT)
        if raw != self._mirror[HR_FAULT_INJECT]:
            if raw:
                try:
                    fault = self._engine.injector.inject(raw)
                    log.info("Fallo inyectado por Modbus: %s (código %s)", fault.spec.key, raw)
                except KeyError:
                    log.warning("Código de fallo desconocido en 0x0130: %s", raw)
            self._write(HR_FAULT_INJECT, 0)
        self._mirror[HR_FAULT_INJECT] = self._read(HR_FAULT_INJECT)

        if self._read(HR_FAULT_CLEAR):
            self._engine.injector.clear()
            self._write(HR_FAULT_CLEAR, 0)
            self._mirror[HR_FAULT_CLEAR] = 0

    # --- Utilidades -------------------------------------------------------
    def _bootstrap_control_registers(self) -> None:
        controls = self._engine.controls
        initial = {
            HR_CONTACTOR_CMD: 1 if controls.contactor_closed else 0,
            HR_FAULT_RESET: 0,
            HR_FAULT_INJECT: 0,
            HR_FAULT_CLEAR: 0,
            HR_SIM_SPEED: encode_raw(controls.speed, 0.1),
            HR_CURRENT_SETPOINT: encode_raw(controls.current_a, 0.1, signed=True),
            HR_AMBIENT: encode_raw(controls.ambient_c, 0.1),
        }
        for address, raw in initial.items():
            self._store.setValues(3, address, [raw])
            self._mirror[address] = raw

    def _read(self, address: int) -> int:
        return int(self._store.getValues(3, address, 1)[0])

    def _write(self, address: int, raw: int) -> None:
        current = self._read(address)
        if current != raw:
            self._store.setValues(3, address, [raw])
            current = raw
        self._mirror[address] = current
