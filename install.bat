@echo off
REM ===== COS installer (Windows) =====
REM Sets up an isolated environment and the browser COS drives.

echo.
echo   Installing COS - Custom Outreach Scraper
echo   ----------------------------------------
echo.

where python >nul 2>nul
if errorlevel 1 (
  echo   [X] Python was not found.
  echo       Install Python 3.10+ from https://www.python.org/downloads/
  echo       and tick "Add Python to PATH" during setup, then run this again.
  pause
  exit /b 1
)

echo   [1/4] Creating a private environment (.venv)...
python -m venv .venv
if errorlevel 1 ( echo   [X] Could not create the environment. & pause & exit /b 1 )

echo   [2/4] Installing components...
call .venv\Scripts\python.exe -m pip install --upgrade pip >nul
call .venv\Scripts\python.exe -m pip install -r requirements.txt
if errorlevel 1 ( echo   [X] Component install failed. & pause & exit /b 1 )

echo   [3/4] Installing the browser COS uses (Chromium)...
call .venv\Scripts\python.exe -m playwright install chromium
if errorlevel 1 ( echo   [X] Browser install failed. & pause & exit /b 1 )

echo   [4/4] Preparing folders...
if not exist credentials mkdir credentials
if not exist exports mkdir exports

echo.
echo   Done. Start COS by double-clicking start.bat
echo.
pause
