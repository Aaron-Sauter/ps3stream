@echo off
rem Richtet den PS3Stream-Server ein: Python-Umgebung + Abhaengigkeiten.
cd /d "%~dp0"
where py >nul 2>nul && (py -3 -m venv .venv) || (python -m venv .venv)
if errorlevel 1 (
  echo Python 3.10 oder neuer wird benoetigt: https://www.python.org/downloads/
  pause
  exit /b 1
)
.venv\Scripts\python.exe -m pip install --upgrade pip
.venv\Scripts\python.exe -m pip install -r requirements.txt
if errorlevel 1 (
  echo Installation fehlgeschlagen.
  pause
  exit /b 1
)
echo.
echo Fertig. Starten mit start_server.bat
echo Fuer den Controller wird zusaetzlich der ViGEmBus-Treiber benoetigt:
echo https://github.com/nefarius/ViGEmBus/releases
pause
