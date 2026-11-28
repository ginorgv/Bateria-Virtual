# Inyección de fallos (Fase 6)

Código: `app/bms/faults.py`. Un fallo inyectado modifica **lo que el BMS mide**
(tensiones, temperaturas, corriente) o el **estado del hardware** (contactor
soldado, pre-carga bloqueada), de forma que el BMS reacciona como ante un fallo real.

## 1. Catálogo

| Código | Clave | Efecto | Magnitud por defecto | Duración por defecto |
|---|---|---|---|---|
| 1 | `cell_ov` | Suma offset a la tensión de la celda N | +0,45 V | 60 s |
| 2 | `cell_uv` | Resta offset a la tensión de la celda N | −0,95 V | 60 s |
| 3 | `cell_imbalance` | Crea ΔV en la celda N | +0,06 V | 120 s |
| 4 | `overtemp` | Suma offset a los sensores de temperatura | +42 °C | 120 s |
| 5 | `undertemp` | Resta offset a los sensores | −30 °C | 120 s |
| 6 | `ocp_discharge` | Corriente de descarga parásita | −150 A | 30 s |
| 7 | `ocp_charge` | Corriente de carga parásita | +75 A | 30 s |
| 8 | `short_circuit` | Corriente extrema de descarga | −400 A | 10 s |
| 9 | `contactor_welded` | La corriente sigue fluyendo con el contacto abierto | — | permanente |
| 10 | `precharge_fail` | El contactor nunca llega a cerrar | — | permanente |
| 11 | `temp_sensor_fault` | Lectura de temperatura fuera de rango | 150 °C | 120 s |
| 12 | `comm_timeout` | Activa el aviso `COMM_TIMEOUT` (sin fallo) | — | permanente |

`duration_s = 0` significa **permanente** hasta limpiar.

## 2. Efecto sobre el BMS

| Fallo | Protección que dispara |
|---|---|
| `cell_ov` / `cell_imbalance` | `OVP` (o aviso `CELL_OV` si no llega al umbral) |
| `cell_uv` | `UVP` |
| `overtemp` | `OTP` |
| `undertemp` | `UTP` (solo si está cargando) |
| `ocp_discharge` | `DOCP` |
| `ocp_charge` | `OCCP` |
| `short_circuit` | `SHORT_CIRCUIT` (0,05 s) |
| `contactor_welded` | `CONTACTOR_WELDED` (corriente con el contacto abierto) |
| `precharge_fail` | `PRECHARGE_FAIL` (2 s sin cerrar) |
| `temp_sensor_fault` | `SENSOR_FAULT` |

Los fallos expiran por duración o al limpiarlos. La protección se repone sola
cuando la magnitud vuelve al rango **y** transcurre su retardo de reposición
(p. ej. OTP: 10 s por debajo de 55 °C). Si la causa persiste, vuelve a disparar.

## 3. API

```powershell
# Catálogo + fallos activos
Invoke-RestMethod http://localhost:8000/api/v1/faults

# Inyectar sobretensión en la celda 7 durante 120 s
Invoke-RestMethod -Method Post -Uri http://localhost:8000/api/v1/faults/inject `
  -ContentType application/json `
  -Body '{"code": "cell_ov", "cell": 7, "duration_s": 120}'

# Fallo permanente con magnitud propia
Invoke-RestMethod -Method Post -Uri http://localhost:8000/api/v1/faults/inject `
  -ContentType application/json `
  -Body '{"code": 9}'

# Limpiar todos (o solo uno: {"code": "overtemp"})
Invoke-RestMethod -Method Post -Uri http://localhost:8000/api/v1/faults/clear `
  -ContentType application/json -Body '{}'
```

Respuesta (recortada):

```json
{
  "state": "FAULT",
  "faults": ["OVP"],
  "active": [
    {"code": 1, "key": "cell_ov", "cell": 7, "magnitude": 0.45, "remaining_s": 118.5}
  ]
}
```

## 4. Modbus

| Registro | Acción |
|---|---|
| `0x0130` | Escribir el **código** del fallo (1–12); el registro vuelve a 0 |
| `0x0131` | Escribir 1 para limpiar todos los fallos inyectados |

```powershell
.\.venv\Scripts\python scripts\demo_inyeccion.py 127.0.0.1 502
```

Salida real:

```
inicio                     estado=STANDBY    contactor=1  T= 23.0 °C  faults=  0 []
tras inyectar overtemp     estado=FAULT      contactor=0  T= 65.0 °C  faults=  4 ['OTP']
  disparo detectado: True
tras limpiar               estado=STANDBY    contactor=1  T= 23.0 °C  faults=  0 []
  recuperado: True
```

## 5. Uso en el dashboard

El panel tiene un selector con el catálogo y dos botones (**Inyectar fallo** y
**Limpiar fallos**). Los fallos aparecen en el panel de alarmas en cuanto el BMS
los detecta.

## 6. Notas de diseño

- La inyección actúa sobre **lecturas**, no sobre el SoC real: un `cell_ov` no
  carga la batería, solo engaña al BMS, igual que un sensor o una celda real.
- Un `contactor_welded` **sí** deja pasar corriente real; es el único fallo que
  rompe el corte de seguridad y por eso dispara `CONTACTOR_WELDED`.
- `comm_timeout` es solo aviso (`warnings`), nunca abre el contactor.
