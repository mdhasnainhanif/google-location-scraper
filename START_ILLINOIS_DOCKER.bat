@echo off
REM Illinois — 50 leads, 8 Docker workers + WhatsApp verify on Windows host (port 8765).
SET "PATH=%LOCALAPPDATA%\Programs\DockerDesktop\resources\bin;C:\Program Files\Docker\Docker\resources\bin;%PATH%"
cd /d "%~dp0"

docker info >nul 2>&1
if errorlevel 1 (
  echo Start Docker Desktop first.
  pause
  exit /b 1
)

echo Stopping local Illinois Python workers ^(if any^)...
powershell -NoProfile -Command "Get-CimInstance Win32_Process -Filter \"name='python.exe'\" | Where-Object { $_.CommandLine -match 'config_illinois' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"

echo Stopping old Illinois Docker workers...
docker compose -f docker-compose.illinois.yaml stop 2>nul

echo Starting WhatsApp browser + verify server ^(project — port 8765^)...
powershell -NoProfile -Command "Get-CimInstance Win32_Process -Filter \"name='python.exe'\" | Where-Object { $_.CommandLine -match 'wa_verify_server' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"
start "WhatsApp Verify (project)" cmd /k "cd /d %~dp0 && python construction_business_us\scripts\wa_verify_server.py --port 8765"

timeout /t 3 /nobreak >nul
curl -s http://127.0.0.1:8765/health >nul 2>&1
if errorlevel 1 (
  echo WARNING: Verify server not responding yet. Wait a few seconds, then retry compose up.
)

echo Building image...
docker compose -f docker-compose.illinois.yaml build
if errorlevel 1 exit /b 1

echo Starting 10 Illinois Docker workers ^(resume CSV/progress^)...
docker compose -f docker-compose.illinois.yaml up -d

echo.
echo Output: output\construction_illinois\illinois_leads.csv
echo Logs: output\construction_illinois\scrape.worker0.log .. worker9.log
echo Stop: docker compose -f docker-compose.illinois.yaml stop
echo Also close "WhatsApp Verify (project)" when done.
pause
