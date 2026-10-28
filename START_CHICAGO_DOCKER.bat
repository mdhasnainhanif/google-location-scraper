@echo off
REM Chicago IL construction leads — 50 verified WhatsApp (8 workers). Texas output untouched.
SET "PATH=%LOCALAPPDATA%\Programs\DockerDesktop\resources\bin;C:\Program Files\Docker\Docker\resources\bin;%PATH%"
cd /d "%~dp0"

docker info >nul 2>&1
if errorlevel 1 (
  echo Start Docker Desktop first.
  pause
  exit /b 1
)

echo Building image and starting 8 Chicago workers toward 50 leads...
echo Output: output\construction_chicago_il\chicago_leads.csv
echo.

docker compose -f docker-compose.chicago.yaml build
docker compose -f docker-compose.chicago.yaml up -d chicago-leads-0 chicago-leads-1 chicago-leads-2 chicago-leads-3 chicago-leads-4 chicago-leads-5 chicago-leads-6 chicago-leads-7

echo.
echo Logs: output\construction_chicago_il\scrape.log and scrape.workerN.log
echo Stop: docker compose -f docker-compose.chicago.yaml stop
pause
