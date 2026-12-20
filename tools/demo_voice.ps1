# The demo uses an installed, offline Simplified Chinese desktop voice.
param([Parameter(Mandatory = $true)][string] $Destination)
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$Spec = Get-Content -LiteralPath (Join-Path $Root 'examples\beacon\film.json') -Raw -Encoding UTF8 | ConvertFrom-Json
$Voice = New-Object -ComObject SAPI.SpVoice
$Token = $Voice.GetVoices() | Where-Object {
    $_.GetAttribute('Language') -match '(^|;)0?804(;|$)'
} | Select-Object -First 1
if ($null -eq $Token) { exit 3 }
$Voice.Voice = $Token
$Voice.Rate = 0
foreach ($Line in $Spec.lines) {
    if ($Line.take -notmatch '^[a-zA-Z0-9_-]+$') { throw 'Invalid take' }
    $Path = Join-Path $Destination ($Line.take + '.wav')
    if (Test-Path -LiteralPath $Path) { throw 'Destination already exists' }
    $Stream = New-Object -ComObject SAPI.SpFileStream
    $Stream.Format.Type = 22
    $Stream.Open($Path, 3, $false)
    try {
        $Voice.AudioOutputStream = $Stream
        [void]$Voice.Speak($Line.text.Replace('|',''), 16)
    } finally {
        $Stream.Close()
    }
}
