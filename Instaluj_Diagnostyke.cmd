@echo off
cd /d "%~dp0"
set "ENV=%LOCALAPPDATA%\ScalitreCorAI\venv"
if not exist "%ENV%\Scripts\python.exe" (
  py -3.12 -m venv "%ENV%"
  if errorlevel 1 goto error
)
"%ENV%\Scripts\python.exe" -m pip install -r "%~dp0requirements-akceleracja.txt"
if errorlevel 1 goto error
"%ENV%\Scripts\python.exe" -B "%~dp0diagnostyka\diagnostyka.py" test
if errorlevel 1 goto error
echo Instalacja i test zakonczone.
pause
exit /b 0
:error
echo Instalacja nieudana. SCAL i ROZDZIEL pozostaja dostepne.
pause
exit /b 1
