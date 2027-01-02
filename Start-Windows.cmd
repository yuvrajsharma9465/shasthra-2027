@echo off
setlocal
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 (
  python start_demo.py
) else (
  py -3 start_demo.py
)
if errorlevel 1 (
  echo.
  echo Check the error above. Python 3.12 and internet are recommended for setup.
  pause
)
endlocal
