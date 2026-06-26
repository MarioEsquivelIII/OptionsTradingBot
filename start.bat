@echo off
REM ===================================================================
REM  OptionPilot launcher (Windows) -- just double-click this file.
REM  It does everything in one go:
REM    1. starts the whole stack (builds if needed)
REM    2. shows service status
REM    3. opens the dashboard in your browser
REM    4. streams the worker log (scanner + auto-trades) live
REM  Press Ctrl+C to stop watching the log -- the app keeps running.
REM ===================================================================
cd /d "%~dp0"

echo Starting OptionPilot (the first run can take a minute to build)...
echo.
docker compose up --build -d
if errorlevel 1 (
  echo.
  echo Could not start. Is Docker Desktop running? Start it, then try again.
  echo.
  pause
  exit /b 1
)

echo.
echo === Service status ===
docker compose ps

echo.
echo OptionPilot is running:
echo    Dashboard:  http://localhost:3000
echo    API + docs: http://localhost:8000/docs
start "" http://localhost:3000

echo.
echo === Live worker activity (scanner + auto-trades) ===
echo Press Ctrl+C to stop watching. The app keeps running in the background.
echo.
docker compose logs -f worker
