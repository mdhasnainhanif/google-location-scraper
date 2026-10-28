@echo off
REM Construction leads only — stops booking stack first, then starts/resumes construction scrape.
cd /d "%~dp0"

call STOP_BOOKING_SCRAPER.bat nopause
if errorlevel 1 echo Warning: could not stop all booking containers.

SET "PATH=C:\Python312;C:\Program Files\Python312;%LOCALAPPDATA%\Programs\Python\Python312;%PATH%"

echo.
echo Syncing progress from CSV...
python construction_business_us\scripts\sync_progress_from_csv.py

echo Starting construction scraper (local Python — use START_CONSTRUCTION_DOCKER.bat when Docker works)...
start "Construction Leads Scraper" cmd /k "cd /d %~dp0 && python -m construction_business_us"

echo.
echo Construction window opened. Logs: output\construction_business_us\scrape.log
pause
