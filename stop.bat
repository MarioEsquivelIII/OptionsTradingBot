@echo off
REM ===================================================================
REM  OptionPilot stopper (Windows) -- double-click to shut it down.
REM ===================================================================
cd /d "%~dp0"

echo Stopping OptionPilot...
docker compose down
echo.
echo Stopped. Run start.bat to launch it again.
timeout /t 3 >nul
