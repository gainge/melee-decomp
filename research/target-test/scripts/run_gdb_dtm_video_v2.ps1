param(
    [ValidatePattern('^[a-z0-9]+(?:-[a-z0-9]+)*$')][string]$Trial,
    [ValidatePattern('^[a-z0-9-]+\.dtm$')][string]$MovieName,
    [ValidatePattern('^(?:[a-z0-9]+(?:-[a-z0-9]+)*)?$')][string]$ReferenceTrial = '',
    [switch]$NoAudio,
    [ValidateRange(30,7200)][int]$MaxSeconds = 1800
)
$ErrorActionPreference = 'Stop'
$repo = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..\..'))
$base = Join-Path $repo 'research\target-test\local'
$root = Join-Path $base ('captures\' + $Trial)
$runtime = Join-Path $base 'dolphin-stable\5.0-21460-7a9841c8'
$iso = 'C:\Users\gaing\Desktop\Gaming\ISOs\Super Smash Bros. Melee (USA) (v1.02).iso'
$saveSource = Join-Path $base 'captures\route-aligned-02\User\GC\MemoryCardA.USA.raw'
$saveHash = '9916bf4ab777523b361be12ef0914529ff7e507353718d0f3d8d7fc2965f782d'
$pinnedExeHash = '7a9841c862e076403edce5ca13d8ff985a70a80293baa38c825d22c685b157d2'
if (Test-Path -LiteralPath $root) { throw 'Preserve prior evidence: choose a fresh trial' }
if (@(Get-Process Dolphin -ErrorAction SilentlyContinue).Count -ne 0) { throw 'Dolphin is already running' }
if (Get-NetTCPConnection -LocalPort 55121 -State Listen -ErrorAction SilentlyContinue) { throw 'Debugger port occupied' }
foreach ($path in @($iso,$saveSource)) {
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) { throw ('Missing video prerequisite: ' + $path) }
}
. (Join-Path $PSScriptRoot 'dolphin_support_v1.ps1')
. (Join-Path $PSScriptRoot 'dolphin_video_support.ps1')
$stableBefore = Get-TreeHash $runtime
$manifest = Get-Content -LiteralPath ($runtime + '.json') -Raw | ConvertFrom-Json
function Assert-Installation($Inventory) {
    if ($Inventory.Count -ne @($manifest.PSObject.Properties).Count) { throw 'Pinned installation file count changed' }
    foreach ($key in $Inventory.Keys) { if ($Inventory[$key] -ne $manifest.$key) { throw ('Pinned installation changed: ' + $key) } }
    if ($Inventory['Dolphin.exe'] -ne $pinnedExeHash) { throw 'Dolphin executable identity mismatch' }
}
Assert-Installation $stableBefore
if ((Get-FileHash -LiteralPath $saveSource -Algorithm SHA256).Hash.ToLowerInvariant() -ne $saveHash) { throw 'Save identity mismatch' }
$movieSource = Join-Path $base ('captures\' + $MovieName)
$bytes = [IO.File]::ReadAllBytes($movieSource)
if ($bytes.Length -le 256 -or [Text.Encoding]::ASCII.GetString($bytes,0,3) -ne 'DTM' -or $bytes[3] -ne 26 -or
    [Text.Encoding]::ASCII.GetString($bytes,4,6) -ne 'GALE01' -or $bytes[10] -ne 0 -or
    $bytes[12] -ne 0 -or $bytes[137] -ne 1 -or ($bytes.Length-256)%8 -ne 0) {
    throw 'Require a cold-boot GALE01 GameCube DTM with embedded settings (savestate movies unsupported)'
}
$expectedMD5 = ([BitConverter]::ToString($bytes[113..128])).Replace('-','').ToLowerInvariant()
if ((Get-FileHash -LiteralPath $iso -Algorithm MD5).Hash.ToLowerInvariant() -ne $expectedMD5) { throw 'Movie/game MD5 mismatch' }
$reference = $null
if ($ReferenceTrial) {
    $reference = Join-Path $base ('captures\' + $ReferenceTrial)
    if (-not (Test-Path -LiteralPath (Join-Path $reference 'initial-config\Dolphin.ini'))) { throw 'Reference trial has no initial config' }
    $prior = Get-Content -LiteralPath (Join-Path $reference 'result.json') -Raw | ConvertFrom-Json
    if ($prior.movie_sha256 -ne (Get-FileHash -LiteralPath $movieSource -Algorithm SHA256).Hash.ToLowerInvariant() -or
        $prior.initial_save_sha256 -ne $saveHash -or $prior.status -ne 'observed') {
        throw 'Reference must be an observed capture of this movie using the pinned initial card'
    }
}
$null = New-Item -ItemType Directory -Path $root
$process = $null; $client = $null; $observer = $null
$result = [ordered]@{schema='btt.dtm-video.v1';status='running';reference_trial=$ReferenceTrial;
    scope='Rendered movie playback; this export is not a gameplay qualification';audio_requested=(-not $NoAudio);
    started_utc=[DateTime]::UtcNow.ToString('o');initial_save_sha256=$saveHash;movie_sha256=(Get-FileHash $movieSource -Algorithm SHA256).Hash.ToLowerInvariant()}
try {
    Progress 'preparing'
    foreach ($name in @('dolphin_support_v1.ps1','dolphin_video_support.ps1','dtm_movie_observer_v1.cs')) {
        Copy-Item -LiteralPath (Join-Path $PSScriptRoot $name) -Destination $root
    }
    Copy-Item -LiteralPath $PSCommandPath -Destination (Join-Path $root 'executed-runner.ps1')
    Copy-Item -LiteralPath ($runtime + '.json') -Destination (Join-Path $root 'installation-before.json')
    $user = Join-Path $root 'User'; $config = Join-Path $user 'Config'
    $work = Join-Path $root 'work'; $temp = Join-Path $root 'temp'
    $null = New-Item -ItemType Directory -Path $config,$work,$temp,(Join-Path $user 'GC')
    if ($reference) {
        Get-ChildItem -LiteralPath (Join-Path $reference 'initial-config') -File | Copy-Item -Destination $config
        $gameSettings = Join-Path $reference 'initial-game-settings'
        if (Test-Path -LiteralPath $gameSettings) { Copy-Item -LiteralPath $gameSettings -Destination (Join-Path $user 'GameSettings') -Recurse }
        Copy-Item -LiteralPath (Join-Path $reference 'result.json') -Destination (Join-Path $root 'reference-result.json')
    } else {
        # Same default boot code as our normal Target Test captures.
        $gameSettings = Join-Path $user 'GameSettings'; $null = New-Item -ItemType Directory -Path $gameSettings
        '[Gecko]', '$Boot to Break the Targets', '041BFA20 3860000F', '[Gecko_Enabled]', '$Boot to Break the Targets' |
            Set-Content -LiteralPath (Join-Path $gameSettings 'GALE01.ini') -Encoding ASCII
    }
    $card = Join-Path $user 'GC\MemoryCardA.USA.raw'; Copy-Item -LiteralPath $saveSource -Destination $card
    $ini = Join-Path $config 'Dolphin.ini'
    $settings = @{
        General=@{GDBPort='55121'};AutoUpdate=@{UpdateTrack=''};Analytics=@{Enabled='False';PermissionAsked='True'}
        Interface=@{ConfirmStop='False';UsePanicHandlers='False';PauseOnFocusLost='False';OnScreenDisplayMessages='False'}
        Input=@{BackgroundInput='True'}
        Core=@{CPUThread='False';CPUCore='1';DSPHLE='True';EnableCheats='True';SkipIPL='True';
            SIDevice0='6';SIDevice1='6';SIDevice2='6';SIDevice3='6';SlotA='1';SlotB='255';MemcardAPath=$card;EmulationSpeed='1.0';GFXBackend='D3D'}
        DSP=@{Backend='No Audio Output';DumpAudio=([string](-not $NoAudio));DumpAudioSilent='True'}
        Movie=@{PauseMovie='True';DumpFrames='True';DumpFramesSilent='True';ShowInputDisplay='False'}
    }
    foreach ($section in $settings.Keys) { foreach ($key in $settings[$section].Keys) { Set-VideoIni $ini $section $key $settings[$section][$key] } }
    foreach ($port in 1..4) {
        Set-VideoIni (Join-Path $config 'GCPadNew.ini') "GCPad$port" 'Device' ''
        Set-VideoIni (Join-Path $config 'GCPadNew.ini') "GCPad$port" 'Options/Always Connected' 'True'
    }
    foreach ($pair in @(@('DumpFramesAsImages','False'),@('DumpFormat','avi'),@('DumpCodec','ffv1'),@('UseFFV1','True'),
        @('DumpPixelFormat','bgr0'),@('DumpEncoder',''),@('DumpPath',''),@('InternalResolution','1'))) {
        Set-VideoIni (Join-Path $config 'GFX.ini') 'Settings' $pair[0] $pair[1]
    }
    Copy-Item -LiteralPath $config -Destination (Join-Path $root 'initial-config') -Recurse
    Copy-Item -LiteralPath (Join-Path $user 'GameSettings') -Destination (Join-Path $root 'initial-game-settings') -Recurse
    $movie = Join-Path $root 'input.dtm'; Copy-Item -LiteralPath $movieSource -Destination $movie
    Get-ExternalState | ConvertTo-Json -Depth 10 | Set-Content (Join-Path $root 'external-before.json')
    Get-FirewallState | ConvertTo-Json -Depth 10 | Set-Content (Join-Path $root 'firewall-before.json')
    Add-Type -Path (Join-Path $root 'dtm_movie_observer_v1.cs')
    $arguments = '-d -b -u "' + $user + '" -e "' + $iso + '" -m "' + $movie + '"'
    $result.launch_arguments = $arguments
    $oldTemp=$env:TEMP; $oldTmp=$env:TMP
    try {
        $env:TEMP=$temp; $env:TMP=$temp
        $process = Start-Process -FilePath (Join-Path $runtime 'Dolphin.exe') -WorkingDirectory $work -ArgumentList $arguments -PassThru
    } finally { $env:TEMP=$oldTemp; $env:TMP=$oldTmp }
    Progress 'process_started' $process.Id
    $deadline = [DateTime]::UtcNow.AddSeconds($MaxSeconds)
    $connectDeadline = [DateTime]::UtcNow.AddSeconds(30)
    do {
        $listeners = @(Get-NetTCPConnection -LocalPort 55121 -State Listen -ErrorAction SilentlyContinue)
        if ($listeners.Count -gt 0) {
            if (@($listeners | Where-Object { $_.OwningProcess -ne $process.Id }).Count -ne 0) { throw 'Debugger listener belongs to another process' }
            $client = New-Object Net.Sockets.TcpClient
            $client.Connect('127.0.0.1',55121); break
        }
        if ($process.HasExited -or [DateTime]::UtcNow -ge $connectDeadline) { throw 'Dolphin did not start its debugger' }
        Start-Sleep -Milliseconds 200
    } while ($true)
    $stream=$client.GetStream(); $stream.ReadTimeout=30000; $stream.WriteTimeout=5000
    function Send-Packet([string]$Body) {
        $checksum=0; foreach ($v in [Text.Encoding]::ASCII.GetBytes($Body)) { $checksum=($checksum+$v)%256 }
        $packet=[Text.Encoding]::ASCII.GetBytes(('$'+$Body+'#'+$checksum.ToString('x2')))
        $stream.Write($packet,0,$packet.Length)
    }
    function Receive-Packet {
        do { $v=$stream.ReadByte(); if ($v -lt 0 -or $v -eq 45) { throw 'Debugger disconnected/rejected packet' } } while ($v -ne 36)
        $body=''; $checksum=0
        while (($v=$stream.ReadByte()) -ne 35) {
            if ($v -lt 0 -or $body.Length -ge 10000) { throw 'Invalid debugger response' }
            $body += [char]$v; $checksum=($checksum+$v)%256
        }
        $hex=([string][char]$stream.ReadByte())+([string][char]$stream.ReadByte())
        if ([Convert]::ToInt32($hex,16) -ne $checksum) { throw 'Debugger checksum mismatch' }
        $stream.WriteByte(43); return $body
    }
    function Request([string]$Body) { Send-Packet $Body; return Receive-Packet }
    $null=Request '?'
    if ((Request 'Z0,8015ffa8,4') -ne 'OK') { throw 'Could not set startup breakpoint' }
    if ((Request 'c') -notmatch '^T05' -or (Request 'p40') -ne '8015ffa8') { throw 'Wrong startup boundary' }
    $observer = New-Object DtmMovieObserver($process.Id,$bytes); $observer.Locate()
    $initial=$observer.Observe()
    if ($initial[0] -ne 1 -or $initial[1] -ne 2) { throw 'Movie is not in read-only playback' }
    $result.movie_at_boot=$initial
    if ((Request 'z0,8015ffa8,4') -ne 'OK') { throw 'Could not remove startup breakpoint' }
    Send-Packet 'c'
    Progress 'dumping'
    do {
        Start-Sleep -Milliseconds 200
        if ($process.HasExited) { throw 'Dolphin exited before movie end was observed' }
        if ([DateTime]::UtcNow -ge $deadline) { throw 'Movie export deadline exceeded' }
        $state=$observer.Observe()
        if ($state[0] -ne 1 -or $state[1] -eq 1) { throw 'Movie left read-only playback' }
    } while ($state[1] -ne 0)
    $result.movie_at_end=$state
    # Dolphin CheckInputEnd uses payload exhaustion OR the recorded tick limit,
    # not header.frameCount. EndPlayInput then resets the byte cursor. Preserve
    # the declared and observed counters for diagnosis without imposing a new
    # stopping condition on valid read-only playback.
    $result.declared_frames=[BitConverter]::ToUInt64($bytes,13)
    $result.declared_inputs=[BitConverter]::ToUInt64($bytes,21)
    $result.declared_ticks=[BitConverter]::ToUInt64($bytes,237)
    $result.stop_condition='read_only_movie_end'
    Progress 'movie_finished' $state[3]
    $observer.Dispose(); $observer=$null; $client.Dispose(); $client=$null
    $null=$process.CloseMainWindow()
    if (-not $process.WaitForExit(60000)) { throw 'Dolphin failed to close and flush its video dump' }
    if ($process.ExitCode -ne 0) { throw 'Dolphin exited with an error' }
    $frames = @(Get-ChildItem -LiteralPath (Join-Path $user 'Dump\Frames') -Filter '*.avi' -File)
    if ($frames.Count -eq 0) { throw 'Dolphin produced no AVI frame dumps' }
    $result.frame_dumps = @($frames | Select-Object Name,Length)
    $result.status='dumped'
    Progress 'dump_finished' $frames.Count
} catch {
    $result.status='rejected'; $result.error=$_.Exception.Message
    [Console]::Error.WriteLine($result.error)
} finally {
    if ($observer) { $observer.Dispose() }
    if ($client) { $client.Dispose() }
    if ($process -and -not $process.HasExited) {
        $null=$process.CloseMainWindow()
        if (-not $process.WaitForExit(10000)) { $process.Kill(); $process.WaitForExit() }
    }
    try {
        $after=Get-TreeHash $runtime; Assert-Installation $after
        $after | ConvertTo-Json -Depth 5 | Set-Content (Join-Path $root 'installation-after.json')
        if ((Get-FileHash $saveSource -Algorithm SHA256).Hash.ToLowerInvariant() -ne $saveHash) { throw 'Original save changed' }
        Get-ExternalState | ConvertTo-Json -Depth 10 | Set-Content (Join-Path $root 'external-after.json')
        Get-FirewallState | ConvertTo-Json -Depth 10 | Set-Content (Join-Path $root 'firewall-after.json')
    } catch { $result.status='rejected'; $result.isolation_error=$_.Exception.Message }
    $result.finished_utc=[DateTime]::UtcNow.ToString('o')
    $result | ConvertTo-Json -Depth 10 | Set-Content -LiteralPath (Join-Path $root 'result.json') -Encoding UTF8
}
if ($result.status -ne 'dumped') { exit 2 }
Write-Output ('Frame dump ready for WSL encoding: ' + $root)
