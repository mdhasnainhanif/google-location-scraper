@echo off
REM Double-click this file OR run from cmd/PowerShell outside Cursor.
cd /d "%~dp0"
echo Starting pending-state pharmacy scrape...
echo Keep this window open until it finishes.
echo.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scrape_pending_states.ps1"
echo.
pause
