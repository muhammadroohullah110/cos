@echo off
REM Launch COS. Opens the dashboard in your browser.
if not exist .venv\Scripts\python.exe (
  echo   COS is not installed yet. Run install.bat first.
  pause
  exit /b 1
)
call .venv\Scripts\python.exe run_cos.py
pause
