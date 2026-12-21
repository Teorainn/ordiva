[CmdletBinding()]
param(
    [switch]$SkipTests,
    [switch]$Offline
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$root = [IO.Path]::GetFullPath((Split-Path -Parent $PSScriptRoot))
$prefix = $root + [IO.Path]::DirectorySeparatorChar

function Remove-WorkspaceDirectory([string]$Path) {
    $full = [IO.Path]::GetFullPath($Path)
    if (-not $full.StartsWith($prefix, [StringComparison]::OrdinalIgnoreCase)) {
        throw "Refusing to remove a directory outside the repository: $full"
    }
    if (Test-Path -LiteralPath $full) {
        Remove-Item -LiteralPath $full -Recurse -Force
    }
}

function Invoke-Native {
    param([string]$Label, [string]$FilePath, [string[]]$ArgumentList)
    & $FilePath @ArgumentList
    if ($LASTEXITCODE -ne 0) {
        throw "$Label failed with exit code $LASTEXITCODE"
    }
}

Push-Location -LiteralPath $root
try {
    $project = Get-Content -LiteralPath (Join-Path $root "pyproject.toml") -Raw
    if ($project -notmatch '(?m)^version\s*=\s*"([^"]+)"') {
        throw "Could not read the project version from pyproject.toml"
    }
    $version = $Matches[1]
    $init = Get-Content -LiteralPath (Join-Path $root "src/ordiva/__init__.py") -Raw
    if ($init -notmatch '__version__\s*=\s*"([^"]+)"' -or $Matches[1] -ne $version) {
        throw "src/ordiva/__init__.py and pyproject.toml versions differ"
    }
    $product = "Ordiva-v$version-win-x64"
    $python = Join-Path $root ".venv\Scripts\python.exe"
    $env:UV_CACHE_DIR = Join-Path $root ".uv-cache"

    Write-Host "==> Syncing the locked build environment"
    $syncArgs = @("sync", "--locked", "--group", "build")
    if ($Offline) { $syncArgs += "--offline" }
    Invoke-Native -Label "uv sync" -FilePath "uv" -ArgumentList $syncArgs

    Write-Host "==> Running the regression suite"
    if (-not $SkipTests) {
        Invoke-Native -Label "unittest" -FilePath $python -ArgumentList @("-m", "unittest", "discover", "-s", "tests", "-t", ".", "-q")
    }

    Write-Host "==> Generating the application icon"
    Invoke-Native -Label "icon generation" -FilePath $python -ArgumentList @("scripts\build_icon.py")

    $stage = Join-Path $root "build\release-stage"
    Write-Host "==> Building the standalone Windows application"
    Invoke-Native -Label "PyInstaller" -FilePath $python -ArgumentList @(
        "-m", "PyInstaller", "--noconfirm", "--clean",
        "--distpath", $stage,
        "--workpath", (Join-Path $root "build\pyinstaller"),
        (Join-Path $root "packaging\Ordiva.spec")
    )
    $exe = Join-Path $stage "Ordiva\Ordiva.exe"
    if (-not (Test-Path -LiteralPath $exe -PathType Leaf)) { throw "PyInstaller did not produce Ordiva.exe" }
    $reported = & $exe --version
    if ($LASTEXITCODE -ne 0 -or ($reported -join "") -ne "Ordiva $version") {
        throw "The frozen executable reported an unexpected version: $reported"
    }

    Write-Host "==> Building wheel and source distribution"
    $pythonOut = Join-Path $root "build\release-python"
    Remove-WorkspaceDirectory $pythonOut
    $buildArgs = @("build", "--wheel", "--sdist", "--out-dir", $pythonOut)
    if ($Offline) { $buildArgs += "--offline" }
    Invoke-Native -Label "uv build" -FilePath "uv" -ArgumentList $buildArgs

    $release = Join-Path $root "release"
    Remove-WorkspaceDirectory $release
    New-Item -ItemType Directory -Path $release | Out-Null

    foreach ($artifact in @(Get-ChildItem -LiteralPath $pythonOut -File)) {
        if ($artifact.Extension -in @(".whl", ".gz")) {
            Copy-Item -LiteralPath $artifact.FullName -Destination $release
        }
    }

    Write-Host "==> Assembling the portable archive"
    Remove-WorkspaceDirectory (Join-Path $root "build\release-package")
    $package_parent = Join-Path $root "build\release-package"
    New-Item -ItemType Directory -Path $package_parent | Out-Null
    Copy-Item -LiteralPath (Join-Path $stage "Ordiva") -Destination $package_parent -Recurse
    # Keep PyInstaller's Ordiva folder name; creating the ZIP below already
    # adds this single top-level folder (Ordiva/Ordiva.exe, never a double
    # product/product folder or a bare EXE loose at the archive root).
    $package = Join-Path $package_parent "Ordiva"
    Copy-Item -LiteralPath (Join-Path $root "LICENSE") -Destination $package
    Copy-Item -LiteralPath (Join-Path $root "packaging\README.txt") -Destination (Join-Path $package "README.txt")
    Copy-Item -LiteralPath (Join-Path $root "docs\RELEASE_NOTES.md") -Destination (Join-Path $release "RELEASE_NOTES.md")

    $zip = Join-Path $release "$product.zip"
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    [IO.Compression.ZipFile]::CreateFromDirectory(
        $package, $zip, [IO.Compression.CompressionLevel]::Optimal, $true
    )

    Write-Host "==> Writing SHA-256 checksums"
    $assets = @(Get-ChildItem -LiteralPath $release -File | Where-Object Name -ne "SHA256SUMS.txt" | Sort-Object Name)
    $lines = foreach ($asset in $assets) {
        $hash = (Get-FileHash -LiteralPath $asset.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
        "$hash  $($asset.Name)"
    }
    [IO.File]::WriteAllText((Join-Path $release "SHA256SUMS.txt"), (($lines -join "`n") + "`n"), [Text.Encoding]::ASCII)

    Write-Host ""
    Write-Host "Release v$version ready in $release"
    Get-ChildItem -LiteralPath $release -File |
        Sort-Object Name |
        ForEach-Object { "{0,10:N1} MiB  {1}" -f ($_.Length / 1MB), $_.Name }
}
finally {
    Pop-Location
}
