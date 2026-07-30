@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title OVERNIGHT LIVE - do not close - Ctrl+C stops watch only
color 0A
echo.
echo ============================================================
echo  OVERNIGHT LIVE WATCH
echo  Overnight scrape runs in background - this only shows logs.
echo  This window NEVER stops. Auto-switches each state.
echo  Ctrl+C = stop watching only (scrape keeps going).
echo ============================================================
echo.

:loop
set "NAME="
for /f "delims=" %%i in ('docker ps --format "{{.Names}}" 2^>nul ^| findstr /i "gmaps-pharm- gmaps-police- gmaps-vol-"') do (
  if not defined NAME set "NAME=%%i"
)

if defined NAME (
  echo.
  echo [%TIME%] === FOLLOWING %NAME% ===
  echo.
  REM Do NOT redirect stderr - docker writes logs to stderr
  docker logs -f --tail 80 %NAME%
  echo.
  echo [%TIME%] %NAME% ended - switching to next state...
  if exist "gmaps-output\overnight_pipeline.log" (
    powershell -NoProfile -Command "Get-Content '.\gmaps-output\overnight_pipeline.log' -Tail 3"
  )
  ping -n 6 127.0.0.1 >nul
  goto loop
)

echo [%TIME%] Waiting for next scraper / postprocess...
if exist "gmaps-output\overnight_pipeline.log" (
  powershell -NoProfile -Command "Get-Content '.\gmaps-output\overnight_pipeline.log' -Tail 2"
)
ping -n 16 127.0.0.1 >nul
goto loop
