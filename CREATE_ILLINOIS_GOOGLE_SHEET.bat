@echo off
REM Builds Illinois leads file and opens a new Google Sheet to import into.
cd /d "%~dp0"

python construction_business_us\scripts\build_illinois_google_sheet.py
if errorlevel 1 exit /b 1

echo.
echo Opening new Google Sheet in browser...
echo Then: File ^> Import ^> Upload ^> pick:
echo   Desktop\Illinois_Construction_Leads_50.xlsx
echo   OR output\construction_illinois\Illinois_Construction_Leads_Google_Sheet.xlsx
echo.

start "" "https://docs.google.com/spreadsheets/create"
start "" "%USERPROFILE%\Desktop"

pause
