# Plan — BMS Virtual + Batería LiFePO4 16S publicada en Railway

> **Objetivo**: simular un **BMS real** (con su pack de batería) que tu aplicación de control de baterías
> de litio pueda **consumir como si fuera hardware**, con telemetría en vivo, límites de carga/descarga,
> alarmas, inyección de fallos y despliegue en Railway.

**Respuesta corta: sí, es posible.** Con dos límites claros:

| Protocolo | ¿Funciona en Railway? | Comentario |
|---|---|---|
| REST / WebSocket (HTTP) | ✅ Sí | Puerto `$PORT`, dominio HTTPS automático. |
| Modbus TCP | ✅ Sí, con **TCP Proxy** | El cliente debe aceptar `host:puerto` no estándar (proxy tipo `xxx.proxy.rlwy.net:12345`). |
| MQTT | ✅ Sí | Requiere broker (Mosquitto como servicio aparte o broker externo). |
| **CAN bus** (Pylontech/Victron 500 kbps) | ❌ No | No hay bus CAN en la nube. Necesita gateway local (`python-can` + adaptador USB) que reenvíe por TCP. |
| **Modbus RTU / serial** | ❌ No | Igual: gateway local (Raspberry Pi / PC) que traduzca RTU ⇄ TCP. |

⚠️ **Advertencia de ingeniería**: si el lazo de control lo cierra un **inversor real** (no tu app),
no lo hagas sobre Internet. La latencia/jitter de Railway puede provocar disparos falsos. En nube se
prueba la **app**; con hardware real se prueba en local (Docker en la misma LAN).

---

## 1. Decisiones ya tomadas

| Parámetro | Valor |
|---|---|
| Química / pack | **LiFePO4, 16S1P, 100 Ah, 51.2 V nominal, ≈5.1 kWh** (configurable a 2P/200 Ah y otras químicas) |
| Uso | **Banco de pruebas** consumido por una app de control de baterías de litio |
| Protocolos | **Multiprotocolo**: núcleo de simulación único + adaptadores Modbus TCP / REST+WS / MQTT (+ CAN local opcional) |
| Despliegue | Railway (Docker o Nixpacks), volumen persistente para históricos |
| Idioma | Español (código, docs, alarmas y logs) |

## 2. Qué significa “BMS virtual”

Un solo proceso con **una única fuente de verdad** (el estado de la batería) expuesta por varios
protocolos con **coherencia temporal**:

- **Modelo físico** → calcula V, I, T, SoC, SoH en cada paso.
- **Lógica BMS** → protecciones, estados, balanceo, límites dinámicos (CCL/DCL/CVL/DVL).
- **Adaptadores** → publican exactamente ese estado (misma “foto”, mismo timestamp).
- **Inyección de fallos** → provoca OV, UV, OTP, OCP, sensor colgado, contactor soldado… para que
  **tu app demuestre que los detecta y reacciona**.

```mermaid
flowchart LR
  A[Perfil de carga/descarga<br/>+ temperatura ambiente] --> B[Motor de simulación<br/>dt fijo 100 ms]
  B --> C[Modelo eléctrico 1-RC<br/>+ modelo térmico]
  C --> D[Celdas 16S<br/>desbalance + envejecimiento]
  D --> E[Lógica BMS<br/>estados / protecciones / balanceo]
  E --> F[Snapshot inmutable<br/>timestamp + versión]
  F --> G[Modbus TCP server :502]
  F --> H[FastAPI REST + WebSocket]
  F --> I[MQTT publisher]
  F --> J[Dashboard web]
  K[API de control y fallos] --> B
  K --> E
```

## 3. Modelo de la batería (dinámico, no tablas estáticas)

1. **Circuito equivalente 1-RC (Thévenin)** por celda:
   `V = OCV(SoC) − I·R0(SoC,T) − V_RC`, con `dV_RC/dt = I/C1 − V_RC/(R1·C1)`.
   - `OCV(SoC)`: curva LiFePO4 desde CSV (meseta 3.20–3.35 V), interpolación monótona.
   - `R0`, `R1`, `C1`: funciones de SoC y temperatura, con **histéresis** opcional.
2. **Conteo de coulombios** + **EKF opcional** (estimación de SoC con corrección por tensión).
3. **Modelo térmico** de 1–2 nodos: `C_th·dT/dt = I²·R_interna + k·(T_amb − T)` (calentamiento por pérdidas).
4. **Celdas individuales**: dispersión de capacidad (±1–2 %) y SoC inicial (desbalance), para que el
   balanceo pasivo tenga algo real que hacer.
5. **Envejecimiento (SoH)**: pérdida de capacidad y aumento de resistencia por Ah acumulados/ciclos.
6. **Escenarios deterministas**: semilla fija → mismo resultado reproducible (tests de regresión).

Complejidad controlable: empieza con **1-RC + térmico 1 nodo**; 2-RC y EKF son incrementales.

## 4. Lógica del BMS (lo que tu app va a probar)

- **Máquina de estados**: `INIT → STANDBY → CHARGE | DISCHARGE → FAULT (latching) → RECOVERY`.
- **Protecciones con umbral de disparo y de reposición + temporización (debounce)**:
  - Sobretensión / subtensión de celda y de pack (OVP/UVP).
  - Sobrecorriente de carga / descarga (OCCP/DOCP) y **cortocircuito** (disparo rápido).
  - Sobretemperatura / subtemperatura de carga (OTP/UTP) — típico LFP: no cargar < 0 °C.
  - Desbalance excesivo (ΔV entre celdas).
- **Límites dinámicos publicados** (como un BMS comercial): `CCL` (corriente máx. carga),
  `DCL` (máx. descarga), `CVL` (tensión objetivo de carga), `DVL` (tensión mínima de descarga),
  recalculados según SoC, temperatura y alarmas activas.
- **Balanceo pasivo**: resistencia conmutada cuando `V_celda > umbral` y en reposo/carga; disipa
  energía real del modelo (se nota en la temperatura).
- **Contactores / relé**: apertura por fallo, pre-carga opcional, estado publicado.
- **Alarmas**: bitfield de *warnings* y *faults* + códigos con nombre, igual que un equipo industrial.
- **Histéresis y chatter**: configurables, para probar que tu app no entra en bucles de alarma.

## 5. Contrato de comunicación

### 5.1 Modbus TCP (lo que suele esperar un inversor/EMS)

- Librería: **pymodbus 3.x** en modo servidor asíncrono, `unit id` configurable (1 por defecto).
- Soporte: FC `03`, `04`, `06`, `16`. Múltiples clientes simultáneos con lectura del **mismo snapshot**.
- Mapa propuesto (se ajusta en Fase 0 al mapa real de tu app/equipo):

| Dirección | Registros | Contenido | Escala | Acceso |
|---|---|---|---|---|
| `0x0000–0x000F` | 16 | Tensión de cada celda | mV (uint16) | R (FC4) |
| `0x0010–0x0013` | 4 | Temperaturas (celdas, PCB, ambiente, MOS) | 0.1 °C | R |
| `0x0020` | 1 | Tensión de pack | 0.01 V | R |
| `0x0021` | 1 | Corriente (carga +, descarga −) | 0.1 A (int16) | R |
| `0x0022` | 1 | SoC | 0.1 % | R |
| `0x0023` | 1 | SoH | 0.1 % | R |
| `0x0024–0x0026` | 3 | V máx., V mín., ΔV | mV | R |
| `0x0027` | 1 | T máx. | 0.1 °C | R |
| `0x0028` | 1 | Ciclos equivalentes | ciclos | R |
| `0x0029` | 1 | Bitmask de balanceo (16 celdas) | bits | R |
| `0x002A` | 1 | Estado BMS (0–5) | enum | R |
| `0x002B–0x002C` | 2 | Warnings / Faults | bits | R |
| `0x0030–0x0033` | 4 | CCL, DCL, CVL, DVL | 0.1 A / 0.01 V | R |
| `0x0100` | 1 | Comando contacto (1 = cerrar) | — | R/W (FC6/16) |
| `0x0101` | 1 | Reset de fallo (escribir 1) | — | W |
| `0x0110` | 1 | Velocidad de simulación | 0.1× | R/W |
| `0x0120` | 1 | Setpoint de corriente de carga/descarga | 0.1 A (int16) | R/W |
| `0x0130` | 1 | Inyectar código de fallo | código | W |
| `0x0140` | 1 | Temperatura ambiente | 0.1 °C | R/W |

> Si tu app ya habla un BMS concreto (Pylontech, Deye, Victron, SunSpec), **ese** mapa manda: se copia
> registro a registro en Fase 0 y este mapa queda como referencia/demo.

### 5.2 REST + WebSocket

```
GET    /health
GET    /api/v1/state                 # snapshot completo (V, I, T, SoC, SoH, estado, alarmas)
GET    /api/v1/cells                 # 16 celdas: V, T, balanceando
GET    /api/v1/limits                # CCL/DCL/CVL/DVL + motivo del límite
POST   /api/v1/control/contactor     # {"closed": true}
POST   /api/v1/control/load          # {"current_a": -40}  (perfil manual)
POST   /api/v1/control/speed         # {"factor": 1.0}
POST   /api/v1/scenario/{nombre}/start|stop
POST   /api/v1/faults/inject         # {"code": "CELL_OV", "cell": 7}
POST   /api/v1/faults/clear
POST   /api/v1/reset
WS     /api/v1/ws                    # telemetría 1 Hz (JSON o MessagePack)
```

### 5.3 MQTT

- `bms/{id}/state`, `bms/{id}/cells`, `bms/{id}/alarms`, `bms/{id}/limits` (retained).
- Comandos: `bms/{id}/cmd/{contactor,reset,fault,speed}`.
- Broker: **Mosquitto** como servicio Railway (DNS interno `mosquitto.railway.internal:1883`) o
  broker gestionado (HiveMQ/EMQX Cloud) si no quieres administrarlo.

### 5.4 CAN (opcional, fuera de la nube)

- `python-can` + `cantools` (DBC), ejecutado **en local** con adaptador USB-CAN o SocketCAN.
- Modo puente: gateway local ↔ simulación en Railway por WebSocket.
- Alternativa: todo el sistema en Docker local cuando se pruebe con hardware real.

## 6. Banco de pruebas: inyección de fallos y escenarios

Catálogo mínimo (cada uno con disparo programable por tiempo o por condición):

- `CELL_OV`, `CELL_UV`, `PACK_OV`, `PACK_UV`
- `OVERTEMP`, `UNDERTEMP_CHARGE`, `TEMP_SENSOR_STUCK`, `TEMP_SENSOR_OPEN`
- `OCP_CHARGE`, `OCP_DISCHARGE`, `SHORT_CIRCUIT`
- `CONTACTOR_WELDED`, `PRECHARGE_FAIL`
- `CELL_DISCONNECT`, `IMBALANCE_HIGH`, `SOC_JUMP`, `COULOMB_DRIFT`
- `COMM_TIMEOUT` (simula pérdida de comunicación con el exterior)

Escenarios tipo (YAML, persistidos en volumen):

```yaml
nombre: ciclo_solar_dia
dt_ms: 100
semilla: 42
duracion_h: 24
perfil_carga:   # W, por tramo horario
  - {hasta_h: 7,  potencia_w: -800}    # descarga nocturna
  - {hasta_h: 15, potencia_w: 2500}    # FV cargando
  - {hasta_h: 24, potencia_w: -1200}
ambiente_c: {min: 12, max: 28}
balanceo: {activo: true, umbral_v: 3.45}
fallos:
  - {t_h: 10.5, code: OVERTEMP, valor_c: 62, durar_min: 20}
```

Resultado: traza CSV/Parquet + informe de eventos → sirve para **ajustar los umbrales de tu app**.

## 7. Estructura del repositorio

```
bateria-virtual/
├─ app/
│  ├─ main.py                 # FastAPI + lifespan (motor, adaptadores)
│  ├─ config.py               # pydantic-settings (env vars)
│  ├─ battery/
│  │  ├─ chemistry.py         # OCV, R0, capacidad (CSV + params)
│  │  ├─ cell.py  pack.py     # modelo 1-RC + térmico + envejecimiento
│  │  └─ scenarios.py         # carga de YAML, perfiles de potencia
│  ├─ bms/
│  │  ├─ state_machine.py
│  │  ├─ protections.py       # OVP/UVP/OCP/OTP con tiempos
│  │  ├─ balancing.py
│  │  ├─ estimator.py         # coulomb counting (+ EKF opcional)
│  │  └─ faults.py            # códigos, latching, bitfields
│  ├─ simulation/
│  │  ├─ engine.py            # bucle asyncio dt fijo, reloj acelerado
│  │  └─ snapshot.py          # estado inmutable + timestamp
│  ├─ protocols/
│  │  ├─ modbus_server.py
│  │  ├─ register_map.py      # única fuente del mapa + export a CSV/MD
│  │  ├─ rest_api.py
│  │  ├─ ws.py
│  │  └─ can_gateway.py       # solo local
│  └─ web/                    # dashboard (htmx/JS ligero o SPA mínima)
├─ data/                      # curvas OCV, params, escenarios
├─ tests/
├─ Dockerfile
├─ railway.toml
├─ pyproject.toml             # uv/pip + ruff + pytest
└─ docs/{register_map.md, arquitectura.md, runbook.md}
```

## 8. Despliegue en Railway

**Servicios del proyecto**

1. `bms-sim` (Docker): FastAPI/uvicorn en `0.0.0.0:$PORT` + servidor Modbus en `0.0.0.0:502`.
2. `mosquitto` (opcional): broker MQTT interno.
3. Volumen persistente montado en `/data` (SQLite de escenarios, trazas, estado guardado).

**Puntos concretos a configurar**

- `railway.toml`: `healthcheckPath = "/health"`, política de reinicio `ON_FAILURE` con reintentos.
- **TCP Proxy** en el puerto 502 para Modbus. El cliente externo usará
  `nombre.proxy.rlwy.net:<puerto-asignado>`; verifica el límite de proxies TCP de tu plan si
  necesitas más de un puerto no-HTTP.
- Variables: `BMS_PACK=LFP_16S_100AH`, `BMS_SPEED=1.0`, `MODBUS_UNIT=1`,
  `MQTT_URL=mqtt://mosquitto.railway.internal:1883`, `BMS_API_TOKEN=...`, `DATA_DIR=/data`.
- **Escritura en disco efímera**: todo lo que deba sobrevivir a un redeploy va al volumen.
- Reloj: usar `time.monotonic()` para el `dt`; no confiar en que el reloj del contenedor sea exacto.
- **Sin plan gratuito permanente** en Railway (crédito de prueba + plan Hobby): confirma precios vigentes.
- Arranque en frío: mantén el servicio siempre activo mientras dure la campaña de pruebas.

**Seguridad (importante en Modbus)**

Modbus TCP **no tiene autenticación**. Un TCP Proxy público permite leer *y escribir* registros de
control a cualquiera que conozca el host/puerto.

- Deja en escritura solo lo imprescindible y valida rangos.
- Para escribir (fallos, setpoints) usa REST con `BMS_API_TOKEN`.
- Si el banco debe ser privado: túnel WireGuard/Tailscale o VPN hacia la app, no exponer el proxy.
- El dashboard puede ir tras básica auth o solo mostrar lectura.

## 9. Fases, entregables y criterios de aceptación

| Fase | Trabajo | Entregable | Criterio de aceptación |
|---|---|---|---|
| **0. Contrato** | Capturar el protocolo real que espera tu app (si existe) y cerrar el mapa de registros + API | `docs/register_map.md` | Tu app conecta a un dummy y no da error de *timeout* ni de escala |
| **1. Núcleo físico** | Celdas 16S, OCV/R0, 1-RC, térmico, coulomb counting, escenario manual | `app/battery`, tests | Energía conservada; SoC 100→0 % en el tiempo esperado (±2 %); T estable en reposo |
| **2. Lógica BMS** | Estados, protecciones con tiempos, límites dinámicos, balanceo, SoH básico | `app/bms`, tests | Cada protección dispara y se repone con las histéresis definidas; sin *chatter* |
| **3. Modbus TCP** | Servidor async, mapa completo, multi-cliente | `protocols/modbus_server.py` + validación con `pymodbus`/`mbpoll` | 10 clientes concurrentes, lectura completa < 50 ms, valores coherentes |
| **4. REST/WS + dashboard** | Endpoints, telemetría 1 Hz, UI mínima (V/I/SoC/celdas/alarmas) | `rest_api.py`, `web/` | Dashboard actualiza a 1 Hz sin fugas; errores devuelven JSON claro |
| **5. MQTT** | Publicación retained + comandos | `mqtt_publisher.py` | Suscriptor externo recibe estado y ejecuta comandos |
| **6. Fallos y escenarios** | Catálogo de fallos, YAML, trazas, informe | `simulation/scenarios.py`, `docs/runbook.md` | Reproducible con semilla; informe genera eventos esperados |
| **7. Railway** | Dockerfile, `railway.toml`, TCP proxy, volumen, pruebas desde fuera | Servicio público | 24 h de *soak test* sin caídas; tu app funciona contra la URL pública |
| **8. Extras** | EKF, 2-RC, envejecimiento avanzado, gateway CAN local | rama aparte | No rompe contrato (tests de la Fase 0 en verde) |

**Estimación orientativa**: 6–9 jornadas de ~6 h (Fases 0–7). Fase 8 aparte.

## 10. Pruebas

- **Unitarias**: monotonía de OCV, conservación de energía, tiempos de disparo/reposición, balanceo,
  régimen térmico (`I²R` vs disipación).
- **Integración**: `pymodbus` cliente real contra el servidor; 10 conexiones simultáneas;
  reconexión tras corte del proxy.
- **Contrato**: script que recorre todo el mapa y comprueba escalas/límites.
- **Soak 24 h**: sin deriva de memoria, sin saltos de SoC, logs de alarmas coherentes.
- **Regresión de escenarios**: mismo YAML + semilla ⇒ mismas métricas finales (±0.1 %).

## 11. Riesgos y límites

| Riesgo | Mitigación |
|---|---|
| Mapa de registros distinto al que espera tu app | Fase 0 obligatoria: capturar tráfico real o documentación del equipo |
| Latencia/jitter de Railway | Solo pruebas funcionales en nube; lazo cerrado con hardware, en local |
| Modbus sin auth expuesto | Escrituras mínimas + token en REST + túnel/VPN si es privado |
| Un solo puerto HTTP público | HTTP en `$PORT`; lo demás por TCP Proxy o servicio separado |
| Estado efímero del contenedor | Volumen `/data` + snapshots de estado |
| Escalas/overflow en registros (int16, mV) | `register_map.py` con validación y tests de rango |
| Deriva del reloj / `dt` variable | Bucle de paso fijo con `monotonic()` y contador de pasos |

## 12. Decisiones abiertas (a confirmar antes de Fase 0)

1. ¿Tu app ya habla con un BMS concreto? (marca/modelo o DBC/PDF de registros) → clonamos ese mapa.
2. ¿Necesita **CAN** o solo Modbus TCP/MQTT para el banco?
3. ¿Cuántos clientes simultáneos y a qué frecuencia de sondeo? (p. ej. 1 Hz, 1 s timeout).
4. ¿El banco debe ser **privado** (VPN/token) o público para demos?
5. ¿Se necesita histórico largo (días) y exportación de informes para ajustar la app?
6. ¿Tiempo real estricto o se permite acelerar la simulación (×10) para campañas largas?

## 13. Siguiente paso propuesto

Cerrar la Fase 0: escribir `docs/register_map.md` + `docs/contrato_api.md` y un **dummy Modbus**
mínimo (valores fijos) para que tu app se conecte hoy mismo y validemos host/puerto/escalas en Railway.
Con eso verificado, se implementa el modelo físico real (Fase 1) sin riesgo de rehacer el contrato.

---

## 14. Anexo A — requisito “consumo por IP”

Requisito confirmado: **la batería se consume por IP** (TCP), no por serial.

- **Implementado**: servidor Modbus TCP en `0.0.0.0:502` local y `0.0.0.0:1502` en Docker
  (puerto no privilegiado, el contenedor no corre como root). El *unit id* se acepta cualquiera.
- **En LAN**: `tcp://<IP-del-equipo>:502` (Windows permite 502 sin privilegios; Linux requiere
  root o `CAP_NET_BIND_SERVICE`).
- **En Railway**: se consume por el **TCP Proxy** (`host.proxy.rlwy.net:<puerto>`).
- **Límite importante**: si la app exige una **IPv4 literal fija**, Railway **no** la garantiza
  (el proxy pasa por balanceadores compartidos y la IP puede cambiar). Soluciones:
  1. Desplegar la misma imagen en un **VPS con IP estática** (recomendado para equipos industriales).
  2. **VPS como relé** (`socat`/`frp`/WireGuard) manteniendo la simulación en Railway.
  3. Tunnel tipo Cloudflare Spectrum (de pago) si se necesita IP fija sin VPS.
- Detalle completo: `docs/despliegue_railway.md`.

## 15. Estado de ejecución (Fase 0 completada)

| Entregable | Archivo | Estado |
|---|---|---|
| Mapa de registros (fuente única) | `app/protocols/register_map.py` + `docs/register_map.md` | ✅ |
| Contrato HTTP | `docs/contrato_api.md` | ✅ |
| Servidor Modbus TCP multi-cliente | `app/protocols/modbus_server.py` | ✅ |
| Dummy dinámico (coulomb + OCV + térmico) | `app/battery/demo_model.py` | ✅ |
| Motor de paso fijo | `app/simulation/engine.py` | ✅ |
| API REST + dashboard | `app/api.py`, `app/web.py` | ✅ |
| Docker + Railway | `Dockerfile`, `railway.toml`, `docs/despliegue_railway.md` | ✅ |
| Tests (17) y prueba de humo Modbus | `tests/`, `scripts/smoke_modbus.py` | ✅ |

Verificado en local: lectura de 16 celdas por Modbus, escritura del setpoint
(`0x0120` = −50 A) y reflejo inmediato en `GET /api/v1/state`.

**Pendiente inmediato (Fase 1)**: sustituir el modelo demo por 1-RC por celda con
`R0(SoC,T)`, `R1/C1`, histéresis y curva OCV desde CSV.

## 16. Estado de ejecución (Fase 1 completada)

| Entregable | Archivo | Estado |
|---|---|---|
| Curva OCV editable (LFP, 22 puntos) | `app/battery/data/lfp_ocv.csv` | ✅ |
| Química: OCV, `R0(SoC,T)`, `R1/C1`, histéresis | `app/battery/chemistry.py` | ✅ |
| Pack 1-RC por celda + térmico + balanceo pasivo | `app/battery/pack.py` | ✅ |
| Integración en motor/Modbus/REST | `app/simulation/engine.py`, `app/api.py` | ✅ |
| Endpoint de parámetros | `GET /api/v1/model` | ✅ |
| Documento del modelo | `docs/modelo_bateria.md` | ✅ |
| Tests (33 en total) | `tests/test_chemistry.py`, `tests/test_pack.py` | ✅ |

Verificado: caída óhmica de ~0,5 V a 50 A, recuperación al reposo, desbalance
entre celdas de 7 mV con carga, temperatura que sube ~0,3 K en 10 min a 50 A y
vuelve al ambiente, y `SoC` que integra la corriente con corrección por capacidad real.

**Siguiente (Fase 2)**: protecciones con disparo/reposición y temporización,
máquina de estados que abra el contactor, balanceo gobernado por el BMS y límites
dinámicos publicados (CCL/DCL/CVL/DVL).

## 17. Estado de ejecución (Fase 2 completada)

| Entregable | Archivo | Estado |
|---|---|---|
| Catálogo de 8 protecciones con retardos | `app/bms/protections.py` | ✅ |
| Controlador: estados, contactor con pre-carga, balanceo, límites | `app/bms/controller.py` | ✅ |
| Separación física ⇄ BMS en el pack | `app/battery/pack.py` | ✅ |
| Motivos de derrateo publicados | `Snapshot.limit_reasons`, `/api/v1/limits` | ✅ |
| Endpoint de protecciones | `GET /api/v1/protections` | ✅ |
| Documento | `docs/bms.md` | ✅ |
| Tests (44 en total) | `tests/test_bms.py` | ✅ |

Verificado con cliente Modbus real (`scripts/demo_fallo.py`): 400 A provocan
`SHORT_CIRCUIT` (registro `0x002C` = 64), el contactor abre (`0x0035` = 0), el estado
pasa a `FAULT` (`0x002A` = 4) y tras reset vuelve a `STANDBY` con contactor cerrado.

**Siguiente (Fase 3)**: robustez multi-cliente (10 conexiones simultáneas), reconexión,
validación de escalas y SoC/SoH persistentes entre reinicios.

## 18. Estado de ejecución (Fase 3 completada)

| Entregable | Archivo | Estado |
|---|---|---|
| Persistencia atómica del estado (SoC/SoH/ciclos/temperatura) | `app/simulation/persistence.py` | ✅ |
| Autoguardado periódico y restauración al arrancar | `app/simulation/engine.py` | ✅ |
| Validación de rangos en registros de control | `app/protocols/modbus_server.py` | ✅ |
| Métricas de paso en `/health` | `app/main.py` | ✅ |
| Documento de operación | `docs/operacion.md` | ✅ |
| Tests de integración TCP y persistencia (57 en total) | `tests/test_modbus_integration.py`, `tests/test_persistence.py` | ✅ |

Verificado: 10 clientes Modbus concurrentes, reconexión repetida, escritura fuera de rango
recortada a 60 °C, y reinicio real del servicio con restauración de SoC 61,9 %. El contactor
siempre arranca abierto con pre-carga (la persistencia no restaura estado eléctrico).

**Siguiente (Fase 4)**: WebSocket de telemetría a 1 Hz y dashboard completo con histórico en vivo.

## 19. Estado de ejecución (Fase 4 completada)

| Entregable | Archivo | Estado |
|---|---|---|
| Hub de snapshots con backpressure y límite de frecuencia | `app/realtime.py` | ✅ |
| Endpoint WebSocket con token opcional | `GET /api/v1/ws` | ✅ |
| Dashboard: tarjetas, 3 gráficas 5 min, celdas, alarmas, controles | `app/web.py` | ✅ |
| Reconexión automática + fallback a polling | `app/web.py` | ✅ |
| Coherencia estado/medidas en el snapshot publicado | `app/simulation/engine.py` | ✅ |
| Documento | `docs/interfaz.md` | ✅ |
| Tests (61 en total) | `tests/test_ws.py` | ✅ |

Verificado en navegador: panel en vivo a 2 Hz, `−70 A` aplicados desde el panel reflejados en
< 0,5 s, SoC/temperatura evolucionando, 16 celdas con desbalance de 7 mV y gráficas de tendencia.

**Siguiente (Fase 5)**: publicación MQTT (estado retained + comandos) con Mosquitto como servicio
interno en Railway.

## 20. Estado de ejecución (Fase 6 completada)

| Entregable | Archivo | Estado |
|---|---|---|
| Catálogo de 12 fallos con efectos físicos | `app/bms/faults.py` | ✅ |
| Ganchos en el pack (bias de tensión, offset térmico, corriente parásita, soldado, pre-carga) | `app/battery/pack.py` | ✅ |
| Protecciones nuevas: contactor soldado y fallo de pre-carga | `app/bms/protections.py` | ✅ |
| API de fallos (catálogo, inyectar, limpiar) | `/api/v1/faults*` | ✅ |
| Registros Modbus `0x0130` (código) y `0x0131` (limpiar) | `app/protocols/register_map.py` | ✅ |
| Controles de fallos en el dashboard | `app/web.py` | ✅ |
| Escenarios YAML + traza CSV + resumen | `app/simulation/scenario.py`, `scripts/run_scenario.py` | ✅ |
| Escenarios de ejemplo | `scenarios/*.yaml` | ✅ |
| Documentos | `docs/fallos.md`, `docs/escenarios.md` | ✅ |
| Tests (78 en total) | `tests/test_faults.py`, `tests/test_scenario.py` | ✅ |

Verificado: inyección de `overtemp` por Modbus (`0x0130=4`) dispara `OTP` (faults=4, contactor abierto,
T=65 °C); al limpiar (`0x0131=1`) se recupera a `STANDBY`. Escenario solar de 24 h termina en 54,1 %
con 4,47 kWh cargados y 4,80 kWh descargados; `fallo_termico` y `fallo_celda` registran su línea de
tiempo de fallos con recuperación automática.

**Siguiente (Fase 5)**: MQTT (Mosquitto en Railway) con estado retained y comandos.
