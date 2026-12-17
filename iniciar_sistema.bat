@echo off
setlocal enabledelayedexpansion
title Mi Restaurante - POS

:: 1. Ir a la carpeta donde reside este script
cd /d "%~dp0"

echo =========================================================
echo       MI RESTAURANTE - SISTEMA POS v2.0
echo =========================================================
echo.

:: 2. Detectar comando de Python
set "PYTHON_CMD="
python --version >nul 2>&1
if %errorlevel% equ 0 (
    set "PYTHON_CMD=python"
) else (
    py --version >nul 2>&1
    if !errorlevel! equ 0 (
        set "PYTHON_CMD=py"
    )
)

if "%PYTHON_CMD%"=="" (
    echo [ERROR] No se detecto Python instalado en esta computadora.
    echo.
    echo Pasos para solucionarlo:
    echo 1. Descarga e instala Python desde: https://www.python.org/downloads/
    echo 2. IMPORTANTE: Durante la instalacion, marca la casilla que dice:
    echo    "[X] Add Python to PATH" (Agregar Python al PATH).
    echo 3. Luego vuelve a hacer doble clic en este archivo.
    echo.
    pause
    exit /b 1
)

:: 3. Verificar si las librerias necesarias estan instaladas
echo Verificando componentes del sistema...
%PYTHON_CMD% -c "import fastapi, uvicorn, jinja2, openpyxl, reportlab, cryptography, lxml, xades, xmlsig, requests" >nul 2>&1
if %errorlevel% neq 0 (
    echo.
    echo [AVISO] Instalando librerias necesarias por primera vez...
    echo Esto solo tardara un minuto y se realiza una sola vez.
    echo.
    %PYTHON_CMD% -m pip install --upgrade pip >nul 2>&1
    %PYTHON_CMD% -m pip install -r requirements.txt
    if !errorlevel! neq 0 (
        echo.
        echo [ERROR] No se pudieron instalar las librerias automaticamente.
        echo Por favor verifica tu conexion a internet.
        echo.
        pause
        exit /b 1
    )
    echo.
    echo [OK] Componentes instalados correctamente.
    echo.
)

:: 4. Iniciar el servidor local y abrir el navegador
echo Iniciando servidor y abriendo Mi Restaurante...
echo (Puedes minimizar esta ventana mientras uses el sistema)
echo.
%PYTHON_CMD% run.py

if %errorlevel% neq 0 (
    echo.
    echo [AVISO] El sistema se ha detenido.
    pause
)
