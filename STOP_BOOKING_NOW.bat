@echo off
SETLOCAL EnableDelayedExpansion
SET "PATH=%LOCALAPPDATA%\Programs\DockerDesktop\resources\bin;C:\Program Files\Docker\Docker\resources\bin;%PATH%"
SET "DOCKER=%LOCALAPPDATA%\Programs\DockerDesktop\resources\bin\docker.exe"
IF NOT EXIST "%DOCKER%" SET "DOCKER=C:\Program Files\Docker\Docker\resources\bin\docker.exe"

echo ========================================
echo  STOPPING BOOKING / google-map-scr NOW
echo ========================================
echo.

"%DOCKER%" compose -p google-map-scr down --remove-orphans 2>nul
"%DOCKER%" compose -p google-map-scr stop 2>nul

for /f "tokens=*" %%i in ('"%DOCKER%" ps -q --filter "name=google-map-scr" 2^>nul') do (
  echo kill %%i
  "%DOCKER%" kill %%i 2>nul
  "%DOCKER%" stop -t 5 %%i 2>nul
)

for /f "tokens=*" %%i in ('"%DOCKER%" ps -q --filter "ancestor=scrapper-w" 2^>nul') do (
  echo kill worker %%i
  "%DOCKER%" kill %%i 2>nul
)

REM Known IDs from your Docker Desktop (short IDs)
for %%i in (fcdcc20a798f 995fbdc3923b 4a5d905e278f 7b38b9ca1d5f) do (
  "%DOCKER%" kill %%i 2>nul
  "%DOCKER%" stop -t 3 %%i 2>nul
)

echo.
echo Still running:
"%DOCKER%" ps --filter "name=google-map-scr" --format "{{.Names}} {{.Status}}"
echo.
echo If anything still shows, click STOP on google-map-scr in Docker Desktop.
pause
