@echo off
REM Unattended overnight scrape: Pharmacies -> Police -> Volunteer
REM Double-click this file, then leave the laptop on with Docker Desktop running.
cd /d "%~dp0"
echo.
echo ============================================================
echo  OVERNIGHT PIPELINE - Pharmacies / Police / Volunteer
echo  Leave this window open. Docker Desktop must be running.
echo ============================================================
echo.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0overnight_pipeline.ps1"
echo.
echo Exit code: %ERRORLEVEL%
pause
