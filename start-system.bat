@echo off
title Akilli Tahta Yonetim Sistemi

cd /d "%~dp0"

echo.
echo ==========================================
echo   AKILLI TAHTA YONETIM SISTEMI
echo ==========================================
echo.

echo Backend sunucusu baslatiliyor...
start "Akilli Tahta API" "%ComSpec%" /k "cd /d ""%~dp0backend"" && start.bat"

timeout /t 3 /nobreak >nul

echo Yonetim paneli baslatiliyor...
call "%~dp0start-panel.bat"

pause
