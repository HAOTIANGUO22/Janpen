@echo off
setlocal
cd /d "%~dp0"
set HF_ENDPOINT=https://hf-mirror.com
set HF_HUB_DISABLE_XET=1
set HTTP_PROXY=
set HTTPS_PROXY=
set ALL_PROXY=
set JANPEN_WHISPER_ENGINE=faster-whisper
if exist ".venv_cuda\Scripts\python.exe" (
    ".venv_cuda\Scripts\python.exe" subtitle_tool.py
) else (
    echo Please run install_cuda_environment.bat first.
    pause
)
