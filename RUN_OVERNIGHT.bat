@echo off
REM Unattended overnight scrape for datasets listed in overnight_pipeline.ps1
REM Double-click this file, then leave the laptop on with Docker Desktop running.
SET "PATH=%LOCALAPPDATA%\Programs\DockerDesktop\resources\bin;C:\Program Files\Docker\Docker\resources\bin;C:\Python312;C:\Program Files\Python312;%LOCALAPPDATA%\Programs\Python\Python312;%PATH%"

echo.
echo ============================================================
echo  OVERNIGHT PIPELINE (configure datasets in overnight_pipeline.ps1)
echo  Leave this window open. Docker Desktop must be running.
echo ============================================================
echo.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0overnight_pipeline.ps1"
echo.
echo Exit code: %ERRORLEVEL%
pause
