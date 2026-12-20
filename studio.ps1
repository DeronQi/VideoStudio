# No implicit installation or network access.
$ErrorActionPreference = 'Stop'
$Python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $Python -PathType Leaf)) {
    throw 'Run .\tools\setup.ps1 first.'
}
$previousEncoding = $env:PYTHONUTF8
try {
    $env:PYTHONUTF8 = '1'
    & $Python (Join-Path $PSScriptRoot 'film.py') @args
    $Code = $LASTEXITCODE
} finally {
    $env:PYTHONUTF8 = $previousEncoding
}
exit $Code
