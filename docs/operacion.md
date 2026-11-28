# Operación (Fase 3)

Robustez del servicio: varios clientes a la vez, reconexiones, validación de
escrituras, persistencia del estado y métricas de salud.

## 1. Multi-cliente

El servidor Modbus es asíncrono y sirve **varias conexiones simultáneas** sobre
el mismo datastore (misma foto del estado). Verificado con 10 clientes
concurrentes en `tests/test_modbus_integration.py`:

```powershell
.\.venv\Scripts\python -m pytest tests\test_modbus_integration.py -q
```

Pruebas incluidas:

| Test | Qué comprueba |
|---|---|
| `test_diez_clientes_simultaneos` | 10 conexiones concurrentes leen sin error |
| `test_reconexion_repetida` | cerrar y reconectar 3 veces seguidas |
| `test_escritura_de_control_se_aplica` | escribir `0x0120` y ver la corriente en `0x0021` |
| `test_escritura_fuera_de_rango_se_limita` | valores absurdos se recortan |
| `test_estado_http_coherente_con_modbus` | REST y Modbus devuelven el mismo SoC |

## 2. Validación de escrituras

Los registros de control se validan en cada tick; un valor fuera de rango se
recorta y se registra un aviso en el log:

| Registro | Rango aceptado | Al salirse |
|---|---|---|
| `0x0100` contacto | 0 / 1 | distinto de 0 = cerrar |
| `0x0110` velocidad | 0,1–60× | recorta |
| `0x0120` corriente | ±3 C (±300 A con 100 Ah) | recorta y avisa |
| `0x0140` ambiente | −20…60 °C | recorta y avisa |
| `0x0101` reset | escribir 1 | se pone a 0 tras aplicarlo |

La API REST valida además con Pydantic (422 si el JSON no cumple el rango).

## 3. Persistencia entre reinicios

- Variable `BMS_PERSIST=1` (activada por defecto en el `Dockerfile`).
- Archivo: `$BMS_DATA_DIR/bms_state.json` (por defecto `./data`, en el
  contenedor `/data`).
- Se guarda **cada** `BMS_PERSIST_INTERVAL_S` segundos (10 por defecto) y al
  apagar el servicio, con escritura atómica (`.tmp` + `replace`).
- Contenido: SoC de **cada celda**, SoH, ciclos, Ah acumulados y temperatura.
- Al arrancar se restaura si el archivo tiene menos de `BMS_STATE_MAX_AGE_H`
  horas (24 por defecto); si está caducado, corrupto o de otra versión, se ignora.
- **El contactor siempre arranca abierto** y hace pre-carga: la persistencia no
  restaura el estado eléctrico, solo el estado electroquímico.

Verificación real (dos arranques del servicio):

```
[arranque 1] Sin estado previo válido; arranque en SoC 62.0 %
[descarga 80 A durante ~5 s]  SoC 61.94 %
[arranque 2] Estado restaurado desde data_test\bms_state.json: SoC 61.9 %
```

En Railway, monta un **volumen en `/data`** (si no, el archivo se pierde en cada
deploy). No escales a más de una réplica: cada réplica guardaría su propio estado.

## 4. Métricas de salud

`GET /health` incluye ahora el coste del bucle de simulación:

```json
{
  "status": "ok",
  "uptime_s": 27.1,
  "ticks": 248,
  "soc_pct": 61.87,
  "sim": { "period_ms": 100.0, "last_step_ms": 0.28, "max_step_ms": 2.45 },
  "modbus": { "enabled": true, "host": "0.0.0.0", "port": 1502 }
}
```

- `last_step_ms` / `max_step_ms`: si `max_step_ms` se acerca a `period_ms`
  (100 ms), hay sobrecarga y la simulación se retrasa.
- `ticks`: número de pasos desde el arranque (debe crecer ~10/s en tiempo real).

## 5. Recomendaciones de despliegue

| Ajuste | Valor sugerido |
|---|---|
| Réplicas | 1 (estado en memoria) |
| Volumen | `/data`, 1 GB sobra |
| `BMS_PERSIST_INTERVAL_S` | 5–10 s |
| `BMS_STATE_MAX_AGE_H` | 24 h (o 0 para “solo restaurar si es muy reciente”) |
| Reinicio | `ON_FAILURE` (ya en `railway.toml`) |

## 6. Comprobación rápida tras desplegar

```powershell
# 1) salud y métricas
Invoke-RestMethod https://<dominio>/health

# 2) estado coherente
(Invoke-RestMethod https://<dominio>/api/v1/state).cells.count   # 16

# 3) Modbus por TCP Proxy
.\.venv\Scripts\python scripts\smoke_modbus.py <host.proxy.rlwy.net> <puerto>

# 4) persistencia: bajar el SoC, reiniciar el servicio y volver a mirar
```
