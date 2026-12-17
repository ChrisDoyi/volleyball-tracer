@echo off
REM Starts the Volleyball Tracer helper app (double-click). First run sets everything up.
REM Uses the volleyball AI model by default; extra options are passed through.
cd /d "%~dp0"
(
  powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\start_windows.ps1" %*
  if /i "%~1"=="--dry-run" exit /b
  pause
  exit /b
)
