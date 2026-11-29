@echo off
title OpenShorts AI - Creador de Clips
cd /d "%~dp0"
cls
color 0B
echo ================================================================
echo               OPENSHORTS AI - CREADOR DE CLIPS
echo ================================================================
echo.

:: Verificar si el servidor ya esta corriendo en el puerto 8000
netstat -ano | findstr :8000 | findstr LISTENING >nul 2>nul
if %errorlevel% equ 0 (
    echo [*] El servidor ya esta encendido en http://localhost:8000
    echo [*] Abriendo la aplicacion en tu navegador...
    start "" http://localhost:8000
    echo.
    echo Puedes dejar esta ventana o cerrarla.
    timeout /t 3 >nul
    exit /b
)

echo [*] Iniciando servidor OpenShorts...
echo [*] Se abrira automaticamente en tu navegador en http://localhost:8000
echo.
echo ================================================================
echo   Para cerrar el programa, simplemente cierra esta ventana.
echo ================================================================
echo.

:: Abrir navegador en segundo plano una vez inicie
start /b cmd /c "timeout /t 3 /nobreak >nul && start http://localhost:8000"

:: Ejecutar el servidor con el entorno virtual
".\.venv\Scripts\python.exe" -m uvicorn app:app --host 0.0.0.0 --port 8000

if %errorlevel% neq 0 (
    echo.
    echo [ERROR] Ocurrio un problema al iniciar el servidor.
    pause
)
