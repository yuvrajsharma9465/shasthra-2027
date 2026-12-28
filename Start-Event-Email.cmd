@echo off
setlocal
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 (
  python start_demo.py --empty --email
) else (
  py -3 start_demo.py --empty --email
)
if errorlevel 1 (
  echo.
  echo Setup or server failed. Check the message above.
  pause
)
endlocal
