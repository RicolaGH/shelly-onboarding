@echo off
setlocal
cd /d "%~dp0"
set "ENV=%LOCALAPPDATA%\SmartHomeMaster\venv040"
if not exist "%ENV%\Scripts\python.exe" (
  py -3.12 -m venv "%ENV%" || goto :missing
)
if not exist "%ENV%\ready040" (
  "%ENV%\Scripts\python.exe" -m pip install -r requirements.txt || goto :failed
  echo ok>"%ENV%\ready040"
)
"%ENV%\Scripts\python.exe" service.py %1
if errorlevel 1 goto :failed
exit /b
:missing
echo Python 3.12 mit Python-Launcher installieren.
:failed
pause
exit /b 1
