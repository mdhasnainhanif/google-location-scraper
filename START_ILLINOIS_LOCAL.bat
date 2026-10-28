@echo off
REM Illinois construction leads — 50 verified WhatsApp, 8 local workers (WhatsApp Web profile on Windows).
cd /d "%~dp0"

echo Building Illinois county list...
python construction_business_us\scripts\build_illinois_counties.py
if errorlevel 1 exit /b 1

if not exist "output\construction_illinois\illinois_leads.csv" (
  echo Fresh run — no existing Illinois CSV.
) else (
  echo Resuming toward 50 leads ^(keeps CSV^). Delete output\construction_illinois to start over.
)

echo.
echo Starting 8 workers — output: output\construction_illinois\illinois_leads.csv
echo Logs: output\construction_illinois\scrape.worker0.log .. scrape.worker7.log
echo WhatsApp must stay linked ^(wa_check_browser_profile^).
echo.

start "IL worker 0" cmd /c "cd /d %~dp0 && python -m construction_business_us --config construction_business_us/config_illinois.yaml --worker-id 0 --workers 8"
start "IL worker 1" cmd /c "cd /d %~dp0 && python -m construction_business_us --config construction_business_us/config_illinois.yaml --worker-id 1 --workers 8"
start "IL worker 2" cmd /c "cd /d %~dp0 && python -m construction_business_us --config construction_business_us/config_illinois.yaml --worker-id 2 --workers 8"
start "IL worker 3" cmd /c "cd /d %~dp0 && python -m construction_business_us --config construction_business_us/config_illinois.yaml --worker-id 3 --workers 8"
start "IL worker 4" cmd /c "cd /d %~dp0 && python -m construction_business_us --config construction_business_us/config_illinois.yaml --worker-id 4 --workers 8"
start "IL worker 5" cmd /c "cd /d %~dp0 && python -m construction_business_us --config construction_business_us/config_illinois.yaml --worker-id 5 --workers 8"
start "IL worker 6" cmd /c "cd /d %~dp0 && python -m construction_business_us --config construction_business_us/config_illinois.yaml --worker-id 6 --workers 8"
start "IL worker 7" cmd /c "cd /d %~dp0 && python -m construction_business_us --config construction_business_us/config_illinois.yaml --worker-id 7 --workers 8"

echo 8 worker windows started.
pause
