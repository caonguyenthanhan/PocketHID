<#
.SYNOPSIS
    Build PocketHID-Desktop.exe using PyInstaller with VC++ 14.40+ ABI protection.

.DESCRIPTION
    Creates a reproducible Windows executable for the PocketHID Desktop Companion
    using PocketHID-Desktop.spec, strips Java/JDK directories from PATH before
    PyInstaller Analysis so stale msvcp140.dll (14.36) is never bundled, verifies
    all packaged VC++ runtime DLLs come from C:\Windows\System32 (>= 14.40), and
    executes --self-test on the built executable.

.PARAMETER OneDir
    Build a folder distribution (dist\PocketHID-Desktop\PocketHID-Desktop.exe)
    for faster startup instead of a single-file bundle.

.PARAMETER Console
    Keep a console window attached (useful for troubleshooting).

.PARAMETER PythonExe
    Path to Python interpreter with project + PyInstaller installed.

.PARAMETER SkipSelfTest
    Skip running the post-build --self-test smoke verification on the built .exe.

.EXAMPLE
    .\scripts\build_exe.ps1

.EXAMPLE
    .\scripts\build_exe.ps1 -PythonExe C:\Users\LIGHTKING\.pockethid\build_venv\Scripts\python.exe
#>
[CmdletBinding()]
param(
    [switch]$OneDir,
    [switch]$Console,
    [string]$PythonExe = "python",
    [switch]$SkipSelfTest
)

$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$ProjectRoot = Split-Path -Parent $ScriptDir
$System32Dir = Join-Path $env:SystemRoot "System32"
$MinVcppVersion = [version]"14.40.0.0"
$RequiredVcppDlls = @(
    "msvcp140.dll",
    "msvcp140_1.dll",
    "vcruntime140.dll",
    "vcruntime140_1.dll"
)

$OriginalPath = $env:PATH
$OriginalOneDir = $env:POCKETHID_BUILD_ONEDIR
$OriginalConsole = $env:POCKETHID_BUILD_CONSOLE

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

    # 0. Ensure multi-resolution brand .ico exists (auto-generate if missing)
    $IconAsset = Join-Path $ProjectRoot "assets\pockethid.ico"
    if (-not (Test-Path $IconAsset)) {
        Write-Host "==> Generating brand icon asset (assets\pockethid.ico)..." -ForegroundColor Cyan
        $GenIconScript = Join-Path $ScriptDir "generate_icon.py"
        if (-not (Test-Path $GenIconScript)) {
            throw "Icon generator script not found at: $GenIconScript"
        }
        & $PythonExe $GenIconScript --output $IconAsset
        if ($LASTEXITCODE -ne 0 -or -not (Test-Path $IconAsset)) {
            throw "Failed to generate brand icon asset at $IconAsset."
        }
    }

    # 1. Pre-flight check: verify System32 has MSVC++ >= 14.40 runtime DLLs
    Write-Host "==> Verifying System32 VC++ runtime DLLs (>= $MinVcppVersion)..." -ForegroundColor Cyan
    foreach ($dll in $RequiredVcppDlls) {
        $dllPath = Join-Path $System32Dir $dll
        if (-not (Test-Path $dllPath)) {
            throw "Required VC++ runtime DLL missing: $dllPath. Install VC++ Redistributable 2015-2022 (>= 14.40)."
        }
        $fileVerStr = (Get-Item $dllPath).VersionInfo.FileVersion
        $fileVer = [version]($fileVerStr -replace '[^0-9.].*$', '')
        if ($fileVer -lt $MinVcppVersion) {
            throw "System32 DLL $dllPath is version $fileVer (< $MinVcppVersion). Upgrade VC++ Redistributable."
        }
        Write-Host ("    OK {0} ({1})" -f $dllPath, $fileVer) -ForegroundColor DarkGray
    }

    # 2. Sanitize PATH inside this build process:
    #    - Prepend C:\Windows\System32
    #    - Strip any \Java\, \jdk, or \jre directories so PyInstaller NEVER picks JDK msvcp140.dll
    Write-Host "==> Sanitizing build PATH (prepending System32, stripping Java/JDK)..." -ForegroundColor Cyan
    $RawPathParts = $OriginalPath -split ';' | Where-Object { $_ -and $_.Trim() -ne "" }
    $FilteredPathParts = New-Object System.Collections.Generic.List[string]
    $StrippedJavaEntries = New-Object System.Collections.Generic.List[string]

    $FilteredPathParts.Add($System32Dir)
    foreach ($entry in $RawPathParts) {
        $trimmed = $entry.Trim().TrimEnd('\')
        if ($trimmed -ieq $System32Dir.TrimEnd('\')) {
            continue
        }
        if ($trimmed -match '(?i)(\\|/)Java(\\|/|$)|(\\|/)jdk|(\\|/)jre') {
            $StrippedJavaEntries.Add($trimmed)
            continue
        }
        $FilteredPathParts.Add($entry)
    }
    $env:PATH = ($FilteredPathParts -join ';')
    if ($StrippedJavaEntries.Count -gt 0) {
        Write-Host ("    Stripped {0} Java/JDK PATH entries." -f $StrippedJavaEntries.Count) -ForegroundColor DarkGray
    }

    $env:POCKETHID_BUILD_ONEDIR = if ($OneDir) { "1" } else { "0" }
    $env:POCKETHID_BUILD_CONSOLE = if ($Console) { "1" } else { "0" }

    $BundleMode = if ($OneDir) { "--onedir" } else { "--onefile" }
    $WindowMode = if ($Console) { "--console" } else { "--windowed" }
    $SpecFile = Join-Path $ProjectRoot "PocketHID-Desktop.spec"

    Write-Host "==> Building PocketHID-Desktop ($BundleMode, $WindowMode) from spec..." -ForegroundColor Cyan
    & $PythonExe -m PyInstaller --noconfirm --clean $SpecFile
    if ($LASTEXITCODE -ne 0) {
        throw "PyInstaller failed with exit code $LASTEXITCODE."
    }

    # 3. Post-build TOC audit: verify Analysis-00.toc AND final package TOC
    Write-Host "==> Auditing Analysis-00.toc and packaged VC++ DLLs..." -ForegroundColor Cyan
    $AnalysisToc = Join-Path $ProjectRoot "build\PocketHID-Desktop\Analysis-00.toc"
    $PackageToc = if ($OneDir) {
        Join-Path $ProjectRoot "build\PocketHID-Desktop\COLLECT-00.toc"
    } else {
        Join-Path $ProjectRoot "build\PocketHID-Desktop\PKG-00.toc"
    }

    if (-not (Test-Path $AnalysisToc)) {
        throw "Expected PyInstaller Analysis TOC not found: $AnalysisToc"
    }
    if (-not (Test-Path $PackageToc)) {
        throw "Expected PyInstaller Package TOC not found: $PackageToc"
    }

    $VerifyScript = Join-Path $ScriptDir "verify_build_toc.py"
    if (-not (Test-Path $VerifyScript)) {
        throw "Expected TOC verification script not found: $VerifyScript"
    }

    & $PythonExe $VerifyScript $AnalysisToc $PackageToc
    if ($LASTEXITCODE -ne 0) {
        throw "VC++ DLL TOC audit failed! Refusing to accept potentially crashing executable."
    }

    $ArtifactPath = if ($OneDir) {
        Join-Path $ProjectRoot "dist\PocketHID-Desktop\PocketHID-Desktop.exe"
    } else {
        Join-Path $ProjectRoot "dist\PocketHID-Desktop.exe"
    }

    if (-not (Test-Path $ArtifactPath)) {
        throw "Expected build artifact not found at: $ArtifactPath"
    }

    # 4. Run --self-test inside the frozen .exe to verify ZERO 0xc0000005 C++ ABI crash
    if (-not $SkipSelfTest) {
        Write-Host "==> Running frozen executable --self-test..." -ForegroundColor Cyan
        $StdOutFile = Join-Path $env:TEMP ("pockethid_selftest_out_" + [guid]::NewGuid().ToString("N") + ".txt")
        $StdErrFile = Join-Path $env:TEMP ("pockethid_selftest_err_" + [guid]::NewGuid().ToString("N") + ".txt")
        try {
            $Proc = Start-Process -FilePath $ArtifactPath `
                -ArgumentList "--self-test" `
                -Wait -PassThru -NoNewWindow `
                -RedirectStandardOutput $StdOutFile `
                -RedirectStandardError $StdErrFile

            $OutText = if (Test-Path $StdOutFile) { (Get-Content -Raw -Path $StdOutFile) } else { "" }
            $ErrText = if (Test-Path $StdErrFile) { (Get-Content -Raw -Path $StdErrFile) } else { "" }

            if ($Proc.ExitCode -ne 0 -or ($OutText -notmatch "SELF_TEST_OK")) {
                $HexCode = ("0x{0:X8}" -f ($Proc.ExitCode -band 0xFFFFFFFF))
                throw "Frozen executable --self-test FAILED (exit=$($Proc.ExitCode) / $HexCode).`nSTDOUT: $OutText`nSTDERR: $ErrText"
            }
            Write-Host "    Frozen --self-test PASSED: SELF_TEST_OK" -ForegroundColor Green
        }
        finally {
            Remove-Item -Path $StdOutFile, $StdErrFile -ErrorAction SilentlyContinue
        }
    }

    $FileInfo = Get-Item $ArtifactPath
    $SizeMB = [Math]::Round($FileInfo.Length / 1MB, 2)
    Write-Host "==> Build succeeded: $ArtifactPath ($SizeMB MB)" -ForegroundColor Green
}
finally {
    $env:PATH = $OriginalPath
    if ($null -eq $OriginalOneDir) {
        Remove-Item Env:POCKETHID_BUILD_ONEDIR -ErrorAction SilentlyContinue
    } else {
        $env:POCKETHID_BUILD_ONEDIR = $OriginalOneDir
    }
    if ($null -eq $OriginalConsole) {
        Remove-Item Env:POCKETHID_BUILD_CONSOLE -ErrorAction SilentlyContinue
    } else {
        $env:POCKETHID_BUILD_CONSOLE = $OriginalConsole
    }
    Pop-Location
}
