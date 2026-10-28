@echo off
cd /d "%~dp0"
echo WhatsApp backfill: website -^> Facebook -^> Instagram (10 browsers), then phone fallback...
python construction_business_us\scripts\backfill_whatsapp.py --workers 10 --phone-fallback
pause
