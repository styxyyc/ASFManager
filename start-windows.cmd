@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Python environment not found. Follow the Windows setup in README.md first.
    pause
    exit /b 1
)
rem Always use the visible Windows platform, even after offscreen tests.
set "QT_QPA_PLATFORM=windows"
".venv\Scripts\python.exe" -m asf_controller --config "%~dp0schedules.json"
if errorlevel 1 (
    echo.
    echo Startup failed. Please copy the error above for troubleshooting.
    pause
)
