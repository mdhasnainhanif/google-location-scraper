@echo off
REM Illinois — check Phone + WhatsApp columns on WhatsApp Web (103+ leads, ~105 unique numbers).
cd /d "%~dp0"

echo.
echo Step 1: Start verify server and link WhatsApp Web (QR once if needed).
echo Close the server window when the batch check finishes if you want.
start "WhatsApp Verify" cmd /k "cd /d %~dp0 && python construction_business_us\scripts\wa_verify_server.py --port 8765"

echo Waiting 15s for server...
timeout /t 15 /nobreak >nul

echo.
echo Step 2: Batch check Illinois numbers...
set CONSTRUCTION_FAST_WA=1
python construction_business_us\scripts\batch_illinois_whatsapp_check.py

echo.
echo Done. See output\construction_illinois\whatsapp_registered_check.csv
pause
