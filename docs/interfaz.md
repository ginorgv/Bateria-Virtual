# Interfaz web y streaming (Fase 4)

## 1. Dashboard

`GET /` sirve un panel sin dependencias externas:

- **Cabecera**: estado del BMS, tensión/corriente/potencia, contactor y estado del enlace.
- **Tarjetas**: SoC, SoH, temperatura máxima, Δ entre celdas, CCL/DCL, ciclos y estado.
- **Tendencias (5 min)**: tres gráficas en canvas (tensión, corriente y SoC), 600 puntos.
- **Celdas**: 16 filas con mV (0,1 mV de resolución), temperatura, punto de balanceo y barra de nivel.
- **Alarmas y límites**: `faults`, `warnings` y motivos de derrateo en español.
- **Controles**: corriente, temperatura ambiente, velocidad, abrir/cerrar contactor, reponer fallos
  y **inyectar/limpiar fallos** (selector con el catálogo completo).
- **Token**: si defines `BMS_API_TOKEN`, el campo del panel lo guarda en `sessionStorage`
  y lo envía en `X-API-Token` (POST) y `?token=` (WebSocket).

Si el WebSocket no está disponible, el panel cambia solo a **modo consulta** (polling a 2 s)
y vuelve a en vivo cuando reconecta.

## 2. Protocolo WebSocket

```
GET /api/v1/ws[?token=<BMS_API_TOKEN>]
```

- Mensaje inicial inmediato al conectar (`seq: 0`) y luego uno cada `1 / BMS_STREAM_HZ`
  (2 Hz por defecto → 0,5 s).
- Cada mensaje es el **mismo JSON de `/api/v1/state`** más un campo `seq` incremental.
- Backpressure: cada suscriptor tiene una cola de 8 mensajes; si se retrasa, se descarta
  el más antiguo (el motor nunca se bloquea).
- Token incorrecto: cierre con código `1008`.

Ejemplo de frame (recortado):

```json
{
  "seq": 42,
  "state_name": "DISCHARGE",
  "pack": { "voltage_v": 52.16, "current_a": -70.0, "power_w": -3651.0 },
  "soc_pct": 61.7,
  "limits": { "ccl_a": 50.0, "dcl_a": 100.0, "cvl_v": 55.2, "dvl_v": 44.8, "reasons": [] },
  "faults": { "raw": 0, "names": [] },
  "cells": { "count": 16, "voltages_v": [3.2632, "..."], "balancing": [false, "..."] }
}
```

### Cliente mínimo en Python

```python
import asyncio
import json

import websockets


async def main() -> None:
    async with websockets.connect("ws://localhost:8000/api/v1/ws") as ws:
        async for message in ws:
            state = json.loads(message)
            print(state["soc_pct"], state["pack"]["current_a"], state["state_name"])


asyncio.run(main())
```

### Cliente mínimo en JavaScript

```javascript
const ws = new WebSocket(`ws://${location.host}/api/v1/ws`);
ws.onmessage = (event) => console.log(JSON.parse(event.data).soc_pct);
```

## 3. Ajustes

| Variable | Defecto | Efecto |
|---|---|---|
| `BMS_STREAM_HZ` | `2` | Frecuencia de publicación del WebSocket |
| `BMS_API_TOKEN` | vacío | Protege POST y WebSocket |

## 4. Verificación hecha

- Panel abierto en el navegador integrado: estado `Descargando`, `52.16 V · −70 A`,
  SoC bajando, temperatura subiendo, 16 celdas con desbalance visible (7 mV).
- Control desde el panel: `-70 A` aplicados y reflejados en < 0,5 s.
- 61 tests en verde, incluidos los 4 del WebSocket (estado, token, dos clientes y
  contador en `/health`).

## 5. Vista de ejemplo en PDF

[`vista_ejemplo.pdf`](vista_ejemplo.pdf) recoge el panel en reposo, en descarga y en
fallo, además de la página de controles.

```powershell
.\.venv\Scripts\pip install -r requirements-docs.txt
.\.venv\Scripts\python scripts\generar_pdf_ejemplo.py
```
