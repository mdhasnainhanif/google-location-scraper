@echo off
REM Resume construction scrape in Docker (keeps existing CSV/leads).
SET "PATH=%LOCALAPPDATA%\Programs\DockerDesktop\resources\bin;C:\Program Files\Docker\Docker\resources\bin;C:\Python312;C:\Program Files\Python312;%PATH%"
SET "DOCKER=%LOCALAPPDATA%\Programs\DockerDesktop\resources\bin\docker.exe"
IF NOT EXIST "%DOCKER%" SET "DOCKER=C:\Program Files\Docker\Docker\resources\bin\docker.exe"

cd /d "%~dp0"

"%DOCKER%" info >nul 2>&1
if errorlevel 1 (
  echo Docker engine not responding. In Docker Desktop: Troubleshoot - Restart Docker Engine.
  echo Then run this script again.
  pause
  exit /b 1
)

echo Syncing progress.json from existing leads...
python construction_business_us\scripts\sync_progress_from_csv.py

echo Building image construction-business-us:local ^(first time may take several minutes^)...
"%DOCKER%" compose -f docker-compose.construction.yaml build --progress=plain
if errorlevel 1 exit /b 1

echo.
echo Starting 6 parallel workers in Docker toward 70 leads ^(resume — keeps CSV^)...
echo Logs: output\construction_business_us\scrape.worker0.log through scrape.worker5.log
echo.

"%DOCKER%" compose -f docker-compose.construction.yaml up -d --build construction-leads-0 construction-leads-1 construction-leads-2 construction-leads-3 construction-leads-4 construction-leads-5

echo Containers started. Track with:
echo   docker logs -f google-maps-scraper-construction-leads-0-1
echo Stop all:
echo   docker compose -f docker-compose.construction.yaml stop construction-leads-0 construction-leads-1 construction-leads-2 construction-leads-3 construction-leads-4 construction-leads-5
pause
