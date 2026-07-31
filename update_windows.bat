@echo off
echo ===========================================
echo  Updating Android Log Collector (Windows)
echo ===========================================
echo.

cd /d "%~dp0"
git pull

echo.
echo ===========================================
echo Update Complete!
echo You can now close this window and launch the app normally.
echo ===========================================
pause
