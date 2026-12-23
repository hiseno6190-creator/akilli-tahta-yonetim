@echo off
title Akilli Tahta Yonetim Paneli

cd /d "%~dp0"

echo.
echo AKILLI TAHTA YONETIM PANELI
echo.

where npm >nul 2>&1
if errorlevel 1 (
    echo Node.js ve npm bulunamadi.
    echo Lutfen Node.js LTS surumunu yukleyin.
    pause
    exit /b 1
)

if not exist "node_modules" (
    echo Gerekli paketler yukleniyor...
    call npm install
    if errorlevel 1 (
        echo Paket kurulumu basarisiz.
        pause
        exit /b 1
    )
)

echo.
echo Panel baslatiliyor...
echo Tarayici otomatik acilacak.
echo.

call npm run dev -- --host 127.0.0.1 --open

pause
