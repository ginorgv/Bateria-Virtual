# BMS: protecciones, estados y límites (Fase 2)

Código: `app/bms/controller.py` (lógica), `app/bms/protections.py` (catálogo) y
`app/bms/codes.py` (bitfields). El pack (`app/battery/pack.py`) solo hace física:
el BMS decide cuándo abrir el contactor y qué celdas balancear.

## 1. Flujo de cada paso

```mermaid
flowchart LR
  P[Pack: V, I, T, SoC] --> M[Medición]
  M --> PR[Protecciones<br/>temporizadas]
  PR --> C[Contactor<br/>pre-carga 0,5 s]
  C --> S[Estado<br/>OFF/STANDBY/CHARGE/DISCHARGE/FAULT]
  S --> B[Balanceo<br/>máscara de celdas]
  B --> L[Límites CCL/DCL/CVL/DVL<br/>con motivo]
  L --> R[Snapshot<br/>Modbus + REST]
```

## 2. Máquina de estados

```mermaid
stateDiagram-v2
  [*] --> OFF
  OFF --> STANDBY: pre-carga OK (0,5 s)
  STANDBY --> CHARGE: I > 0,5 A
  STANDBY --> DISCHARGE: I < −0,5 A
  CHARGE --> STANDBY: fin de carga
  DISCHARGE --> STANDBY: fin de descarga
  CHARGE --> FAULT: disparo
  DISCHARGE --> FAULT: disparo
  STANDBY --> FAULT: disparo
  FAULT --> STANDBY: reset + condición sana
  STANDBY --> OFF: comando de apertura
```

- En `FAULT` el contactor **abre** y la corriente cae a 0 en el siguiente paso.
- Un fallo no se borra solo mientras la condición siga presente: al reponerlo,
  si la causa persiste, **vuelve a disparar** tras el retardo de disparo (como un BMS real).

## 3. Protecciones

| Clave | Fallo | Disparo | Reposición | Retardo disparo | Retardo reposición |
|---|---|---|---|---|---|
| `ovp` | `OVP` | V_celda ≥ `v_max` (3,65 V) | ≤ 3,60 V | 1 s | 3 s |
| `uvp` | `UVP` | V_celda ≤ `v_min` (2,50 V) | ≥ 2,60 V | 1 s | 3 s |
| `otp` | `OTP` | T ≥ 60 °C | ≤ 55 °C | 2 s | 10 s |
| `utp` | `UTP` | Cargando y T ≤ 0 °C | T ≥ 5 °C | 2 s | 10 s |
| `occp` | `OCCP` | I ≥ 1,2 × CCL | I ≤ CCL | 0,5 s | 3 s |
| `docp` | `DOCP` | I ≤ −1,2 × DCL | I ≥ −DCL | 0,5 s | 3 s |
| `short` | `SHORT_CIRCUIT` | \|I\| ≥ 3 × DCL | ≤ 2,4 × DCL | 0,05 s | 5 s |
| `sensor` | `SENSOR_FAULT` | T fuera de [−40, 100] °C | dentro de rango | 0,2 s | 5 s |

Los umbrales de tensión salen de `Chemistry` (`v_max`, `v_min`), así que cambiar de
química los cambia automáticamente.

## 4. Avisos (no abren el contactor)

| Bit | Se activa cuando |
|---|---|
| `CELL_OV` | V_celda ≥ 3,50 V |
| `CELL_UV` | V_celda ≤ 2,90 V |
| `OVERTEMP` | T ≥ 50 °C |
| `UNDERTEMP` | Cargando y T ≤ 2 °C |
| `OCP_CHARGE` / `OCP_DISCHARGE` | I supera CCL / DCL publicados |
| `IMBALANCE` | ΔV entre celdas > 50 mV |

## 5. Contactor y pre-carga

- Al pedir cierre, se simulan **0,5 s de pre-carga** antes de cerrar (evita el
  pico que vería el inversor).
- Un fallo abre el contactor de inmediato; el comando del usuario se conserva.
- Tras el reset, si el comando sigue en “cerrar”, vuelve a pre-cargar y cierra.

## 6. Balanceo pasivo

- Arranca a **3,42 V** por celda y se mantiene hasta **3,40 V** (histéresis).
- Solo con corriente de carga o en reposo (nunca descargando) y sin fallos.
- Cada celda balanceada drena 80 mA de su propio SoC y aporta ~0,28 W de calor al pack.
- La máscara se publica en `0x0029` y en `state.balancing_mask`.

## 7. Límites dinámicos y motivos

| Motivo (`limit_reasons`) | Efecto |
|---|---|
| `fault` | CCL = DCL = 0 |
| `low_temp` | CCL = 0 por debajo de 0 °C; DCL ×0,3 |
| `high_temp` | CCL/DCL ×(1 − (T−40)/20) por encima de 40 °C |
| `cell_ov` | CCL ≤ 5 A (0,05 C) |
| `cell_uv` | DCL ≤ 5 A (0,05 C) |
| `soc_high` / `soc_low` | Informativo (≥ 99,5 % / ≤ 0,5 %) |

`CVL = 3,45 V × nº celdas` y `DVL = 2,80 V × nº celdas`.

## 8. Cómo probarlo

```powershell
# Informe de protecciones
curl http://localhost:8000/api/v1/protections

# Provocar un cortocircuito por Modbus y reponerlo
.\.venv\Scripts\python scripts\demo_fallo.py 127.0.0.1 502
```

Salida esperada:

```
inicio                   I=    0.0 A  estado=STANDBY    contactor=1  faults=  0 []
tras 400 A de descarga   I=    0.0 A  estado=FAULT      contactor=0  faults= 64 ['SHORT_CIRCUIT']
tras reset               I=    0.0 A  estado=STANDBY    contactor=1  faults=  0 []
```

También se puede forzar por REST con `POST /api/v1/control/current` y comprobar
`GET /api/v1/state` (`state_name`, `faults.names`, `limits.reasons`).
