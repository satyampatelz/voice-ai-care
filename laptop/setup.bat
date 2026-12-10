@echo off
title Voice AI Care - Setup
echo ============================================
echo  Voice AI Care - Setup (run once)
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
python -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
if errorlevel 1 (
  echo Your Python is too old. Voice AI Care needs Python 3.10 or newer.
  python --version
  echo.
  echo Please install a newer Python from:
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
