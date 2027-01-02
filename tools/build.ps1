$ErrorActionPreference='Stop'
Set-Location -LiteralPath (Split-Path $PSScriptRoot)
$python = '.venv\Scripts\python.exe'
& $python -m PyInstaller --clean --noconfirm --onedir --name Argoptes --icon assets/argoptes.ico --add-data 'assets:assets' --collect-data jsonschema_specifications --collect-all av --collect-all pillow_heif --copy-metadata mcp src/app.py
if ($LASTEXITCODE) { throw 'Build failed' }
