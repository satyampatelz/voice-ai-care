@echo off
title Voice AI Care
cd /d "%~dp0"
echo Checking for the latest version (auto-update)...
powershell -NoProfile -ExecutionPolicy Bypass -Command "try { Invoke-WebRequest -UseBasicParsing -Uri ('https://raw.githubusercontent.com/satyampatelz/voice-ai-care/main/laptop/app.py?x=' + [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()) -OutFile 'app_new.py' -TimeoutSec 20; if ((Get-Item 'app_new.py').Length -gt 50000) { Copy-Item 'app.py' 'app_backup.py' -Force -ErrorAction SilentlyContinue; Move-Item 'app_new.py' 'app.py' -Force; Write-Host 'Updated to the latest version.' } else { Remove-Item 'app_new.py' -Force -ErrorAction SilentlyContinue; Write-Host 'Update was incomplete - starting with the saved version.' } } catch { Write-Host 'No internet right now - starting with the saved version.' }"
echo.
echo Starting Voice AI Care...
echo Your browser will open at http://127.0.0.1:8765
echo Keep this window open while using the website.
echo Press Ctrl+C here to stop.
echo.
python app.py
if errorlevel 1 (
  echo.
  echo Something went wrong. Did you run setup.bat first?
  pause
)
