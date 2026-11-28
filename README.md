# BMS Virtual — batería LiFePO4 16S

Simulador de **batería + BMS** consumible **por IP** (Modbus TCP) y por HTTP.
Estado actual: **Fase 2** — modelo electro-térmico 1-RC por celda + BMS con
protecciones temporizadas, contactor con pre-carga, balanceo pasivo gobernado y
límites dinámicos con motivo.

- Plan completo: [`PLAN_BMS_VIRTUAL.md`](PLAN_BMS_VIRTUAL.md)
- Modelo físico: [`docs/modelo_bateria.md`](docs/modelo_bateria.md)
- BMS: [`docs/bms.md`](docs/bms.md)
- Operación: [`docs/operacion.md`](docs/operacion.md)
- Interfaz y WebSocket: [`docs/interfaz.md`](docs/interfaz.md)
- Fallos inyectables: [`docs/fallos.md`](docs/fallos.md)
- Escenarios YAML: [`docs/escenarios.md`](docs/escenarios.md)
- Mapa de registros: [`docs/register_map.md`](docs/register_map.md)
- Despliegue: [`docs/despliegue_railway.md`](docs/despliegue_railway.md)
- Contrato HTTP: [`docs/contrato_api.md`](docs/contrato_api.md)

## Arranque local

**Windows (lo más rápido)**: doble clic en `iniciar_local.bat` (crea el entorno,
instala dependencias, arranca el servicio y abre el dashboard).

Manual:

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements-dev.txt
.\.venv\Scripts\python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

- Dashboard: <http://localhost:8000/>
- API (OpenAPI): <http://localhost:8000/docs>
- Healthcheck: <http://localhost:8000/health>
- Modbus TCP: `tcp://<IP-del-equipo>:502`

> En Windows se puede abrir el 502 sin privilegios. En Linux, para usar el 502
> hay que ejecutar como root o dar `CAP_NET_BIND_SERVICE`; si no, usa
> `BMS_MODBUS_PORT=1502`. El contenedor Docker ya escucha en **1502**.

## Consumir la batería por IP (Modbus TCP)

```python
from pymodbus.client import ModbusTcpClient

client = ModbusTcpClient("192.168.1.50", port=502)  # o <host>.proxy.rlwy.net, <puerto>
client.connect()
pack = client.read_input_registers(0x0020, count=2, slave=1).registers
print("V =", pack[0] / 100, "I =", ((pack[1] - 0x10000) if pack[1] > 0x7FFF else pack[1]) / 10)
client.close()
```

Prueba de humo incluida (lee celdas, escribe un setpoint y comprueba la corriente):

```powershell
.\.venv\Scripts\python scripts\smoke_modbus.py 127.0.0.1 502
```

## Endpoints principales

| Método | Ruta | Descripción |
|---|---|---|
| GET | `/health` | Estado del proceso (usa Railway) |
| GET | `/api/v1/state` | Snapshot completo del pack y del BMS |
| GET | `/api/v1/cells` | 16 celdas: V, T, balanceo |
| GET | `/api/v1/limits` | CCL / DCL / CVL / DVL |
| GET | `/api/v1/register-map` | Contrato Modbus en JSON |
| GET | `/api/v1/model` | Parámetros del pack y de la celda (R0, R1, C1, τ, OCV) |
| GET | `/api/v1/protections` | Protecciones, retardos y estado de disparo |
| GET | `/api/v1/faults` | Catálogo de fallos inyectables y fallos activos |
| GET | `/api/v1/network` | IPs locales y pista de conexión |
| WS | `/api/v1/ws` | Telemetría en vivo (`BMS_STREAM_HZ`, 2 Hz) |
| POST | `/api/v1/control/contactor` | `{"closed": true}` |
| POST | `/api/v1/control/current` | `{"current_a": -40}` (+ carga / − descarga) |
| POST | `/api/v1/control/ambient` | `{"ambient_c": 30}` |
| POST | `/api/v1/control/speed` | `{"factor": 10}` |
| POST | `/api/v1/faults/inject` | `{"code": "cell_ov", "cell": 7, "duration_s": 120}` |
| POST | `/api/v1/faults/clear` | `{}` o `{"code": "overtemp"}` |
| POST | `/api/v1/reset` | Repone fallos del BMS |

Si defines `BMS_API_TOKEN`, los `POST` exigen la cabecera `X-API-Token`.

## Despliegue en Railway (resumen)

1. Sube el repositorio a GitHub y crea un proyecto en Railway apuntando a él
   (`Dockerfile` + `railway.toml` se detectan solos).
2. Añade la variable `BMS_API_TOKEN` (opcional pero recomendable).
3. En *Settings → Networking* genera el dominio HTTP.
4. Añade un **TCP Proxy** con puerto destino **1502** (el que escucha el contenedor).
5. Prueba desde fuera:

   ```powershell
   .\.venv\Scripts\python scripts\smoke_modbus.py <host>.proxy.rlwy.net <puerto>
   ```

Detalles, límites y **cómo obtener una IP fija real**: [`docs/despliegue_railway.md`](docs/despliegue_railway.md).

## Estructura

```
app/
  api.py                 # REST
  main.py                # FastAPI + arranque del motor y Modbus
  web.py                 # dashboard mínimo
  battery/chemistry.py   # OCV, R0, R1, C1, histéresis
  battery/pack.py        # pack 1-RC por celda + térmico + balanceo
  bms/codes.py           # estados, warnings, faults
  bms/protections.py     # catálogo de protecciones (umbrales y retardos)
  bms/controller.py      # estados, contactor, balanceo, límites
  bms/faults.py          # catálogo de fallos inyectables + inyector
  protocols/register_map.py   # contrato Modbus (fuente única)
  protocols/modbus_server.py  # servidor Modbus TCP
  simulation/engine.py   # bucle de paso fijo
  simulation/persistence.py  # estado entre reinicios (JSON atómico)
  simulation/scenario.py # escenarios YAML + traza CSV
  simulation/snapshot.py # estado inmutable publicado
docs/                    # mapa de registros, API, BMS, fallos, escenarios
data/                    # trazas de escenarios (generado)
scenarios/               # YAML de ejemplo
scripts/                 # generadores, humo Modbus, demo de fallos, escenarios
tests/                   # 78 tests
```

## Tests

```powershell
.\.venv\Scripts\python -m pytest -q
```

## Hoja de ruta

| Fase | Contenido | Estado |
|---|---|---|
| 0 | Contrato Modbus/HTTP + dummy dinámico | ✅ |
| 1 | Modelo 1-RC por celda + térmico real | ✅ |
| 2 | Protecciones, estados, balanceo, límites dinámicos | ✅ |
| 3 | Multi-cliente, reconexión, validación de escalas, persistencia | ✅ |
| 4 | WebSocket + dashboard completo | ✅ |
| 5 | MQTT (Mosquitto en Railway) | ⏳ |
| 6 | Inyección de fallos + escenarios YAML | ✅ |
| 7 | Soak test 24 h y despliegue final | ⏳ |
| 8 | EKF, envejecimiento, gateway CAN local | ⏳ |
