@echo off
title Log Collector Server
python --version >nul 2>&1
if %errorlevel% neq 0 (
    echo Python could not be found. Please install Python.
    pause
    exit /b
)
start http://127.0.0.1:8085
echo Web interface opening in browser...
echo Keep this window open. Close it to stop the server.
cd /d "%~dp0"
python server.py
pause
