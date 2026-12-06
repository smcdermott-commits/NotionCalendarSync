@echo off
REM Run the sync from this repository, regardless of its folder location.
setlocal
cd /d "%~dp0"
python sync.py
if errorlevel 1 (
    echo.
    echo Sync failed. Review the error above.
    exit /b 1
)
endlocal
