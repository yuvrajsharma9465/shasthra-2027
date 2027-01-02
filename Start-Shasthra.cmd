@echo off
setlocal
cd /d "%~dp0"
".venv-demo\Scripts\python.exe" start_shasthra.py
if errorlevel 1 pause
