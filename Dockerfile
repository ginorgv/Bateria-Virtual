# syntax=docker/dockerfile:1
FROM python:3.12-slim

# Puerto Modbus no privilegiado: el contenedor corre como usuario normal.
# En Railway, el TCP Proxy debe apuntar al puerto 1502.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    BMS_MODBUS_HOST=0.0.0.0 \
    BMS_MODBUS_PORT=1502 \
    BMS_PERSIST=1 \
    BMS_PERSIST_INTERVAL_S=10 \
    BMS_DATA_DIR=/data

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app

# Falla en build si la curva OCV no llegó a la imagen (p. ej. por un .dockerignore mal escrito).
RUN test -f app/battery/data/lfp_ocv.csv

RUN useradd --create-home --uid 10001 bms \
    && mkdir -p /data \
    && chown -R bms:bms /data
USER bms

EXPOSE 8000 1502

# Railway inyecta PORT; en local cae a 8000.
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
