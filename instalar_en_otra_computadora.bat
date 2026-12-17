@echo off
title Mi Restaurante - Configuracion en Nueva PC
cd /d "%~dp0"

echo =========================================================
echo     MI RESTAURANTE - CONFIGURACION EN NUEVA PC
echo =========================================================
echo.
echo [Paso 1/2] Verificando Python...
python --version >nul 2>&1
if %errorlevel% neq 0 (
    echo.
    echo [ALERTA] No se encontro Python en este equipo.
    echo Por favor descarga Python desde: https://www.python.org/downloads/
    echo Recuerda marcar la casilla "[X] Add Python to PATH" al instalarlo.
    echo.
    pause
    exit /b 1
)

echo [OK] Python detectado correctamente.
echo.
echo [Paso 2/2] Instalando librerias del sistema (FastAPI, Uvicorn, Excel, etc.)...
python -m pip install --upgrade pip >nul 2>&1
python -m pip install -r requirements.txt

if %errorlevel% neq 0 (
    echo.
    echo [ERROR] Hubo un problema al descargar las librerias.
    echo Verifica que tu conexion a internet este activa.
    echo.
    pause
    exit /b 1
)

echo.
echo =========================================================
echo  [LISTO] Instalacion completada con exito.
echo  Ya puedes abrir el sistema con: iniciar_sistema.bat
echo =========================================================
echo.
pause
