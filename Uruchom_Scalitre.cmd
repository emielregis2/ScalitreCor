@echo off
cd /d "%~dp0"
set PYTHONDONTWRITEBYTECODE=1
py -3.12 -c "import tkinter" >nul 2>&1
if errorlevel 1 (
  echo Wymagany Python 3.12 z Tkinter.
  pause
  exit /b 1
)
start "" pyw -3.12 "%~dp0liter_gui.py" %*
