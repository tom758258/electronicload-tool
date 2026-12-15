[CmdletBinding()]
param([string]$OutputRoot = '.tmp_tests\release_acceptance',
      [ValidateSet('Auto','Full')][string]$TestMode = 'Auto')

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$python = Join-Path $repo '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    throw 'Sync the repository .venv with uv before acceptance.'
}
& $python -E -s (Join-Path $PSScriptRoot 'release_tool.py') acceptance --output-root $OutputRoot --test-mode $TestMode
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
