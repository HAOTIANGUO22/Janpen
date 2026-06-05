@echo off
setlocal
cd /d "%~dp0"

set TORCH_CU128_URL=https://mirrors.aliyun.com/pytorch-wheels/cu128/torch-2.9.1%%2Bcu128-cp313-cp313-win_amd64.whl

if exist ".venv_cuda\Scripts\python.exe" (
    findstr /c:"version = 3.13" ".venv_cuda\pyvenv.cfg" >nul 2>nul
    if errorlevel 1 (
        echo Existing .venv_cuda is not Python 3.13, recreating with Python 3.13...
        rmdir /s /q ".venv_cuda"
    )
)
if exist ".venv_cuda\Scripts\python.exe" (
    ".venv_cuda\Scripts\python.exe" -c "import torch, sys; raise SystemExit(0 if '+cu128' in torch.__version__ and torch.cuda.is_available() else 1)" >nul 2>nul
    if errorlevel 1 (
        echo Existing .venv_cuda does not have CUDA torch, reinstalling torch...
    )
)
if not exist ".venv_cuda\Scripts\python.exe" (
    py -3.13 -m venv .venv_cuda
)
".venv_cuda\Scripts\python.exe" -m pip install --upgrade pip -i https://pypi.tuna.tsinghua.edu.cn/simple --trusted-host pypi.tuna.tsinghua.edu.cn
".venv_cuda\Scripts\python.exe" -m pip uninstall -y torch torchvision torchaudio
".venv_cuda\Scripts\python.exe" -m pip install --only-binary=:all: "%TORCH_CU128_URL%" -i https://pypi.tuna.tsinghua.edu.cn/simple --trusted-host mirrors.aliyun.com --trusted-host pypi.tuna.tsinghua.edu.cn
".venv_cuda\Scripts\python.exe" -m pip install --retries 10 --timeout 120 --only-binary=:all: -i https://mirrors.aliyun.com/pypi/simple --trusted-host mirrors.aliyun.com -r requirements_cuda.txt
".venv_cuda\Scripts\python.exe" -c "import sys, torch; print('python:', sys.version); print('torch:', torch.__version__); print('cuda_available:', torch.cuda.is_available()); print('cuda:', torch.version.cuda); print('gpu:', torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'N/A')"
pause
