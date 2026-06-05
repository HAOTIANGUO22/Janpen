@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv_cuda\Scripts\python.exe" (
    echo Please run install_cuda_environment.bat first.
    pause
    exit /b 1
)
set HF_ENDPOINT=https://hf-mirror.com
set HF_HUB_DISABLE_XET=1
set HTTP_PROXY=
set HTTPS_PROXY=
set ALL_PROXY=
".venv_cuda\Scripts\python.exe" download_models.py --whisper-model large-v3
pause
