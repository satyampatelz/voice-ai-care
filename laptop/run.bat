@echo off
title Voice AI Care Demo
cd /d "%~dp0"
echo Starting Voice AI Care Demo...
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
