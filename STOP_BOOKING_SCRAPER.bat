@echo off
REM Stop booking/spa google-map-scr stack (workers + api + db). Keeps construction container if running.
SET "PATH=%LOCALAPPDATA%\Programs\DockerDesktop\resources\bin;C:\Program Files\Docker\Docker\resources\bin;%PATH%"
SET "DOCKER=%LOCALAPPDATA%\Programs\DockerDesktop\resources\bin\docker.exe"
IF NOT EXIST "%DOCKER%" SET "DOCKER=C:\Program Files\Docker\Docker\resources\bin\docker.exe"

echo Stopping google-map-scr (booking/spa workers)...
echo.

"%DOCKER%" compose -p google-map-scr down 2>nul
"%DOCKER%" compose -p google-map-scr stop 2>nul

for /f "tokens=*" %%i in ('"%DOCKER%" ps -q --filter "name=google-map-scr" 2^>nul') do (
  echo Stopping container %%i
  "%DOCKER%" stop %%i
)

REM Fallback names from Docker Desktop UI
for %%n in (
  google-map-scr-worker-1-1
  google-map-scr-worker-2-1
  google-map-scr-api-1-1
  google-map-scr-db-1-1
) do "%DOCKER%" stop %%n 2>nul

echo.
echo Remaining containers:
"%DOCKER%" ps --format "table {{.Names}}\t{{.Status}}\t{{.Image}}"
echo.
echo Done. Run START_CONSTRUCTION_ONLY.bat to run construction only.
if /i not "%1"=="nopause" pause
