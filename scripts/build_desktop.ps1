[CmdletBinding()]
param()

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$python = Join-Path $repo '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    throw 'Sync the repository .venv with uv before building.'
}
& $python -E -s (Join-Path $PSScriptRoot 'release_tool.py') desktop
exit $LASTEXITCODE
