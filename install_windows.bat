@echo off
echo ===========================================
echo  Installing Android Log Collector (Windows)
echo ===========================================
echo.
echo Checking for Python...
python --version >nul 2>&1
if %errorlevel% neq 0 (
    echo [ERROR] Python is not installed or not in your PATH.
    echo.
    echo We will now open the Python download page for you in your browser.
    echo IMPORTANT: During installation, you MUST check the box that says 
    echo "Add python.exe to PATH" at the bottom of the installer!
    echo.
    echo Press any key to open the download page and exit this window...
    pause >nul
    start https://www.python.org/downloads/
    exit /b
)
echo.

echo Installing Python dependencies...
python -m pip install --upgrade pip
pip install flask
echo.
set APP_DIR=%~dp0
set SHORTCUT_PATH=%USERPROFILE%\Desktop\Log Collector.lnk
set VBS_SCRIPT="%TEMP%\CreateShortcut.vbs"

echo Set oWS = WScript.CreateObject("WScript.Shell") > %VBS_SCRIPT%
echo sLinkFile = "%SHORTCUT_PATH%" >> %VBS_SCRIPT%
echo Set oLink = oWS.CreateShortcut(sLinkFile) >> %VBS_SCRIPT%
echo oLink.TargetPath = "%APP_DIR%run.bat" >> %VBS_SCRIPT%
echo oLink.WorkingDirectory = "%APP_DIR%" >> %VBS_SCRIPT%
echo oLink.Description = "Multi-OS Device Log Collector" >> %VBS_SCRIPT%
echo oLink.Save >> %VBS_SCRIPT%

cscript //nologo %VBS_SCRIPT%
del %VBS_SCRIPT%

echo Installation Complete!
echo You can now find 'Log Collector' on your Desktop.
echo You never have to run this script or touch the terminal again!
echo ===========================================
pause
