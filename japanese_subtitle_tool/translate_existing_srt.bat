@echo off
setlocal
cd /d "%~dp0"
set HF_ENDPOINT=https://hf-mirror.com
set HF_HUB_DISABLE_XET=1
set HTTP_PROXY=
set HTTPS_PROXY=
set ALL_PROXY=
if not exist ".venv_cuda\Scripts\python.exe" (
    echo Please run install_cuda_environment.bat first.
    pause
    exit /b 1
)
set /p SRT_PATH=Drag or paste Japanese .ja.srt path:
set SRT_PATH=%SRT_PATH:"=%
set /p OUT_DIR=Output folder, empty for same folder:
set OUT_DIR=%OUT_DIR:"=%
".venv_cuda\Scripts\python.exe" subtitle_tool.py --srt "%SRT_PATH%" --output "%OUT_DIR%" --device cuda --batch-size 4
pause
