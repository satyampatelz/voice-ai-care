@echo off
title Voice AI Care - Setup
echo ============================================
echo  Voice AI Care Demo - Setup (run once)
echo ============================================
echo.
python --version >nul 2>&1
if errorlevel 1 (
  echo Python was NOT found on this laptop.
  echo.
  echo Please install Python 3.10 or newer from:
  echo   https://www.python.org/downloads/
  echo While installing, tick "Add Python to PATH".
  echo Then run setup.bat again.
  echo.
  pause
  exit /b 1
)
python --version
echo.
echo Python is ready. No pip installs are needed.
echo Now double-click run.bat to start the website.
echo.
pause
