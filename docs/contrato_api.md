# Contrato HTTP (Fase 0)

Base: `http://<host>:<puerto>/api/v1` · Documentación interactiva: `/docs`.

Todas las respuestas son JSON. Si `BMS_API_TOKEN` está definido, los `POST`
requieren la cabecera `X-API-Token`.

## Lectura

### `GET /state`

```json
{
  "timestamp": 1795684800.12,
  "uptime_s": 12.4,
  "state": 1,
  "state_name": "STANDBY",
  "contactor_closed": true,
  "sim_speed": 1.0,
  "pack": { "voltage_v": 52.99, "current_a": 0.0, "power_w": 0.0 },
  "soc_pct": 62.0,
  "soh_pct": 100.0,
  "cycles": 12.0,
  "limits": {
    "ccl_a": 50.0,
    "dcl_a": 100.0,
    "cvl_v": 55.2,
    "dvl_v": 44.8,
    "reasons": []
  },
  "warnings": { "raw": 0, "names": [] },
  "faults": { "raw": 0, "names": [] },
  "cells": {
    "count": 16,
    "voltages_v": [3.308, 3.314, "..."],
    "temps_c": [24.0, 24.6, 23.6, 25.5],
    "vmax_v": 3.316,
    "vmin_v": 3.308,
    "delta_mv": 8.0,
    "balancing_mask": 0,
    "balancing": [false, "..."]
  },
  "temperatures": { "ambient_c": 22.0, "max_c": 25.5, "min_c": 23.6 },
  "control": { "current_a": 0.0, "ambient_c": 22.0, "speed": 1.0 }
}
```

### `GET /cells`
Devuelve el bloque `cells` de `/state`.

### `GET /limits`
Devuelve `ccl_a`, `dcl_a`, `cvl_v`, `dvl_v`, `soc_pct`, `soh_pct` y `reasons`
(`fault`, `low_temp`, `high_temp`, `cell_ov`, `cell_uv`, `soc_high`, `soc_low`).

### `GET /protections`
Estado de las 8 protecciones: umbrales implícitos, retardos de disparo y reposición,
tiempo acumulado y si están enclavadas.

### `WS /ws`
Telemetría en vivo: el mismo JSON que `/state` más `seq`, a `BMS_STREAM_HZ` (2 Hz por
defecto). Requiere `?token=` si hay `BMS_API_TOKEN`. Detalle en [`interfaz.md`](interfaz.md).

```json
{
  "state": "FAULT",
  "active": true,
  "faults": ["SHORT_CIRCUIT"],
  "warnings": [],
  "contactor_closed": false,
  "items": [
    {"key": "short", "fault": "SHORT_CIRCUIT", "trip_delay_s": 0.05,
     "reset_delay_s": 5.0, "tripped": true, "trip_elapsed_s": 0.0, "recover_elapsed_s": 0.0}
  ]
}
```

### `GET /register-map`
Mapa Modbus serializado (dirección, hex, nombre, escala, unidad, acceso, tipo).

### `GET /network`
IPs locales del proceso y pista de conexión (útil para consumo por IP en LAN).

## Escritura

| Endpoint | Cuerpo | Efecto |
|---|---|---|
| `POST /control/contactor` | `{"closed": false}` | Abre el contactor; la corriente cae a 0 |
| `POST /control/current` | `{"current_a": -40}` | Impone corriente (+ carga / − descarga) |
| `POST /control/ambient` | `{"ambient_c": 30}` | Cambia la temperatura ambiente |
| `POST /control/speed` | `{"factor": 10}` | 10× tiempo simulado |
| `POST /reset` | — | Repone fallos |

Todos responden con el snapshot actualizado (misma forma que `/state`).

### Ejemplos

```powershell
# Descarga de 40 A
Invoke-RestMethod -Method Post -Uri http://localhost:8000/api/v1/control/current `
  -ContentType application/json -Body '{"current_a": -40}'

# Con token
Invoke-RestMethod -Method Post -Uri http://localhost:8000/api/v1/control/speed `
  -Headers @{ "X-API-Token" = $env:BMS_TOKEN } `
  -ContentType application/json -Body '{"factor": 10}'
```

## Equivalencia HTTP ⇄ Modbus

| Mando HTTP | Registro Modbus |
|---|---|
| `contactor` | `0x0100` (1 = cerrado) |
| `current_a` | `0x0120` (0.1 A, int16) |
| `ambient_c` | `0x0140` (0.1 °C) |
| `speed` | `0x0110` (×10) |
| `reset` | `0x0101` (escribir 1) |

Los dos caminos escriben el mismo `ControlState` del motor, así que no se pisan.
