$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
Set-Location -LiteralPath $root
& .\.venv\Scripts\python.exe -m pip install torch==2.11.0+cu128 --index-url https://download.pytorch.org/whl/cu128
if ($LASTEXITCODE -ne 0) { throw 'CUDA Torch installation failed' }
& .\.venv\Scripts\python.exe -m pip install -e '.[images]' -c constraints-images.txt
if ($LASTEXITCODE -ne 0) { throw 'Diffusers installation failed' }
& .\.venv\Scripts\python.exe -c "import torch; print('Torch:',torch.__version__,'CUDA:',torch.cuda.is_available()); assert torch.cuda.is_available()"
if ($LASTEXITCODE -ne 0) { throw 'CUDA verification failed' }
& .\.venv\Scripts\python.exe scripts/download_models.py --download --image sd-turbo
if ($LASTEXITCODE -ne 0) { throw 'Image weights download failed' }
