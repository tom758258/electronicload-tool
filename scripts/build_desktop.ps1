param([string]$SourceRoot)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$RepoRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
if ([string]::IsNullOrWhiteSpace($SourceRoot)) { $SourceRoot = $RepoRoot }
$SourceRoot = (Resolve-Path -LiteralPath $SourceRoot).Path
$RepoPrefix = $RepoRoot.TrimEnd([System.IO.Path]::DirectorySeparatorChar) + [System.IO.Path]::DirectorySeparatorChar
if (-not ($SourceRoot.Equals($RepoRoot, [System.StringComparison]::OrdinalIgnoreCase) -or $SourceRoot.StartsWith($RepoPrefix, [System.StringComparison]::OrdinalIgnoreCase))) {
    throw "SourceRoot must stay under the repository."
}
$DesktopRoot = Join-Path $SourceRoot "desktop"
$DesktopDist = [System.IO.Path]::GetFullPath((Join-Path $SourceRoot "dist\desktop"))
$DesktopDirectory = Join-Path $DesktopDist "win-unpacked"

& powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot "build_windows_bundle.ps1") -SourceRoot $SourceRoot
if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
}

if (-not $DesktopDist.StartsWith($RepoPrefix, [System.StringComparison]::OrdinalIgnoreCase)) {
    throw "Desktop build path must stay under the repository: $DesktopDist"
}
if (Test-Path -LiteralPath $DesktopDist) {
    if ((Get-Item -LiteralPath $DesktopDist -Force).Attributes -band [IO.FileAttributes]::ReparsePoint) {
        throw "Desktop output must not be a linked directory."
    }
    Remove-Item -LiteralPath $DesktopDist -Recurse -Force
}
$Npm = (Get-Command "npm.cmd" -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source
Push-Location $DesktopRoot
try {
    Write-Host "Release build stage: desktop-npm-ci"
    & $Npm ci
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    Write-Host "Release build stage: desktop-npm-check"
    & $Npm run check
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    Write-Host "Release build stage: desktop-electron"
    & $Npm run dist:win
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} finally {
    Pop-Location
}

Write-Host "Release build stage: desktop-assets"
$Python = Join-Path $RepoRoot ".venv\Scripts\python.exe"
& $Python -E -s (Join-Path $PSScriptRoot "release_tool.py") assemble-runtime --build-mode desktop --source-root $SourceRoot
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Write-Host "Desktop directory validated: $DesktopDirectory"
