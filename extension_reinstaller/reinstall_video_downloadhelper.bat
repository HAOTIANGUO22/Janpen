@echo off
setlocal
cd /d "%~dp0"
python app.py --quick-vdh
if errorlevel 1 pause
