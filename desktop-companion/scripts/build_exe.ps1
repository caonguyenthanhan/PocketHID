<#
.SYNOPSIS
    Build PocketHID-Desktop.exe using PyInstaller.

.DESCRIPTION
    Creates a reproducible Windows executable for the PocketHID Desktop Companion
    from desktop-companion/src/pockethid_desktop/__main__.py.

.PARAMETER OneDir
    Build a folder distribution (dist\PocketHID-Desktop\PocketHID-Desktop.exe)
    for faster startup instead of a single-file bundle.

.PARAMETER Console
    Keep a console window attached (useful for troubleshooting).

.EXAMPLE
    .\scripts\build_exe.ps1

.EXAMPLE
    .\scripts\build_exe.ps1 -OneDir
#>
[CmdletBinding()]
param(
    [switch]$OneDir,
    [switch]$Console,
    [string]$PythonExe = "python"
)

$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$ProjectRoot = Split-Path -Parent $ScriptDir

Push-Location $ProjectRoot
try {
    Write-Host "==> Checking Python & PyInstaller..." -ForegroundColor Cyan
    & $PythonExe --version
    if ($LASTEXITCODE -ne 0) {
        throw "Python was not found at: $PythonExe"
    }

    & $PythonExe -m PyInstaller --version
    if ($LASTEXITCODE -ne 0) {
        throw "PyInstaller is not installed. Run: pip install -e `".[dev]`""
    }

    $BundleMode = if ($OneDir) { "--onedir" } else { "--onefile" }
    $WindowMode = if ($Console) { "--console" } else { "--windowed" }

    $ExcludedModules = @(
        "torch", "torchvision", "torchaudio", "triton", "tensorflow",
        "scipy", "pandas", "matplotlib", "sklearn", "cv2",
        "IPython", "jupyter", "notebook", "pytest", "mypy",
        "transformers", "diffusers", "sympy", "numba", "llvmlite",
        "PyQt5", "PyQt6", "PySide2", "PySide6", "gi",
        "zmq", "clr", "clr_loader", "pythonnet", "bcrypt"
    )

    $PyInstallerArgs = @(
        "-m", "PyInstaller",
        "--noconfirm",
        "--clean",
        $BundleMode,
        $WindowMode,
        "--name", "PocketHID-Desktop",
        "--paths", "src",
        "--hidden-import", "pystray._win32",
        "--hidden-import", "PIL._tkinter_finder",
        "--collect-all", "faster_whisper",
        "--collect-all", "ctranslate2",
        "--collect-all", "sounddevice"
    )
    foreach ($mod in $ExcludedModules) {
        $PyInstallerArgs += @("--exclude-module", $mod)
    }
    $PyInstallerArgs += "src/pockethid_desktop/__main__.py"

    Write-Host "==> Building PocketHID-Desktop ($BundleMode, $WindowMode)..." -ForegroundColor Cyan
    & $PythonExe @PyInstallerArgs
    if ($LASTEXITCODE -ne 0) {
        throw "PyInstaller failed with exit code $LASTEXITCODE."
    }

    $ArtifactPath = if ($OneDir) {
        Join-Path $ProjectRoot "dist\PocketHID-Desktop\PocketHID-Desktop.exe"
    } else {
        Join-Path $ProjectRoot "dist\PocketHID-Desktop.exe"
    }

    if (-not (Test-Path $ArtifactPath)) {
        throw "Expected build artifact not found at: $ArtifactPath"
    }

    $FileInfo = Get-Item $ArtifactPath
    $SizeMB = [Math]::Round($FileInfo.Length / 1MB, 2)
    Write-Host "==> Build succeeded: $ArtifactPath ($SizeMB MB)" -ForegroundColor Green
}
finally {
    Pop-Location
}
