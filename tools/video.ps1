param([Parameter(Mandatory=$true)][string]$Path, [int]$Limit=12, [double]$Hz=4)
$ErrorActionPreference='Stop'
if (!$env:ARGOPTES_MEDIA) { $env:ARGOPTES_MEDIA = Join-Path $HOME 'Videos' }
$root=Join-Path $env:ARGOPTES_MEDIA 'Argoptes'
[IO.Directory]::CreateDirectory($root) | Out-Null
$env:TEMP=$env:TMP=$root
$env:PYTHONDONTWRITEBYTECODE='1'
$OutputEncoding=[Text.UTF8Encoding]::new($false)
$repo=Split-Path $PSScriptRoot
@{path=(Get-Item -LiteralPath $Path).FullName; limit=$Limit; hz=$Hz} | ConvertTo-Json -Compress | & "$repo\.venv\Scripts\python.exe" "$repo\src\eyes_cli.py" video -
if ($LASTEXITCODE) { throw 'Video extraction failed' }
