Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$RepoRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
$Python = Join-Path $RepoRoot ".venv\Scripts\python.exe"
$DistRoot = Join-Path $RepoRoot "dist"
$BundlePath = [System.IO.Path]::GetFullPath((Join-Path $DistRoot "electronicload-tool"))
$WorkPath = Join-Path $RepoRoot "build\pyinstaller-windows"
$SpecPath = Join-Path $PSScriptRoot "electronicload-tool-windows.spec"

if (-not (Test-Path -LiteralPath $Python -PathType Leaf)) {
    throw "Project Python executable not found: $Python"
}
& $Python -c "import sys, platform, struct; sys.exit(0 if sys.platform == 'win32' and platform.machine().lower() in ('amd64', 'x86_64') and struct.calcsize('P') == 8 else 1)"
if ($LASTEXITCODE -ne 0) {
    throw "Windows onedir build requires Windows x64 Python."
}
& $Python -m PyInstaller --version
if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller is required; run uv sync --all-extras --locked --link-mode=copy."
}
$TkProbe = @'
import tkinter as tk
root = tk.Tk()
root.withdraw()
root.update()
print(root.tk.call('info', 'patchlevel'))
root.destroy()
'@
$TclVersion = & $Python -c $TkProbe
if ($LASTEXITCODE -ne 0) {
    throw "The WebUI Launcher requires a working Tkinter / Tcl/Tk runtime."
}

$NoticeFiles = @("LICENSE", "THIRD_PARTY_NOTICES.txt")
$RepoPrefix = $RepoRoot.TrimEnd([System.IO.Path]::DirectorySeparatorChar) + [System.IO.Path]::DirectorySeparatorChar
if (-not $BundlePath.StartsWith($RepoPrefix, [System.StringComparison]::OrdinalIgnoreCase)) {
    throw "Bundle path must stay under the repository: $BundlePath"
}
if (Test-Path -LiteralPath $BundlePath) {
    Remove-Item -LiteralPath $BundlePath -Recurse -Force
}
& $Python -m PyInstaller --noconfirm --clean --distpath $DistRoot --workpath $WorkPath $SpecPath
if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
}
foreach ($Name in $NoticeFiles) {
    $SourceNotice = Join-Path $RepoRoot $Name
    $TargetNotice = Join-Path $BundlePath $Name
    Copy-Item -LiteralPath $SourceNotice -Destination $TargetNotice -Force
    if (-not (Test-Path -LiteralPath $TargetNotice -PathType Leaf)) {
        throw "License notice was not copied into the Windows bundle: $TargetNotice"
    }
}
# CPython's Windows Tcl data may omit the upstream Tcl distribution notice.
# Retain the original if present; otherwise use the verbatim upstream notice
# checked against Tcl 8.6.12 through 8.6.17 (identical Git blob).
# Source: https://github.com/tcltk/tcl/blob/core-8-6-15/license.terms
$TclNotice = Join-Path $BundlePath "_internal\_tcl_data\license.terms"
$TkNotice = Join-Path $BundlePath "_internal\_tk_data\license.terms"
$KnownTclVersion = $TclVersion -match '^8\.6\.(12|13|14|15|16|17)$'
$SourceTclNotice = Join-Path $PSScriptRoot "licenses\tcl-8.6.license.terms"
if (-not (Test-Path -LiteralPath $TclNotice -PathType Leaf)) {
    if (-not $KnownTclVersion) {
        throw "Missing upstream Tcl license for runtime $TclVersion; verify and supply its original notice."
    }
    Copy-Item -LiteralPath $SourceTclNotice -Destination $TclNotice -Force
}
if ($KnownTclVersion) {
    # Compare all known-version notices, including ones already present.
    # Accept only line-ending conversion by Git or the upstream distributor.
    $ExpectedNotice = (Get-Content -LiteralPath $SourceTclNotice -Raw) -replace "`r`n", "`n"
    $ActualNotice = (Get-Content -LiteralPath $TclNotice -Raw) -replace "`r`n", "`n"
    if ($ActualNotice -cne $ExpectedNotice) {
        throw "Tcl license notice differs from upstream copy."
    }
}
foreach ($Notice in @($TclNotice, $TkNotice)) {
    if (-not (Test-Path -LiteralPath $Notice -PathType Leaf) -or (Get-Item -LiteralPath $Notice).Length -eq 0) {
        throw "Missing Tcl/Tk license notice: $Notice"
    }
}
Write-Host "Windows onedir bundle: $BundlePath"
