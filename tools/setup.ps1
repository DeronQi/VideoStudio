# Bootstrap only when explicitly invoked. Normal production runs are offline.
[CmdletBinding()]
param(
    [switch] $GPU,
    [switch] $Quality,
    [switch] $Samples,
    [ValidateRange(1,12)][int] $Workers = 4
)
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
function Invoke-StudioProgram {
    param([string]$Exe, [string[]]$Arguments)
    & $Exe @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Exit $LASTEXITCODE from $Exe $($Arguments[0])" }
}
function Initialize-StudioPython {
    param([string]$Environment)
    $path = Join-Path $Environment 'Scripts\python.exe'
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) {
        if (Test-Path -LiteralPath $Environment) { throw "Move the incomplete environment aside: $Environment" }
        Invoke-StudioProgram 'uv' @('venv','--python','3.12',$Environment)
    }
    Invoke-StudioProgram $path @('-c','import sys,struct;assert sys.version_info[:2]==(3,12) and struct.calcsize("P")==8')
}
$prev = $env:PYTHONUTF8
Push-Location -LiteralPath $Root
try {
    $env:PYTHONUTF8='1'
    Get-Command uv -ErrorAction Stop | Out-Null
    Initialize-StudioPython '.venv'
    $py = '.\.venv\Scripts\python.exe'
    Invoke-StudioProgram 'uv' @('pip','install','--python',$py,'--link-mode','copy','--no-deps','-r','requirements.txt')
    Invoke-StudioProgram 'uv' @('pip','check','--python',$py)
    $groups = @()
    if ($GPU -or $Quality) { $groups += @('qa','asr') }
    if ($GPU -or $Samples) { $groups += @('samples') }
    if ($GPU) {
        Get-Command git -ErrorAction Stop | Out-Null
        $spec = Get-Content -LiteralPath 'tools\runtime.json' -Raw | ConvertFrom-Json
        $src = '.runtime\ComfyUI'
        if (-not (Test-Path -LiteralPath $src)) {
            Invoke-StudioProgram 'git' @('init','--quiet',$src)
            Invoke-StudioProgram 'git' @('-C',$src,'remote','add','origin',$spec.url)
        }
        $current = & git -C $src rev-parse --verify -q HEAD
        if (-not $current) {
            $origin = & git -C $src remote get-url origin
            if ($origin -ne $spec.url) { throw 'Unexpected ComfyUI source' }
            Invoke-StudioProgram 'git' @('-C',$src,'fetch','--depth=1','origin',$spec.commit)
            Invoke-StudioProgram 'git' @('-C',$src,'checkout','--detach',$spec.commit)
            $current = & git -C $src rev-parse HEAD
        }
        if ($current -ne $spec.commit) { throw 'Unexpected ComfyUI version. Move .runtime\ComfyUI aside before setup.' }
        Initialize-StudioPython '.cine'
        $gpuPy = '.\.cine\Scripts\python.exe'
        Invoke-StudioProgram $py @('tools\fetch.py','torch','--workers',$Workers)
        Invoke-StudioProgram 'uv' @('pip','install','--python',$gpuPy,'--no-deps','--no-cache','--link-mode','copy',
            '.runtime\torch\torch-2.8.0+cu128-cp312-cp312-win_amd64.whl',
            'https://download.pytorch.org/whl/cu128/torchaudio-2.8.0%2Bcu128-cp312-cp312-win_amd64.whl',
            'https://download.pytorch.org/whl/cu128/torchvision-0.23.0%2Bcu128-cp312-cp312-win_amd64.whl')
        Invoke-StudioProgram 'uv' @('pip','install','--python',$gpuPy,'--no-deps','--link-mode','copy','-r','requirements-gpu-win.lock')
        Invoke-StudioProgram 'uv' @('pip','check','--python',$gpuPy)
        $groups += @('qwen','wan')
    }
    if ($groups.Count) {
        Invoke-StudioProgram $py (@('tools\fetch.py') + $groups + @('--workers',$Workers))
    }
    $check = @('film.py','doctor')
    if ($GPU) { $check += '--gpu' }
    Invoke-StudioProgram $py $check
} finally {
    Pop-Location
    $env:PYTHONUTF8=$prev
}
