@echo off
setlocal EnableExtensions
title BMS Virtual - servidor local
cd /d "%~dp0"

set "VENV_PY=%~dp0.venv\Scripts\python.exe"

rem ---------------------------------------------------------------------------
rem  Inicia el BMS virtual en local (Windows).
rem  - Crea .venv e instala dependencias la primera vez.
rem  - Dashboard:  http://localhost:8000/
rem  - API docs:   http://localhost:8000/docs
rem  - Modbus TCP: tcp://IP-DEL-EQUIPO:502
rem
rem  Variables opcionales antes de ejecutar:
rem    set PORT=8010                (puerto HTTP)
rem    set BMS_MODBUS_PORT=1502     (si el 502 te da problemas)
rem    set BMS_NO_BROWSER=1         (no abrir el navegador)
rem    set BMS_PERSIST=0            (no guardar SoC entre reinicios)
rem ---------------------------------------------------------------------------

if not exist "%VENV_PY%" (
  echo [1/3] Creando entorno virtual .venv ...
  where py >nul 2>nul
  if not errorlevel 1 (
    py -3 -m venv .venv
  ) else (
    where python >nul 2>nul
    if errorlevel 1 (
      echo.
      echo ERROR: Python no esta instalado o no esta en el PATH.
      echo Instala Python 3.11+ desde https://www.python.org/downloads/
      echo y marca la casilla "Add python.exe to PATH".
      pause
      exit /b 1
    )
    python -m venv .venv
  )
  if errorlevel 1 (
    echo ERROR: no se pudo crear el entorno virtual.
    pause
    exit /b 1
  )
)

echo [2/3] Comprobando dependencias ...
"%VENV_PY%" -m pip install --quiet --disable-pip-version-check -r requirements-dev.txt
if errorlevel 1 (
  echo ERROR: fallo instalando dependencias.
  pause
  exit /b 1
)

if not defined PORT set "PORT=8000"
if not defined BMS_MODBUS_HOST set "BMS_MODBUS_HOST=0.0.0.0"
if not defined BMS_MODBUS_PORT set "BMS_MODBUS_PORT=502"
if not defined BMS_PERSIST set "BMS_PERSIST=1"
if not defined BMS_PERSIST_INTERVAL_S set "BMS_PERSIST_INTERVAL_S=10"
if not defined BMS_DATA_DIR set "BMS_DATA_DIR=%~dp0data"

echo [3/3] Arrancando BMS virtual ...
echo.
echo   Dashboard : http://localhost:%PORT%/
echo   API docs  : http://localhost:%PORT%/docs
echo   Health    : http://localhost:%PORT%/health
echo   Modbus TCP: tcp://IP-DEL-EQUIPO:%BMS_MODBUS_PORT%
echo.
echo   Pulsa Ctrl+C o cierra esta ventana para parar.
echo.

if not defined BMS_NO_BROWSER (
  start "" cmd /c "timeout /t 4 >nul && start "" http://localhost:%PORT%/"
)

"%VENV_PY%" -m uvicorn app.main:app --host 0.0.0.0 --port %PORT%

echo.
echo Servidor detenido.
pause
