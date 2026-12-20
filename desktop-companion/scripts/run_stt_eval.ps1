# One-click runner for Owner: records any missing prompts (auto-silence) then
# benchmarks all 3 locally cached STT models offline with a free-RAM guard.
param(
    [double]$MinFreeRamMB = 1800,
    [switch]$Manual,
    [switch]$SkipRecord
)

$ErrorActionPreference = "Stop"
$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..\..")
$PythonExe = Join-Path $env:USERPROFILE ".pockethid\build_venv\Scripts\python.exe"
if (-not (Test-Path $PythonExe)) {
    $PythonExe = "python"
}

$AudioDir = Join-Path $env:USERPROFILE ".pockethid\eval_audio"
$Manifest = Join-Path $AudioDir "manifest.jsonl"
$Report = Join-Path $AudioDir "stt_bench_report.json"

if (-not $SkipRecord) {
    $recArgs = @((Join-Path $PSScriptRoot "record_eval_corpus.py"), "--resume")
    if ($Manual) {
        $recArgs += "--manual"
    }
    & $PythonExe @recArgs
    if ($LASTEXITCODE -ne 0) {
        exit $LASTEXITCODE
    }
}

if (-not (Test-Path $Manifest)) {
    Write-Error "Chưa có manifest tại $Manifest"
    exit 1
}

& $PythonExe (Join-Path $PSScriptRoot "benchmark_stt_eval.py") `
    --manifest $Manifest `
    --min-free-ram-mb $MinFreeRamMB `
    --out $Report

if ($LASTEXITCODE -eq 0) {
    Write-Host "`nHoàn tất benchmark! Báo cáo tại: $Report" -ForegroundColor Green
}
