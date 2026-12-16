@echo off
REM Starts the Volleyball Tracer helper app. First run sets everything up.
cd /d "%~dp0"
if not exist .venv (
  echo Setting up for the first time, this takes a few minutes...
  py -3 -m venv .venv || python -m venv .venv
  call .venv\Scripts\activate.bat
  python -m pip install --upgrade pip
  pip install -r requirements.txt
) else (
  call .venv\Scripts\activate.bat
)
echo %* | find "--model" >nul && (python -c "import ultralytics" 2>nul || pip install ultralytics)
python -m vbtracer.server %*
pause
