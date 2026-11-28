"""Configuración del simulador (variables de entorno con prefijo ``BMS_``)."""

from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="BMS_", extra="ignore")

    # --- Pack ---------------------------------------------------------------
    pack_name: str = "LFP_16S_100AH"
    cells_series: int = 16
    cell_capacity_ah: float = 100.0
    initial_soc_pct: float = 62.0
    ambient_c: float = 22.0
    seed: int = 42
    ocv_csv: str | None = None  # sustituye la curva OCV incluida

    # --- Modbus TCP ---------------------------------------------------------
    modbus_enabled: bool = True
    modbus_host: str = "0.0.0.0"
    modbus_port: int = 502
    modbus_unit_id: int = 1

    # --- Simulación ---------------------------------------------------------
    sim_dt_ms: int = 100
    sim_speed: float = 1.0

    # --- Persistencia -------------------------------------------------------
    persist: bool = False
    persist_interval_s: float = 10.0
    state_max_age_h: float = 24.0

    # --- Streaming ----------------------------------------------------------
    stream_hz: float = 2.0

    # --- API ----------------------------------------------------------------
    api_token: str | None = None
    data_dir: str = "./data"


@lru_cache
def get_settings() -> Settings:
    """Configuración global (cacheada)."""
    return Settings()
