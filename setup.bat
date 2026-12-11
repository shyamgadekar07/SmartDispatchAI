@echo off
cd /d "%~dp0"
py -3.10 -m venv .venv || python -m venv .venv
if errorlevel 1 goto fail
.venv\Scripts\python.exe -m pip install -r requirements.txt
if errorlevel 1 goto fail
echo Setup complete. Run start.bat.
pause
exit /b 0
:fail
echo Setup failed. Check Python and internet access.
pause
exit /b 1
