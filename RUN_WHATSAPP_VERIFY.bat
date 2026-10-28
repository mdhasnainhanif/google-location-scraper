@echo off
cd /d "%~dp0"
echo Step 1: Link WhatsApp Web ^(scan QR once^) — skip if already linked.
echo.
set /p DOLOGIN="Run login now? (Y/N): "
if /i "%DOLOGIN%"=="Y" python construction_business_us\scripts\check_whatsapp_registered.py --login
echo.
echo Step 2: Verify all 70 numbers on WhatsApp ^(proper check^)...
python construction_business_us\scripts\check_whatsapp_registered.py --write
pause
