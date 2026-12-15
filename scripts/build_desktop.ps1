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
$SharedBundle = Join-Path $SourceRoot "dist\electronicload-tool"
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

Write-Host "Release build stage: desktop-layout"
if (-not (Test-Path -LiteralPath $DesktopDirectory -PathType Container)) {
    throw "Electron directory build did not produce: $DesktopDirectory"
}
foreach ($entry in Get-ChildItem -LiteralPath $SharedBundle -Force) {
    Copy-Item -LiteralPath $entry.FullName -Destination $DesktopDirectory -Recurse -Force
}
foreach ($name in @("Electronic Load Tool.exe", "electronicload-tool.exe", "electronicload-tool-webui-launcher.exe", "electronicload-tool-webui-host.exe", "resources\app.asar")) {
    if (-not (Test-Path -LiteralPath (Join-Path $DesktopDirectory $name) -PathType Leaf)) {
        throw "Desktop directory is missing required file: $name"
    }
}
$InternalRoot = Join-Path $DesktopDirectory "_internal"
$InternalDirectories = @(Get-ChildItem -LiteralPath $DesktopDirectory -Directory -Recurse -Force | Where-Object { $_.Name -eq "_internal" })
if ($InternalDirectories.Count -ne 1 -or -not $InternalDirectories[0].FullName.Equals($InternalRoot, [System.StringComparison]::OrdinalIgnoreCase)) {
    throw "Desktop must share exactly one _internal at the application root."
}
if (Test-Path -LiteralPath (Join-Path $DesktopDirectory "resources\backend")) {
    throw "Desktop must not contain resources\backend."
}
$PythonLibraries = @(Get-ChildItem -LiteralPath $DesktopDirectory -Filter "python*.dll" -File -Recurse)
if ($PythonLibraries.Count -eq 0 -or @($PythonLibraries | Where-Object { $_.DirectoryName -ne $InternalRoot }).Count -ne 0) {
    throw "Python runtime libraries must exist only in the shared _internal."
}
if (@(Get-ChildItem -LiteralPath $DesktopDist -Filter "*portable*.exe" -File -Recurse).Count -ne 0) {
    throw "Desktop directory build must not produce a portable executable."
}
Write-Host "Release build stage: desktop-assets"
foreach ($relative in @("electronicload_tool_webui\static", "electronicload_tool_cli\help")) {
    $source = Join-Path $SourceRoot "src\$relative"
    foreach ($asset in Get-ChildItem -LiteralPath $source -File -Recurse) {
        $suffix = $asset.FullName.Substring($source.Length + 1)
        $target = Join-Path (Join-Path $InternalRoot $relative) $suffix
        if (-not (Test-Path -LiteralPath $target -PathType Leaf) -or
            (Get-FileHash -LiteralPath $asset.FullName).Hash -ne (Get-FileHash -LiteralPath $target).Hash) {
            throw "Missing or different packaged asset: $relative\$suffix"
        }
    }
    if (Test-Path -LiteralPath (Join-Path $DesktopDirectory $relative)) {
        throw "Duplicate assets outside _internal: $relative"
    }
}
$LauncherIcon = Join-Path $InternalRoot "electronicload_tool_webui\assets\electronicload-icon.ico"
if (-not (Test-Path -LiteralPath $LauncherIcon -PathType Leaf) -or
    (Get-FileHash -LiteralPath $LauncherIcon).Hash -ne
    (Get-FileHash -LiteralPath (Join-Path $DesktopRoot "assets\electronicload-icon.ico")).Hash) {
    throw "Missing or different Launcher icon."
}
Write-Host "Release build stage: desktop-metadata"
foreach ($distribution in @("electronicload_tool", "pyvisa", "fastapi", "uvicorn", "starlette", "pydantic", "anyio")) {
    $MetadataDirectories = @(Get-ChildItem -LiteralPath $InternalRoot -Directory -Filter "$distribution-*.dist-info")
    if ($MetadataDirectories.Count -ne 1 -or -not (Test-Path -LiteralPath (Join-Path $MetadataDirectories[0].FullName "METADATA") -PathType Leaf)) {
        Write-Host "Release build failure: missing-or-duplicate-metadata-$distribution"
        throw "Missing or duplicate package metadata: $distribution"
    }
}
Write-Host "Desktop directory validated: $DesktopDirectory"
