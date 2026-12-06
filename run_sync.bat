@echo off
setlocal
cd /d "%~dp0"

python sync.py
if errorlevel 1 (
    echo.
    echo Sync failed. Check the error message above.
    exit /b 1
)
