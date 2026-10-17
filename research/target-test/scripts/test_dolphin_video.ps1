# Synthetic settings and parser checks; never starts Dolphin.
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'dolphin_video_support.ps1')
. (Join-Path $PSScriptRoot 'dolphin_launcher_support.ps1')
$testRoot = Join-Path $PSScriptRoot ('.video-test-' + [guid]::NewGuid().ToString('N'))
$null = New-Item -ItemType Directory -Path $testRoot
try {
    $ini = Join-Path $testRoot 'Dolphin.ini'
    '[Core]', 'CPUCore = 0', 'Other = keep', '[DSP]', 'Backend = old' | Set-Content -LiteralPath $ini
    Set-VideoIni $ini 'Core' 'CPUCore' '1'
    Set-VideoIni $ini 'Core' 'CPUThread' 'False'
    Set-VideoIni $ini 'DSP' 'Backend' 'No Audio Output'
    Set-VideoIni $ini 'Movie' 'DumpFrames' 'True'
    Set-VideoIni $ini 'Movie' 'DumpFrames' 'True'
    $actual = Get-Content -LiteralPath $ini -Raw
    foreach ($pattern in @('CPUCore = 1','Other = keep','CPUThread = False','Backend = No Audio Output','DumpFrames = True')) {
        if ($actual -notmatch [regex]::Escape($pattern)) { throw ('Missing setting: ' + $pattern) }
    }
    if ([regex]::Matches($actual,'DumpFrames =').Count -ne 1) { throw 'Duplicate frame-dump setting' }
    foreach ($version in 1..2) {
        $runner = Join-Path $PSScriptRoot "run_gdb_dtm_video_v$version.ps1"
        $parameters = Get-RunnerParameters $runner @{Trial='video-test';MovieName='test.dtm'}
        if ($parameters.NoAudio -ne $false -or $parameters.MaxSeconds -ne 1800) { throw 'Incorrect parameter defaults' }
    }
    Write-Output 'Video settings and runner parser checks passed (no Dolphin started).'
} finally {
    [IO.Directory]::Delete($testRoot,$true)
}
