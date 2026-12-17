<#
.SYNOPSIS
    Build the PocketHID Desktop Windows Setup Installer (Inno Setup 6).

.DESCRIPTION
    1. Auto-discovers Inno Setup 6 Compiler (ISCC.exe) if -IsccExe is not provided.
    2. Calls build_exe.ps1 -OneDir (which ensures assets\pockethid.ico, pins
       System32 VC++ >= 14.40 DLLs, audits TOCs, and runs frozen --self-test).
    3. Compiles installer\PocketHID-Desktop.iss into
       dist\PocketHID-Desktop-Setup-v<version>.exe and verifies the artifact exists.

.PARAMETER PythonExe
    Path to Python interpreter with project + PyInstaller installed.

.PARAMETER IsccExe
    Optional explicit path to Inno Setup 6 ISCC.exe.

.PARAMETER SkipSelfTest
    Forward -SkipSelfTest to build_exe.ps1.

.EXAMPLE
    .\scripts\build_installer.ps1 -PythonExe C:\Users\LIGHTKING\.pockethid\build_venv\Scripts\python.exe
#>
[CmdletBinding()]
param(
    [string]$PythonExe = "python",
    [string]$IsccExe = "",
    [switch]$SkipSelfTest
)

$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$ProjectRoot = Split-Path -Parent $ScriptDir
$BuildExeScript = Join-Path $ScriptDir "build_exe.ps1"
$IssFile = Join-Path $ProjectRoot "installer\PocketHID-Desktop.iss"
$IssText = Get-Content -Raw -Path $IssFile
if ($IssText -match '#define\s+MyAppVersion\s+"([^"]+)"') {
    $AppVersion = $matches[1]
} else {
    throw "Could not parse MyAppVersion from $IssFile"
}
$ExpectedInstaller = Join-Path $ProjectRoot "dist\PocketHID-Desktop-Setup-v$AppVersion.exe"

function Resolve-IsccPath {
    param([string]$ExplicitPath)

    if ($ExplicitPath -and $ExplicitPath.Trim() -ne "") {
        if (Test-Path $ExplicitPath) {
            return (Resolve-Path $ExplicitPath).Path
        }
        throw "Specified ISCC.exe was not found at: $ExplicitPath"
    }

    $Candidates = @(
        (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 6\ISCC.exe"),
        "C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
        "C:\Program Files\Inno Setup 6\ISCC.exe"
    )
    foreach ($candidate in $Candidates) {
        if ($candidate -and (Test-Path $candidate)) {
            return (Resolve-Path $candidate).Path
        }
    }

    $Cmd = Get-Command "ISCC.exe" -ErrorAction SilentlyContinue
    if ($null -ne $Cmd -and $Cmd.Source) {
        return $Cmd.Source
    }

    throw (
        "Inno Setup 6 compiler (ISCC.exe) was not found. " +
        "Install Inno Setup 6 (e.g. winget install JRSoftware.InnoSetup) " +
        "or pass -IsccExe <path-to-ISCC.exe>."
    )
}

Push-Location $ProjectRoot
try {
    if (-not (Test-Path $BuildExeScript)) {
        throw "Expected build script not found at: $BuildExeScript"
    }
    if (-not (Test-Path $IssFile)) {
        throw "Expected Inno Setup script not found at: $IssFile"
    }

    Write-Host "==> Locating Inno Setup 6 compiler (ISCC.exe)..." -ForegroundColor Cyan
    $ResolvedIscc = Resolve-IsccPath -ExplicitPath $IsccExe
    Write-Host "    Found ISCC.exe: $ResolvedIscc" -ForegroundColor DarkGray

    Write-Host "==> Building fast-launch --onedir bundle via build_exe.ps1..." -ForegroundColor Cyan
    & $BuildExeScript -OneDir -PythonExe $PythonExe -SkipSelfTest:$SkipSelfTest
    if ($LASTEXITCODE -ne 0) {
        throw "build_exe.ps1 -OneDir failed with exit code $LASTEXITCODE."
    }

    Write-Host "==> Compiling Inno Setup 6 installer from $IssFile..." -ForegroundColor Cyan
    & $ResolvedIscc $IssFile
    if ($LASTEXITCODE -ne 0) {
        throw "ISCC.exe failed with exit code $LASTEXITCODE."
    }

    if (-not (Test-Path $ExpectedInstaller)) {
        throw "Expected installer output not found at: $ExpectedInstaller"
    }

    $Info = Get-Item $ExpectedInstaller
    $SizeMB = [Math]::Round($Info.Length / 1MB, 2)
    Write-Host "==> Installer succeeded: $ExpectedInstaller ($SizeMB MB)" -ForegroundColor Green
}
finally {
    Pop-Location
}
