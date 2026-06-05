@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv_cuda\Scripts\python.exe" (
    echo Please run install_cuda_environment.bat first.
    pause
    exit /b 1
)
".venv_cuda\Scripts\python.exe" -c "import torch; print('torch:', torch.__version__); print('cuda_available:', torch.cuda.is_available()); print('cuda:', torch.version.cuda); print('gpu:', torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'N/A')"
pause
