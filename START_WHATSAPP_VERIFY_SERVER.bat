@echo off
REM Opens Chrome with WhatsApp Web + verify API for Illinois Docker (port 8765).
cd /d "%~dp0"

powershell -NoProfile -Command "Get-CimInstance Win32_Process -Filter \"name='python.exe'\" | Where-Object { $_.CommandLine -match 'wa_verify_server' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"

echo Starting WhatsApp browser + verify server...
set CONSTRUCTION_FAST_WA=1
start "WhatsApp Verify (project)" cmd /k "cd /d %~dp0 && set CONSTRUCTION_FAST_WA=1 && python construction_business_us\scripts\wa_verify_server.py --port 8765"

timeout /t 5 /nobreak >nul
curl -s http://127.0.0.1:8765/health
echo.
echo If you see ok above, Docker workers can verify numbers again.
pause
