@echo off
setlocal
cd /d "%~dp0"

echo ========================================================
echo   CREANDO ACCESO DIRECTO EN EL ESCRITORIO
echo ========================================================
echo.

set "SCRIPT_DIR=%~dp0"
set "TARGET_VBS=%SCRIPT_DIR%iniciar_silencioso.vbs"
for /f "usebackq delims=" %%D in (`powershell -NoProfile -Command "[Environment]::GetFolderPath('Desktop')"`) do set "DESKTOP_DIR=%%D"
if "%DESKTOP_DIR%"=="" set "DESKTOP_DIR=%USERPROFILE%\Desktop"
set "SHORTCUT_PATH=%DESKTOP_DIR%\Mi Restaurante POS.lnk"

:: Crear acceso directo mediante PowerShell
powershell -NoProfile -Command "$ws = New-Object -ComObject WScript.Shell; $s = $ws.CreateShortcut('%SHORTCUT_PATH%'); $s.TargetPath = 'wscript.exe'; $s.Arguments = '\"%TARGET_VBS%\"'; $s.WorkingDirectory = '%SCRIPT_DIR%'; $s.Description = 'Sistema POS Mi Restaurante'; $s.IconLocation = 'shell32.dll,283'; $s.Save()"

if exist "%SHORTCUT_PATH%" (
    echo [EXITO] Se ha creado el acceso directo "Mi Restaurante POS" en tu Escritorio.
    echo Ahora puedes abrir el sistema haciendo doble clic directamente desde tu Escritorio.
) else (
    echo [ERROR] No se pudo crear el acceso directo automaticamente.
)

echo.
pause
