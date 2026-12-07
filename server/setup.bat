@echo off
rem Sets up the PS3Stream server: Python environment + dependencies.
cd /d "%~dp0"
where py >nul 2>nul && (py -3 -m venv .venv) || (python -m venv .venv)
if errorlevel 1 (
  echo Python 3.10 or newer is required: https://www.python.org/downloads/
  pause
  exit /b 1
)
.venv\Scripts\python.exe -m pip install --upgrade pip
.venv\Scripts\python.exe -m pip install -r requirements.txt
if errorlevel 1 (
  echo Installation failed.
  pause
  exit /b 1
)
echo.
echo Done. Start with start_server.bat
echo The controller additionally needs the ViGEmBus driver:
echo https://github.com/nefarius/ViGEmBus/releases
pause
