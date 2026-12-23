@echo off
title Akilli Tahta Yonetim Sistemi

cd /d "%~dp0"

echo Masaustune kisayol hazirlaniyor...

powershell -NoProfile -ExecutionPolicy Bypass -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Desktop')+'\Akilli Tahta Yonetim Sistemi.lnk'); $s.TargetPath='%~dp0start-system.bat'; $s.WorkingDirectory='%~dp0'; $s.Save()"

echo.
echo Backend baslatiliyor...
start "Akilli Tahta API" "%ComSpec%" /k "cd /d ""%~dp0backend"" && start.bat"

timeout /t 5 /nobreak >nul

echo Yonetim paneli baslatiliyor...
call "%~dp0start-panel.bat"

pause
