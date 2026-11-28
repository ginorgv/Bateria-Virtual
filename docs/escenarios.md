# Escenarios (Fase 6)

Código: `app/simulation/scenario.py` · Ejecutor: `scripts/run_scenario.py`.

Un escenario es un YAML con un **perfil** de potencia/corriente, temperatura
ambiente y **fallos programados**. Se ejecuta más rápido que tiempo real y
genera una traza CSV + un resumen JSON.

## 1. Esquema del YAML

| Campo | Tipo | Defecto | Descripción |
|---|---|---|---|
| `name` | str | nombre del archivo | Identificador |
| `duration_h` | float | 1.0 | Duración simulada en horas |
| `dt_s` | float | 1.0 | Paso de integración (s) |
| `seed` | int | 42 | Semilla del desbalance entre celdas |
| `initial_soc_pct` | float | 62.0 | SoC inicial |
| `ambient_c` | float | 22.0 | Temperatura ambiente base |
| `log_every_s` | float | 60.0 | Cada cuánto se escribe una fila del CSV |
| `profile[]` | lista | — | Tramos: `until_h`, y `power_w` **o** `current_a`, más `ambient_c` opcional |
| `faults[]` | lista | — | `t_h`, `code`, `duration_s`, `cell`, `magnitude` |

El perfil se aplica por tramos: en cada instante se usa el último tramo cuyo
`until_h` sea mayor o igual que la hora actual. `power_w > 0` carga,
`power_w < 0` descarga; la corriente se calcula con la tensión real del pack.

## 2. Ejemplos incluidos

| Archivo | Qué prueba |
|---|---|
| `scenarios/ciclo_solar.yaml` | 24 h con descarga nocturna, carga FV y consumo de tarde |
| `scenarios/fallo_termico.yaml` | Carga con `overtemp` inyectado 20 min |
| `scenarios/fallo_celda.yaml` | Descarga con sobretensión forzada en la celda 7 |

Ejecutar:

```powershell
.\.venv\Scripts\python scripts\run_scenario.py scenarios\ciclo_solar.yaml
.\.venv\Scripts\python scripts\run_scenario.py scenarios\fallo_termico.yaml --out data\termico.csv
```

Salida (ciclo solar real):

```json
{
  "name": "ciclo_solar",
  "duration_h": 24.0,
  "steps": 17280,
  "soc_start_pct": 62.033,
  "soc_end_pct": 54.119,
  "cell_v_min": 3.2161,
  "cell_v_max": 3.4807,
  "cell_t_max": 26.51,
  "energy_charge_wh": 4472.2,
  "energy_discharge_wh": 4800.1,
  "final_state": "DISCHARGE",
  "fault_timeline": []
}
```

Con fallo térmico:

```json
"fault_timeline": [
  {"t_h": 0.5,   "faults": ["OTP"], "state": "FAULT"},
  {"t_h": 0.835, "faults": [],      "state": "CHARGE"}
]
```

## 3. Archivos generados

- `data/<name>.csv`: una fila cada `log_every_s` con
  `t_h, soc_pct, soh_pct, pack_v, pack_a, power_w, cell_v_min, cell_v_max,
  cell_t_max, state, warnings, faults, ccl_a, dcl_a`.
- `data/<name>.summary.json`: resumen con energía cargada/descargada, extremos de
  tensión y temperatura, estado final y línea de tiempo de fallos.

## 4. Reproducibilidad

Misma semilla + mismo YAML ⇒ mismos resultados (desbalance de celdas
determinista). Si cambias `dt_s` cambian los detalles numéricos, así que fija el
`dt_s` cuando compares campañas.

## 5. Uso desde Python

```python
from app.simulation.scenario import load_scenario, run_scenario, write_csv

scenario = load_scenario("scenarios/fallo_celda.yaml")
result = run_scenario(scenario)
write_csv(result, "data/fallo_celda.csv")
print(result.summary["fault_timeline"])
```

## 6. Limitaciones

- El perfil es **potencia/corriente impuesta**, no un modelo de inversor o MPPT.
- No hay exportación a red: si la batería está llena, el excedente FV se descarta
  (la corriente se limita a 0).
- Los fallos del escenario usan el mismo catálogo que la API (`docs/fallos.md`).
- Escenarios en **tiempo real** por API (start/stop) no están implementados; hoy
  se ejecutan offline con el script.
