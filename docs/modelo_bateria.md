# Modelo de la batería (Fase 1)

Implementación: `app/battery/chemistry.py` (parámetros de celda) y
`app/battery/pack.py` (pack 1-RC electro-térmico). Curva OCV en
`app/battery/data/lfp_ocv.csv`.

## 1. Ecuaciones por celda

Convenio: **I > 0 carga**, I < 0 descarga.

$$
V_i = \mathrm{OCV}(\mathrm{SoC}_i) + h_i + I \cdot R_{0,i}(\mathrm{SoC}_i, T) + V_{RC,i}
$$

$$
\frac{dV_{RC,i}}{dt} = \frac{I}{C_1} - \frac{V_{RC,i}}{R_{1,i} C_1}
\qquad (\tau = R_1 C_1)
$$

$$
\frac{dh_i}{dt} = \frac{h_{objetivo}(I) - h_i}{\tau_h},
\qquad h_{objetivo} = \operatorname{sign}(I)\cdot\frac{H}{2}
$$

$$
\mathrm{SoC}_i(t+\Delta t) = \mathrm{SoC}_i + \frac{(I - I_{bal,i})\,\Delta t}{3600\,C_i}\cdot 100
$$

- `OCV(SoC)`: interpolación lineal de la curva del CSV (extremos planos).
- `h`: histéresis carga/descarga (se relaja a 0 en reposo, τ ≈ 15 min).
- `R0(SoC, T)`: crece al bajar el SoC y al bajar la temperatura.
- `C_i`: capacidad real de la celda (con dispersión de fabricación ±1.5 % y `SoH`).
- `I_bal`: corriente de balanceo pasivo (80 mA) que descarga solo esa celda.

## 2. Modelo térmico

Un nodo para el pack, con gradiente entre celdas para los 4 sensores:

$$
C_{th}\frac{dT}{dt} = \sum_i \left(I^2 R_{0,i} + \frac{V_{RC,i}^2}{R_{1,i}}\right) + P_{bal} - K\,(T - T_{amb})
$$

| Parámetro | Valor (100 Ah) | Efecto |
|---|---|---|
| `C_th` | 45 000 J/K | Inercia térmica (≈ 5 min para notar calor) |
| `K` | 15 W/K | Disipación al ambiente |
| `P_bal` | ≈ 0,28 W por celda | Calor del balanceo pasivo |

Con 50 A de descarga el pack sube ~0,3 K en 10 min; con 100 A, ~1,3 K. Al
cortar la corriente vuelve al ambiente con $\tau_{térmica} \approx C_{th}/K \approx 50$ min.

## 3. Parámetros por defecto (celda LFP 100 Ah)

| Parámetro | Valor | Nota |
|---|---|---|
| `nominal_v` | 3.20 V | 51.2 V por pack de 16S |
| `v_min` / `v_max` | 2.50 / 3.65 V | Límites absolutos |
| `charge_target_v` | 3.45 V | CVL del pack = 55.2 V |
| `discharge_min_v` | 2.80 V | DVL del pack = 44.8 V |
| `R0 @25 °C` | 0.60 mΩ | 1.5 %/°C al enfriar |
| `R1` | 0.35 mΩ | — |
| `C1` | 150 000 F | τ ≈ 52.5 s |
| Histéresis `H` | 30 mV | ±15 mV según sentido |
| Carga máx. | 0.5 C (50 A) | 0 A por debajo de 0 °C |
| Descarga máx. | 1.0 C (100 A) | 0.3 C por debajo de 0 °C |

Las resistencias escalan inversamente con la capacidad: una celda de 280 Ah
tiene menos `R0` que una de 100 Ah (misma química).

## 4. Cómo cambiarlo

- **Otra química / otra curva**: edita `app/battery/data/lfp_ocv.csv` o apunta
  `BMS_OCV_CSV=/ruta/a/tu_curva.csv` (formato `soc,ocv_v` con `#` para comentarios).
- **Otra capacidad**: `BMS_CELL_CAPACITY_AH=280` (ajusta también C-rate).
- **Otra temperatura ambiente**: `BMS_AMBIENT_C` o `POST /api/v1/control/ambient`.
- **Semilla de dispersión**: `BMS_SEED` (misma semilla ⇒ mismo desbalance).
- **Ver el modelo activo**: `GET /api/v1/model`.
- **Comprobación rápida**: `python scripts/check_model.py`.

## 5. Comportamiento verificado

Salida real de `scripts/check_model.py` (16S / 100 Ah / 62 % SoC / 22 °C):

```
reposo inicial       V= 52.99 V  I=   0.0 A  SoC= 62.04 %  T=23.00 C  dV=  0.8 mV
descarga 1 s         V= 52.48 V  I= -50.0 A  SoC= 62.03 %  T=23.00 C  dV=  5.3 mV
descarga 10 min      V= 51.93 V  I= -50.0 A  SoC= 53.70 %  T=23.28 C  dV=  7.0 mV
reposo 30 min        V= 52.84 V  I=   0.0 A  SoC= 53.70 %  T=22.71 C  dV=  0.9 mV
carga 10 min         V= 53.90 V  I=  50.0 A  SoC= 62.04 %  T=23.05 C  dV=  6.9 mV
```

Lectura: caída óhmica inmediata de ~0,5 V a 50 A, recuperación al reposo,
desbalance entre celdas que **crece con la corriente** (7 mV a 50 A) y
temperatura que sube y baja con la carga.

## 6. Limitaciones conocidas (aún)

- Térmico de **un nodo**: no modela gradiente real dentro de la celda ni refrigeración líquida.
- Sin **envejecimiento por calendario** ni por profundidad de descarga (solo `SoH` por Ah).
- Sin **auto-descarga** ni consumo del BMS.
- Las **protecciones no actúan** todavía: los `faults` se publican, pero el contactor
  no se abre solo. Eso llega en la Fase 2.
- `C1` es un parámetro equivalente: no se corresponde con una capacidad física medible.
