$ErrorActionPreference = "Stop"
$projectRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
Set-Location $projectRoot

python -m PyInstaller `
  --noconfirm `
  --clean `
  --onefile `
  --windowed `
  --name ClarityPDFUploader `
  --distpath dist `
  --workpath build\pyinstaller `
  --specpath build\pyinstaller `
  --collect-all fastembed `
  --collect-all huggingface_hub `
  --collect-all tokenizers `
  --exclude-module torch `
  --exclude-module torchvision `
  --exclude-module tensorflow `
  scripts\local_pdf_uploader.py
