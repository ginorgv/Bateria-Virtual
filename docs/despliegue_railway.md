# Despliegue en Railway (y consumo por IP)

## 1. Qué se publica

Un único servicio Docker con dos puertos:

| Puerto | Uso | Exposición |
|---|---|---|
| `$PORT` (p. ej. 8000) | FastAPI + dashboard | Dominio HTTPS de Railway |
| `1502` | Modbus TCP | **TCP Proxy** de Railway |

El contenedor escucha Modbus en `0.0.0.0:1502` (no privilegiado, porque corre
como usuario `bms`, no root).

## 2. Pasos

1. **Repositorio**: sube el proyecto a GitHub. Railway detecta el `Dockerfile`
   y aplica `railway.toml` (healthcheck `/health`, reinicio `ON_FAILURE`).
2. **Variables** (opcionales, el `Dockerfile` ya define las de red):

   | Variable | Valor | Nota |
   |---|---|---|
   | `BMS_API_TOKEN` | cadena larga | protege los `POST` |
   | `BMS_SIM_SPEED` | `1.0` | 1.0 = tiempo real |
   | `BMS_INITIAL_SOC_PCT` | `62` | SoC de arranque |
   | `BMS_DATA_DIR` | `/data` | solo si montas volumen |

3. **Dominio HTTP**: *Settings → Networking → Generate Domain*.
4. **TCP Proxy**: *Settings → Networking → TCP Proxy*, puerto destino **1502**.
   Railway devuelve algo como `containers-us-west-x.railway.app:12345` o
   `xxx.proxy.rlwy.net:12345`. Ese par **host:puerto es lo que consume tu app**.
5. **Verificación** desde tu equipo:

   ```powershell
   .\.venv\Scripts\python scripts\smoke_modbus.py <host> <puerto>
   ```

   Debe imprimir las 16 celdas, escribir el setpoint de −50 A y ver la corriente
   reflejada en la siguiente lectura.

## 3. Consumo por IP: lo importante

Tu app se conecta a `tcp://<host>:<puerto>`. Hay tres escenarios:

### 3.1 La app acepta un nombre de host (lo normal)
Usa directamente el host del TCP Proxy. Funciona siempre.

### 3.2 La app exige una **IPv4 literal** (campo tipo “IP del BMS”)
El host del proxy se resuelve a una IPv4 (`nslookup <host>`), **pero Railway no
garantiza que esa IP sea fija**: el tráfico de entrada pasa por balanceadores
compartidos y la IP puede cambiar tras un redeploy o una migración. Si la app
guarda la IP, dejará de conectar en algún momento.

Opciones reales:

| Opción | IP fija | Latencia | Coste | Comentario |
|---|---|---|---|---|
| TCP Proxy de Railway + IP resuelta | ❌ | Baja | Incluido | Solo para demos/pruebas |
| **VPS con IP estática** (Hetzner, DigitalOcean, Contabo, Oracle Free) ejecutando este mismo `Dockerfile` | ✅ | Mínima | Desde ~4 €/mes (o gratis en Oracle) | **Recomendado si la app pide IP** |
| VPS como relé (`socat`, `frp`, WireGuard) → Railway | ✅ | +30–120 ms | VPS + Railway | Mantiene el simulador en Railway y una IP estable en el VPS |
| Cloudflare Spectrum | ✅ | Baja | De pago | Cloudflare Tunnel **no** sirve para TCP arbitrario en plan gratuito |

> Regla práctica: si el consumidor es **tu app** y admite hostname o permite
> editar la IP, Railway vale. Si es un **equipo industrial** o la app solo
> acepta IPv4 fija, despliega en VPS (misma imagen, sin cambios de código).

### 3.3 Todo en LAN (hardware real)
IP local del equipo + puerto 502. Es el escenario con menor latencia y el único
recomendable para lazos de control cerrados con inversores.

## 4. Seguridad

- **Modbus TCP no tiene autenticación**: cualquiera con host y puerto puede leer
  y escribir los registros de control. Mantén el TCP Proxy solo durante las
  pruebas, o protégelo con VPN/túnel.
- La API HTTP sí admite token (`BMS_API_TOKEN` + cabecera `X-API-Token`).
- No expongas el dashboard públicamente si no quieres que se vea la telemetría;
  puede ir detrás de autenticación en Railway o en un dominio privado.

## 5. Operación

- **Escritura efímera**: el contenedor se recrea en cada deploy. Todo lo que deba
  persistir va a un volumen montado en `/data`.
- **Reloj**: el motor usa `time.monotonic()` para el `dt`; no depende del reloj
  del contenedor.
- **Escalado**: no escales a más de 1 réplica. Cada réplica tendría su propia
  batería simulada y el estado dejaría de ser coherente.
- **Registro**: los logs van a stdout (visibles en Railway → *Deployments → Logs*).

## 6. Pruebas de aceptación en Railway

1. `GET https://<dominio>/health` → `{"status":"ok", ...}`.
2. `GET https://<dominio>/api/v1/state` → 16 celdas y SoC coherente.
3. `scripts/smoke_modbus.py <proxy-host> <proxy-port>` → lectura + escritura OK.
4. `POST /api/v1/control/current` con `-40` → en Modbus, `0x0021` ≈ −400 cuentas.
5. Reinicio del servicio → el contenedor vuelve a arrancar con SoC inicial
   (aún sin persistencia de estado; Fase 6).

## 7. Problemas conocidos

| Síntoma | Causa | Solución |
|---|---|---|
| `FileNotFoundError: /app/app/battery/data/lfp_ocv.csv` al arrancar | `.dockerignore` con un patrón `data` sin anclar excluía `app/battery/data` del contexto de build | Patrón anclado `/data` (ya corregido). El `Dockerfile` ahora falla en build si falta el CSV |
| El servicio arranca pero sin curva propia | Despliegue antiguo | Revisa que el build use el commit que incluye `app/battery/data/lfp_ocv.csv` |
| Modbus no conecta desde fuera | Falta el TCP Proxy o apunta al puerto equivocado | TCP Proxy → puerto destino **1502** |
| SoC vuelve a 62 % tras cada deploy | Sin volumen montado | Monta un volumen en `/data` y mantén `BMS_PERSIST=1` |
