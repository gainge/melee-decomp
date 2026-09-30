param([ValidatePattern('^[a-z0-9-]+$')][string]$Trial = 'paired-01', [ValidateSet(0)][int]$Count = 0, [ValidateSet('Boot','Endpoint','Calibration')][string]$Observation = 'Endpoint', [ValidateRange(0,500)][int]$PauseMs = 0, [switch]$Connected, [switch]$FixedRTC, [ValidateSet('Continue','Step')][string]$AdvanceMode = 'Continue', [ValidateSet(0,1)][int]$CPUCore = 1, [ValidatePattern('^[a-z0-9-]+\.dtm$')][string]$MovieName = 'pichu-gecko-delay-v1.dtm', [ValidateRange(30,900)][int]$MaxSeconds = 600, [ValidateRange(60,120)][int]$StopWaitSeconds = 120)
$ErrorActionPreference = 'Stop'
$repo = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..\..'))
$root = Join-Path $repo ('research\target-test\local\gdb-r21\' + $Trial)
if (Test-Path $root) { throw 'Preserve prior evidence: choose a new trial name' }
$source = 'C:\Users\gaing\Desktop\Gaming\dolphin-master-5.0-21460-x64\Dolphin-x64'
$iso = 'C:\Users\gaing\Desktop\Gaming\ISOs\Super Smash Bros. Melee (USA) (v1.02).iso'
$port = 55121
if (@(Get-Process Dolphin -ErrorAction SilentlyContinue).Count -ne 0) { throw 'Existing Dolphin process: reconcile before launching another trial' }
if (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue) { throw 'Probe port occupied' }
New-Item -ItemType Directory -Path $root | Out-Null
. (Join-Path $PSScriptRoot 'r21_stable_support_v1.ps1')
$process=$null
Progress 'preparing'
$runtime=Join-Path $repo 'research\target-test\local\dolphin-stable\5.0-21460-7a9841c8'
$installationManifest=($runtime+'.json')
$pinnedExeHash='7a9841c862e076403edce5ca13d8ff985a70a80293baa38c825d22c685b157d2'
if (-not (Test-Path $runtime)) {
    if ((Get-FileHash (Join-Path $source 'Dolphin.exe') -Algorithm SHA256).Hash.ToLower() -ne $pinnedExeHash) { throw 'Source Dolphin identity mismatch' }
    New-Item -ItemType Directory -Path $runtime -Force | Out-Null
    Get-ChildItem -LiteralPath $source | Where-Object { $_.Name -notin @('User','portable.txt') } | Copy-Item -Destination $runtime -Recurse
    R21-TreeHash $runtime | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath $installationManifest -Encoding ASCII
}
if (-not (Test-Path $installationManifest)) { throw 'Stable installation manifest missing; preserve and investigate' }
$stableBefore=R21-TreeHash $runtime
$pinnedManifest=Get-Content -LiteralPath $installationManifest -Raw | ConvertFrom-Json
if ($stableBefore.Count -ne @($pinnedManifest.PSObject.Properties).Count) { throw 'Stable installation file count changed' }
foreach ($key in $stableBefore.Keys) { if ($stableBefore[$key] -ne $pinnedManifest.$key) { throw ('Stable installation changed: '+$key) } }
if ($stableBefore['Dolphin.exe'] -ne $pinnedExeHash) { throw 'Stable Dolphin identity mismatch' }
Copy-Item -LiteralPath $installationManifest -Destination (Join-Path $root 'installation-before.json')
Copy-Item -LiteralPath $PSCommandPath -Destination (Join-Path $root 'executed-runner.ps1')
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'r21_stable_support_v1.ps1') -Destination (Join-Path $root 'executed-support.ps1')
$user = Join-Path $root 'User'
$work=Join-Path $root 'work';$trialTemp=Join-Path $root 'temp'
New-Item -ItemType Directory -Path $work,$trialTemp -Force | Out-Null
$config = Join-Path $user 'Config'
New-Item -ItemType Directory -Path $config -Force | Out-Null
@"
[General]
GDBPort = $port
[AutoUpdate]
UpdateTrack =
[Analytics]
Enabled = False
PermissionAsked = True
[Interface]
ConfirmStop = False
UsePanicHandlers = False
PauseOnFocusLost = False
[Input]
BackgroundInput = True
[Core]
CPUThread = False
CPUCore = $CPUCore
DSPHLE = True
EnableCheats = True
SkipIPL = True
SIDevice0 = 6
SIDevice1 = 0
SIDevice2 = 0
SIDevice3 = 0
SlotA = 255
SlotB = 255
EmulationSpeed = 1.0
GFXBackend = D3D
"@ | Set-Content -LiteralPath (Join-Path $config 'Dolphin.ini') -Encoding ASCII
"[GCPad1]`nDevice =" | Set-Content -LiteralPath (Join-Path $config 'GCPadNew.ini') -Encoding ASCII
if ($Connected) { Add-Content -LiteralPath (Join-Path $config 'GCPadNew.ini') -Value 'Options/Always Connected = True' -Encoding ASCII }
if ($FixedRTC) { Add-Content -LiteralPath (Join-Path $config 'Dolphin.ini') -Value "EnableCustomRTC = True`nCustomRTCValue = 0x386d4380" -Encoding ASCII }
$saveSource=Join-Path $repo 'research\target-test\local\gdb-r21\route-aligned-02\User\GC\MemoryCardA.USA.raw'
$saveHash=(Get-FileHash $saveSource -Algorithm SHA256).Hash.ToLower()
if ($saveHash -ne '9916bf4ab777523b361be12ef0914529ff7e507353718d0f3d8d7fc2965f782d') { throw 'Original save identity mismatch' }
$gc=Join-Path $user 'GC';New-Item -ItemType Directory -Path $gc -Force | Out-Null
$card=Join-Path $gc 'MemoryCardA.USA.raw';Copy-Item -LiteralPath $saveSource -Destination $card
$ini=Join-Path $config 'Dolphin.ini'
$text=(Get-Content -LiteralPath $ini -Raw).Replace('SlotA = 255','SlotA = 1')
Set-Content -LiteralPath $ini -Value ($text+"`nMemcardAPath = "+$card) -Encoding ASCII
Add-Content -LiteralPath $ini -Value "`n[DSP]`nBackend = No Audio Output" -Encoding ASCII
# User GameSettings are independent of Dolphin.ini and must be enabled by name.
$gameSettings=Join-Path $user 'GameSettings'
New-Item -ItemType Directory -Path $gameSettings | Out-Null
@"
[Gecko]
`$Boot to Break the Targets
041BFA20 3860000F
[Gecko_Enabled]
`$Boot to Break the Targets
"@ | Set-Content -LiteralPath (Join-Path $gameSettings 'GALE01.ini') -Encoding ASCII
Copy-Item -LiteralPath $gameSettings -Destination (Join-Path $root 'initial-game-settings') -Recurse
Copy-Item -LiteralPath $config -Destination (Join-Path $root 'initial-config') -Recurse
$movieSource=Join-Path (Join-Path $repo 'research\target-test\local\gdb-r21') $MovieName
$movie=Join-Path $root 'input.dtm'
Copy-Item -LiteralPath $movieSource -Destination $movie
$events = New-Object 'System.Collections.Generic.List[object]'
$result = [ordered]@{ status='running'; scope='Bounded Gecko boot feasibility: CSS and successful Pichu completion'; pause_ms=$PauseMs; connected_requested=[bool]$Connected; fixed_rtc=[bool]$FixedRTC; advance_mode=$AdvanceMode; cpu_core=$CPUCore; cpu_thread=$false; debugger_cli=$true; port=$port; initial_save_sha256=$saveHash; movie_sha256=(Get-FileHash $movie -Algorithm SHA256).Hash.ToLower(); samples=@(); dolphin_sha256=(Get-FileHash (Join-Path $runtime 'Dolphin.exe') -Algorithm SHA256).Hash.ToLower(); script_sha256=(Get-FileHash $PSCommandPath -Algorithm SHA256).Hash.ToLower() }
$result.schema_version=2
$result.runner_version='gecko-boot-v5'
$result.audio_backend_requested='No Audio Output'
$result.stop_condition=if($Observation -eq 'Boot'){'first_btt_css_readiness'}else{'successful_result_export'}
$result.save_fixture='route-aligned-02/User/GC/MemoryCardA.USA.raw (retained post-run card)'
$result.gecko_code='041BFA20 3860000F'
$result.enable_cheats=$true
$result.game_settings_sha256=(Get-FileHash (Join-Path $gameSettings 'GALE01.ini') -Algorithm SHA256).Hash.ToLower()
$result.observation=$Observation
$result.terminal_samples=@()
$result.terminal_points=@()
$result.export_points=@()
$result.prefix_event_end=$null
$result.stable_executable=(Join-Path $runtime 'Dolphin.exe')
$result.user_directory=$user
$result.working_directory=$work
$result.temp_directory=$trialTemp
$result.support_sha256=(Get-FileHash (Join-Path $root 'executed-support.ps1') -Algorithm SHA256).Hash.ToLower()
$result.background_settings=@{PauseOnFocusLost=$false;BackgroundInput=$true}
$result.autoupdate_track=''
$result.operator_prompt_policy='Leave any firewall prompt untouched; no UI input or firewall mutation by probe'
$result.launch_arguments=('-d -u "'+$user+'" -e "'+$iso+'" -m "'+$movie+'"')
$result.tick_budget=$Count
# Stop condition is recorded above from Observation.
$result.first_hud_tick=$null
$result.first_timer_tick=$null
$result.stop_wait_seconds=$StopWaitSeconds
$result.started_utc=[DateTime]::UtcNow.ToString('o')
$process=$null; $client=$null; $stream=$null; $attemptDeadline=$null; $diagnosing=$false
function Read-Byte {
    if ($attemptDeadline -and -not $diagnosing) {
        $remaining=($attemptDeadline-[DateTime]::UtcNow).TotalMilliseconds
        if ($remaining -le 0) { throw 'Overall navigation deadline exceeded' }
        $stream.ReadTimeout=[int][Math]::Max(1,[Math]::Min(1000*$StopWaitSeconds,$remaining))
    }
    $v=$stream.ReadByte()
    if ($v -lt 0) { throw 'RSP connection closed' }
    return $v
}
function Receive-Packet {
    do { $v=Read-Byte; if ($v -eq 45) { throw 'RSP negative acknowledgment' } } while ($v -ne 36)
    $body=''; $checksum=0
    while (($v=Read-Byte) -ne 35) {
        if ($body.Length -ge 10000) { throw 'RSP oversized packet' }
        $body += [char]$v; $checksum=($checksum+$v)%256
    }
    $hex=([string][char](Read-Byte))+([string][char](Read-Byte))
    if ([Convert]::ToInt32($hex,16) -ne $checksum) { throw 'RSP checksum mismatch' }
    $stream.WriteByte(43)
    $events.Add(@{direction='receive';body=$body;utc=[DateTime]::UtcNow.ToString('o')})
    return $body
}
function Request([string]$body) {
    $checksum=0; foreach ($v in [Text.Encoding]::ASCII.GetBytes($body)) { $checksum=($checksum+$v)%256 }
    $packet='$'+$body+'#'+$checksum.ToString('x2')
    $bytes=[Text.Encoding]::ASCII.GetBytes($packet);$stream.Write($bytes,0,$bytes.Length)
    $events.Add(@{direction='send';body=$body;utc=[DateTime]::UtcNow.ToString('o')})
    return Receive-Packet
}
function Expect-OK([string]$body) { if ((Request $body) -ne 'OK') { throw ('RSP request rejected: '+$body) } }
function Memory([string]$address,[int]$length) {
    $reply=Request ('m'+$address+','+$length.ToString('x'))
    if ($reply -notmatch '^[0-9a-fA-F]+$' -or $reply.Length -ne 2*$length) { throw 'Invalid memory response' }
    return $reply.ToLower()
}

function Read-Rng {
    $pointer=Memory '804d5f94' 4
    $address=[Convert]::ToUInt32($pointer,16)
    if ($address -lt 2147483648 -or $address -gt 2172649468 -or $address%4 -ne 0) { throw 'Invalid RNG pointer' }
    return Memory $pointer 4
}
function Check-Stop([string]$pc,[string]$code) {
    $actual=Request 'p40'
    if ($actual.ToLower() -ne $pc -or (Memory $pc 4) -ne $code) { throw ('Wrong breakpoint/code at '+$pc+': '+$actual) }
}
function Move-To([string]$old,[string]$next) {
    Expect-OK ('Z0,'+$next+',4')
    Expect-OK ('z0,'+$old+',4')
    if ($AdvanceMode -eq 'Step') {
        $stepReply=Request 's'
        if ($stepReply -notmatch '^T05') { throw 'Single-step did not stop' }
    }
    $reply=Request 'c'
    if ($reply -notmatch '^T05') { throw ('Unexpected continue reply: '+$reply) }
}
function Capture-Gameplay {
    $row=@{player=(Memory '80453080' 16);stage=(Memory '8049e750' 4);targets=(Memory '8049ed9a' 4);match=(Memory '8046b6a0' 48)}
    if ($row.player.Substring(0,16) -ne '0000000200000018' -or $row.stage -ne '00000038' -or $row.targets -ne '000a000a') { throw 'Wrong active Pichu/course/targets' }
    $transformed=[Convert]::ToUInt32($row.player.Substring(24,2),16)
    if ($transformed -gt 1) { throw 'Invalid transformed index' }
    $row.entity_address=([long](2152018224+4*$transformed)).ToString('x')
    $row.gobj_pointer=Memory $row.entity_address 4
    $gobj=[Convert]::ToUInt32($row.gobj_pointer,16)
    if ($gobj -lt 2147483648 -or $gobj+56 -gt 2172649472 -or $gobj%4) { throw 'Invalid GObj bounds' }
    $row.gobj=Memory $row.gobj_pointer 56
    if ($row.gobj.Substring(0,4) -ne '0004' -or $row.gobj.Substring(14,2) -ne '04') { throw 'Wrong GObj classifier/userdata kind' }
    $row.fighter_pointer=$row.gobj.Substring(88,8)
    $fighter=[Convert]::ToUInt32($row.fighter_pointer,16)
    if ($fighter -lt 2147483648 -or $fighter+9196 -gt 2172649472 -or $fighter%4) { throw 'Invalid fighter bounds' }
    $row.fighter_header=Memory $row.fighter_pointer 16
    if ($row.fighter_header.Substring(0,8) -ne $row.gobj_pointer -or $row.fighter_header.Substring(8,8) -ne '00000017' -or $row.fighter_header.Substring(24,2) -ne '00') { throw 'Wrong fighter backlink/kind/player id' }
    $row.fighter=@{kind=$row.fighter_header.Substring(8,8);action=(Memory ([long]($fighter+16)).ToString('x') 4);position=(Memory ([long]($fighter+176)).ToString('x') 12);velocity=(Memory ([long]($fighter+128)).ToString('x') 12);animation=(Memory ([long]($fighter+2196)).ToString('x') 4);controller=(Memory ([long]($fighter+1562)).ToString('x') 1)}
    if ($row.fighter.controller -ne '00') { throw 'Wrong fighter controller' }
    $row.control=@{flags=(Memory ([long]($fighter+8728)).ToString('x') 16);input=(Memory ([long]($fighter+1568)).ToString('x') 80);input_callback=(Memory ([long]($fighter+8604)).ToString('x') 4)}
    return $row
}

function Stock-Stats { return (Memory '80453108' 8) }
function Capture-Point([string]$label,[string]$pc,[string]$word) {
    $start=$events.Count;Check-Stop $pc $word
    $point=@{label=$label;pc=$pc;r3=(Request 'p3');lr=(Request 'p43');counters=(Memory '80479d58' 12);route=(Memory '80479d30' 6);match=(Memory '8046b6a0' 48);stock_stats=(Stock-Stats);targets=(Memory '8049ed9a' 4)}
    $point.event_range=@($start,$events.Count);$result.terminal_points+=$point
    Progress 'terminal_point' ($label+' '+$point.counters+' '+$point.match.Substring(0,18)) -WindowState
    return $point
}
function Read-Block([long]$address,[int]$length) {
    if($address%4 -ne 0 -or $address -lt 2147483648 -or $address+$length -gt 2172649472){throw 'Invalid result bounds'}
    $bytes=''
    for($off=0;$off -lt $length;$off+=1024){$bytes+=(Memory ($address+$off).ToString('x') ([Math]::Min(1024,$length-$off)))}
    return $bytes
}
function Capture-Export([string]$label,[string]$pc,[string]$word,[long]$pointer) {
    $start=$events.Count;Check-Stop $pc $word
    $point=@{label=$label;pc=$pc;pointer=$pointer.ToString('x');counters=(Memory '80479d58' 12);route=(Memory '80479d30' 6);match=(Memory '8046b6a0' 48);stock_stats=(Stock-Stats);targets=(Memory '8049ed9a' 4);master=(Memory '804c1fac' 272);copy=(Memory '804c20bc' 272);game=(Memory '804c21cc' 272);rng=(Read-Rng);exit_info=(Read-Block $pointer 8840)}
    $point.event_range=@($start,$events.Count);$result.export_points+=$point
    if($point.exit_info.Substring(32,2) -ne '06'){throw 'Export is not successful target completion'}
    if($point.exit_info.Substring(40,8) -ne $point.match.Substring(72,8)){throw 'Exported frame count differs from stopped match timer'}
    Progress 'export_point' ($label+' frames='+$point.exit_info.Substring(40,8)) -WindowState
    return $point
}
$movieBytes=[IO.File]::ReadAllBytes($movie)
if ($movieBytes[12] -ne 0 -or $movieBytes[137] -ne 0) { throw 'Require cold DTM with external runtime config' }
if ($CPUCore -ne 1 -or -not $Connected -or -not $FixedRTC -or $AdvanceMode -ne 'Continue') { throw 'Require retained runtime settings' }

try {
    R21-ExternalState | ConvertTo-Json -Depth 10 | Set-Content -LiteralPath (Join-Path $root 'external-before.json') -Encoding ASCII
    R21-FirewallState | ConvertTo-Json -Depth 10 | Set-Content -LiteralPath (Join-Path $root 'firewall-before.json') -Encoding ASCII
    Progress 'launch_requested' $result.stable_executable -WindowState
    $priorTemp=$env:TEMP;$priorTmp=$env:TMP
    try {
        $env:TEMP=$trialTemp;$env:TMP=$trialTemp
        $process=Start-Process -FilePath $result.stable_executable -WorkingDirectory $work -ArgumentList $result.launch_arguments -PassThru
    } finally { $env:TEMP=$priorTemp;$env:TMP=$priorTmp }
    Progress 'process_started' $process.Id -WindowState
    $result.process_id=$process.Id
    $deadline=[DateTime]::UtcNow.AddSeconds(30)
    do {
        $listeners=@(Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue)
        if ($listeners.Count -gt 0) {
            if (@($listeners | Where-Object {$_.OwningProcess -ne $process.Id}).Count -gt 0) { throw 'Listener not owned by this trial' }
            $result.listener_before_connect=@($listeners | Select-Object LocalAddress,LocalPort,OwningProcess,State)
            Progress 'listener_observed' ($result.listener_before_connect | ConvertTo-Json -Compress) -WindowState
        }
        if ($listeners.Count -eq 0) { Start-Sleep -Milliseconds 200;continue }
        $client=New-Object Net.Sockets.TcpClient
        try { $client.Connect('127.0.0.1',$port); $client.NoDelay=$true; break } catch { $client.Dispose(); Start-Sleep -Milliseconds 200 }
    } while ([DateTime]::UtcNow -lt $deadline -and -not $process.HasExited)
    if (-not $client.Connected) { throw 'No debugger connection within 30 seconds' }
    if (-not $result.listener_before_connect) { throw 'Listener bind address not captured before connection' }
    $result.debugger_connection=@{local=[string]$client.Client.LocalEndPoint;remote=[string]$client.Client.RemoteEndPoint}
    Progress 'debugger_connected' $result.debugger_connection.remote -WindowState
    $stream=$client.GetStream();$stream.ReadTimeout=30000;$stream.WriteTimeout=5000
    $result.initial_stop=Request '?'
    $result.initial_pc=Request 'p40'
    $stream.ReadTimeout=60000
    $attemptDeadline=[DateTime]::UtcNow.AddSeconds($MaxSeconds)
    $result.max_navigation_seconds=$MaxSeconds
    # First readiness call occurs after Target Test CSS initialization.
    Expect-OK 'Z0,80263250,4'
    $reply=Request 'c'
    Check-Stop '80263250' '880db652'
    $result.css=@{route=(Memory '80479d30' 6); flags=(Memory '804d6cec' 16); patch=(Memory '801bfa20' 4); counters=(Memory '80479d58' 12); rng=(Read-Rng); observed_utc=[DateTime]::UtcNow.ToString('o')}
    if ($result.css.route -ne '0f0f28000000' -or $result.css.patch -ne '3860000f' -or $result.css.flags.Substring(18,2) -ne '01') { throw 'Boot patch or BTT CSS identity mismatch' }
    Progress 'gecko_btt_css_observed' $result.css.route -WindowState
    $result.status='gecko_btt_css_observed'
    if ($Observation -in @('Endpoint','Calibration')) {
        Move-To '80263250' '80263264'
        Check-Stop '80263264' '880db657'
        $result.css_start=@{flags=(Memory '804d6cec' 16); doors=(Memory '803f0dfc' 144); cursor_pointer=(Memory '804a0bc0' 4); observed_utc=[DateTime]::UtcNow.ToString('o')}
        $result.css_start.cursor=Memory $result.css_start.cursor_pointer 20
        if ($result.css_start.flags.Substring(22,2) -ne '01' -or $result.css_start.doors.Substring(28,2) -ne '12') { throw 'Start did not select ready Pichu (CSS icon18)' }
        Progress 'pichu_css_start_observed' $result.css_start.cursor -WindowState
        Move-To '80263264' '801b6428'
        Check-Stop '801b6428' '7c0802a6'
        $result.course_setup=Memory '80479d30' 6
        # Course setup entry precedes fighter initialization; observe the first gameplay tick.
        Move-To '801b6428' '801a4de8'
        Check-Stop '801a4de8' '4be74af9'
        $result.gameplay=Capture-Gameplay
        $result.gameplay.rng=Read-Rng
        $result.gameplay.observed_utc=[DateTime]::UtcNow.ToString('o')
        Progress 'pichu_course_observed' $result.gameplay.stage -WindowState
        if ($Observation -eq 'Calibration') {
            $result.stop_condition='first_three_gameplay_input_transitions'
            $result.input_transitions=@()
            Expect-OK 'Z0,80377538,4'
            Expect-OK 'z0,801a4de8,4'
            $previous='000000000000'
            for ($n=0; $n -lt 1000; $n++) {
                $stop=Request 'c'
                if ($stop -notmatch '^T05') { throw 'Unexpected calibration stop' }
                $lib=Memory '804c1f78' 12
                $read=[Convert]::ToUInt32($lib.Substring(2,2),16)
                $slots=[Convert]::ToUInt32($lib.Substring(0,2),16)
                $pointer=[Convert]::ToUInt32($lib.Substring(16,8),16)
                if ($slots -eq 0 -or $read -ge $slots -or $pointer -lt 2147483648 -or $pointer+48*$slots -gt 2172649472) { throw 'Invalid raw input queue' }
                $raw=Memory ([long]($pointer+48*$read)).ToString('x') 12
                $prefix=$raw.Substring(0,12)
                if ($prefix -ne $previous) {
                    $counters=Memory '80479d58' 12
                    $row=@{tick=([Convert]::ToUInt32($counters.Substring(0,8),16)+1);counters_before=$counters;raw=$raw;gameplay=(Capture-Gameplay);rng=(Read-Rng)}
                    $result.input_transitions+=$row
                    Progress 'input_transition' ($row.tick.ToString()+' '+$prefix) -WindowState
                    $previous=$prefix
                    if ($result.input_transitions.Count -ge 3) { break }
                }
                $stop=Request 's'
                if ($stop -notmatch '^T05') { throw 'Calibration single step failed' }
            }
            if ($result.input_transitions.Count -ne 3) { throw 'Did not observe three input transitions' }
            $result.status='gecko_input_offset_measured'
        } else {
        Move-To '801a4de8' '8016e9c8'
        $point=Capture-Point 'vs_exit_entry' '8016e9c8' '7c0802a6'
        $exitPointer=[Convert]::ToUInt32($point.r3,16)
        Move-To '8016e9c8' '8016ea38'
        $export=Capture-Export 'after_result_generation' '8016ea38' '387e000c' $exitPointer
        $result.status='gecko_pichu_success_export_observed'
        }

    }

} catch {
    $result.status='rejected';$result.error=$_.Exception.Message; Progress 'rejected' $result.error -WindowState
    $diagnosing=$true
    if ($stream) {
        try {
            $stream.ReadTimeout=5000;$stream.WriteByte(3)
            $result.timeout_interrupt=Receive-Packet
            $response=Request 'm80479d30,6'
            for ($j=0;$j -lt 4 -and $response -notmatch '^[0-9a-fA-F]{12}$';$j++) {
                if ($response -ne '' -and $response -notmatch '^T') { throw 'Unexpected diagnostic packet' }
                $response=Receive-Packet
            }
            if ($response -notmatch '^[0-9a-fA-F]{12}$') { throw 'No diagnostic route' }
            $result.failure_route=$response
            # Interrupt may enqueue additional asynchronous packets; retain only its stop reply.
            # Do not mistake subsequent unaligned responses for register/memory data.
        } catch { $result.diagnostic_error=$_.Exception.Message }
    }
}
finally {
    if ($client) { $client.Dispose() }
    if ($process -and -not $process.HasExited) {
        $null=$process.CloseMainWindow()
        if (-not $process.WaitForExit(5000)) { $process.Kill();$process.WaitForExit() }
    }
    Progress 'runtime_closed' ($null -eq $process -or $process.HasExited) -WindowState
    try {
        $stableAfter=R21-TreeHash $runtime
        $stableAfter | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath (Join-Path $root 'installation-after.json') -Encoding ASCII
        $result.stable_installation_unchanged=($stableBefore.Count -eq $stableAfter.Count)
        foreach ($key in $stableBefore.Keys) { if ($stableBefore[$key] -ne $stableAfter[$key]) { $result.stable_installation_unchanged=$false } }
        R21-ExternalState | ConvertTo-Json -Depth 10 | Set-Content -LiteralPath (Join-Path $root 'external-after.json') -Encoding ASCII
        R21-FirewallState | ConvertTo-Json -Depth 10 | Set-Content -LiteralPath (Join-Path $root 'firewall-after.json') -Encoding ASCII
        $result.original_save_sha256_after=(Get-FileHash $saveSource -Algorithm SHA256).Hash.ToLower()
        if (-not $result.stable_installation_unchanged -or $result.original_save_sha256_after -ne $saveHash) { $result.status='rejected';$result.error='Installation or original save changed' }
    } catch { $result.isolation_diagnostic_error=$_.Exception.Message;$result.status='rejected' }
    $result.finished_utc=[DateTime]::UtcNow.ToString('o')
    $result.runtime_closed=($null -eq $process -or $process.HasExited)
    $events | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath (Join-Path $root 'rsp-events.json') -Encoding ASCII
    $result | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath (Join-Path $root 'result.json') -Encoding ASCII
}
Progress 'result_saved' $result.status
if ($result.status -notin @('gecko_btt_css_observed','gecko_pichu_success_export_observed','gecko_input_offset_measured')) { exit 2 }
