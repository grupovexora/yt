@echo off
cd /d "%~dp0"
docker compose up -d --build
if errorlevel 1 goto failed
start "" "http://127.0.0.1:8765"
exit /b
:failed
echo Comprueba que Docker Desktop este abierto y revisa el error anterior.
pause
