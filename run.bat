@echo off
title Log Collector Server
cd /d "%~dp0"
python --version >nul 2>&1
if %errorlevel% neq 0 (
    echo Python could not be found. Please install Python.
    pause
    exit /b
)
echo Starting the Log Collector Web Server...
echo Keep this window open. Press Ctrl+C or close this window to stop.
echo.
start "" cmd /c "timeout /t 2 /nobreak >nul && start http://127.0.0.1:8085"
python server.py
pause
