
@echo off
title Akilli Tahta Yonetim Sistemi - Backend

cd /d "%~dp0"

echo.
echo ==========================================
echo   AKILLI TAHTA YONETIM SISTEMI
echo ==========================================
echo.

if not exist ".env" (
    copy ".env.example" ".env" >nul
    echo Yerel parola dosyasi olusturuldu.
    echo Simdi acilan dosyaya yonetici parolasini yazin.
    notepad ".env"
    echo.
    echo Parola dosyasini kaydedip kapattiktan sonra devam edin.
    pause
)

where py >nul 2>&1
if errorlevel 1 (
    echo Python bulunamadi. Python 3 yuklu olmali.
    pause
    exit /b 1
)

if not exist ".venv" (
    echo Python sanal ortami olusturuluyor...
    py -3 -m venv .venv
    if errorlevel 1 (
        echo Sanal ortam olusturulamadi.
        pause
        exit /b 1
    )
)

call ".venv\Scripts\activate.bat"

echo Paketler kontrol ediliyor...
python -m pip install --upgrade pip
python -m pip install -r requirements.txt

if errorlevel 1 (
    echo Paket kurulumu basarisiz.
    pause
    exit /b 1
)

echo.
echo API sunucusu baslatiliyor...
echo Yerel adres: http://127.0.0.1:8000
echo Durdurmak icin CTRL+C kullanin.
echo.

python -m uvicorn main:app --host 127.0.0.1 --port 8000

pause
