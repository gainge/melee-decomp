param([ValidatePattern('^[a-z0-9-]+$')][string]$Trial = 'dtm-gameplay-01', [ValidatePattern('^[a-z0-9-]+$')][string]$CaseName = 'pichu11-95', [ValidateRange(1,10000)][int]$Count = 10000, [ValidateSet('Core','Input')][string]$Observation = 'Input', [ValidateRange(30,7200)][int]$MaxSeconds = 1800, [ValidateRange(60,120)][int]$StopWaitSeconds = 120, [ValidatePattern('^[a-z0-9-]+[.]json$')][string]$DiagnosticRequest = 'phase4-diagnostic.json')
$Connected=$true; $CPUCore=1
$ErrorActionPreference = 'Stop'
$repo = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..\..'))
$root = Join-Path $repo ('research\target-test\local\captures\' + $Trial)
if (Test-Path $root) { throw 'Preserve prior evidence: choose a new trial name' }
$source = 'C:\Users\gaing\Desktop\Gaming\dolphin-master-5.0-21460-x64\Dolphin-x64'
$iso = 'C:\Users\gaing\Desktop\Gaming\ISOs\Super Smash Bros. Melee (USA) (v1.02).iso'
$port = 55121
if (@(Get-Process Dolphin -ErrorAction SilentlyContinue).Count -ne 0) { throw 'Existing Dolphin process: reconcile before launching another trial' }
if (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue) { throw 'Probe port occupied' }
New-Item -ItemType Directory -Path $root | Out-Null
. (Join-Path $PSScriptRoot 'dolphin_support_v1.ps1')
$process=$null
Progress 'preparing'
$runtime=Join-Path $repo 'research\target-test\local\dolphin-stable\5.0-21460-7a9841c8'
$installationManifest=($runtime+'.json')
$pinnedExeHash='7a9841c862e076403edce5ca13d8ff985a70a80293baa38c825d22c685b157d2'
if (-not (Test-Path $runtime)) {
    if ((Get-FileHash (Join-Path $source 'Dolphin.exe') -Algorithm SHA256).Hash.ToLower() -ne $pinnedExeHash) { throw 'Source Dolphin identity mismatch' }
    New-Item -ItemType Directory -Path $runtime -Force | Out-Null
    Get-ChildItem -LiteralPath $source | Where-Object { $_.Name -notin @('User','portable.txt') } | Copy-Item -Destination $runtime -Recurse
    Get-TreeHash $runtime | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath $installationManifest -Encoding ASCII
}
if (-not (Test-Path $installationManifest)) { throw 'Stable installation manifest missing; preserve and investigate' }
$stableBefore=Get-TreeHash $runtime
$pinnedManifest=Get-Content -LiteralPath $installationManifest -Raw | ConvertFrom-Json
if ($stableBefore.Count -ne @($pinnedManifest.PSObject.Properties).Count) { throw 'Stable installation file count changed' }
foreach ($key in $stableBefore.Keys) { if ($stableBefore[$key] -ne $pinnedManifest.$key) { throw ('Stable installation changed: '+$key) } }
if ($stableBefore['Dolphin.exe'] -ne $pinnedExeHash) { throw 'Stable Dolphin identity mismatch' }
Copy-Item -LiteralPath $installationManifest -Destination (Join-Path $root 'installation-before.json')
Copy-Item -LiteralPath $PSCommandPath -Destination (Join-Path $root 'executed-runner.ps1')
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'dolphin_support_v1.ps1') -Destination (Join-Path $root 'executed-support.ps1')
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
# Active movie recordingStartTime is the clock source; no CustomRTC override.
$saveSource=Join-Path $repo 'research\target-test\local\captures\route-aligned-02\User\GC\MemoryCardA.USA.raw'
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
$requestPath=Join-Path $repo ('research\target-test\local\phase3\'+$CaseName+'\capture-request.json')
$captureRequest=Get-Content -LiteralPath $requestPath -Raw | ConvertFrom-Json
# v1 requests predate expected_setup and were only issued for Pichu on Pichu's course.
if ($captureRequest.schema -eq 'btt.capture-request.v1') {
    if ($captureRequest.character -ne 'pichu') { throw 'Capture request v1 is Pichu-only' }
    $expectedSetup=[pscustomobject]@{selection=24;fighter=23;stage=56;costume=0}
} elseif ($captureRequest.schema -eq 'btt.capture-request.v2') { $expectedSetup=$captureRequest.expected_setup
} else { throw 'Unknown capture request' }
function Local-Path([string]$path) {
    if($path -match '^/mnt/([a-z])/(.*)$') { return ($Matches[1]+':\'+$Matches[2].Replace('/','\')) }
    return $path
}
foreach($artifact in $captureRequest.artifacts) {
    $path=Local-Path $artifact.path
    if((Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash.ToLower() -ne $artifact.sha256) { throw ('Artifact hash mismatch: '+$artifact.role) }
}
$movieSource=Local-Path ($captureRequest.artifacts | Where-Object {$_.role -eq 'movie'}).path
Copy-Item $requestPath (Join-Path $root 'capture-request.json')
$observerSource=Join-Path $PSScriptRoot 'dtm_movie_observer_v1.cs'
Copy-Item $observerSource (Join-Path $root 'executed-observer.cs')
Add-Type -Path $observerSource
$observer=$null
$script:observeProduction=$false;$script:eventSequence=0
$movie=Join-Path $root 'input.dtm'
Copy-Item -LiteralPath $movieSource -Destination $movie
$events = New-Object 'System.Collections.Generic.List[object]'
$result = [ordered]@{ status='running'; scope='Four-port DTM startup and completed gameplay boundaries; qualification is performed separately';  connected_requested=[bool]$Connected;   cpu_core=$CPUCore; cpu_thread=$false; debugger_cli=$true; port=$port; initial_save_sha256=$saveHash; movie_sha256=(Get-FileHash $movie -Algorithm SHA256).Hash.ToLower(); samples=@(); dolphin_sha256=(Get-FileHash (Join-Path $runtime 'Dolphin.exe') -Algorithm SHA256).Hash.ToLower(); script_sha256=(Get-FileHash $PSCommandPath -Algorithm SHA256).Hash.ToLower() }
$result.schema_version=2
$result.runner_version='dtm-diagnostics-v5'
$result.capture_request_schema=$captureRequest.schema
$result.audio_backend_requested='No Audio Output'
$result.stop_condition='first_gameplay_tick'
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
$result.tick_budget=0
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
# Diagnostic stops share the production observer; no movie/input rewriting.
function Move-To([string]$old,[string]$next) {
    Expect-OK ('Z0,'+$next+',4')
    Expect-OK ('z0,'+$old+',4')
    $reply=Request 'c'
    while($true) {
        if($reply -notmatch '^T05') { throw ('Unexpected continue reply: '+$reply) }
        $pc=(Request 'p40').ToLower()
        if($pc -eq $next){break}
        if($script:observeProduction -and $pc -eq '80376a28') {
            Check-Stop '80376a28' '2c1e0000'
            $stack=[Convert]::ToInt64((Request 'p1'),16)
            $script:eventSequence++
            $result.raw_productions.Add(@{sequence=$script:eventSequence;movie=(Observe-Movie);raw=(Memory ($stack+44).ToString('x') 48);pad_lib=(Memory '804c1f78' 52);origin=(Memory '804a89b0' 48)})
        } elseif($script:diagnosticActive -and (Diagnostic-Stop $pc)) {
        } else { throw ('Unexpected diagnostic stop '+$pc) }
        Expect-OK ('z0,'+$pc+',4')
        $step=Request 's'
        if($step -notmatch '^T05') { throw 'Unexpected observer single-step reply' }
        if($pc -eq '80376a28' -or $script:hooks.ContainsKey($pc) -or @($script:returns | Where-Object {$_.address -eq $pc}).Count) {
            Expect-OK ('Z0,'+$pc+',4')
        }
        $reply=Request 'c'
    }
}
function Seed { return [Convert]::ToUInt32((Read-Rng),16) }
function Capture-CSS {
    $row=@{route=(Memory '80479d30' 6);flags=(Memory '804d6cec' 16);doors=(Memory '803f0dfc' 144);cursor_pointer=(Memory '804a0bc0' 4);model_pointer=(Memory '804a0bd0' 4);copy=(Memory '804c20bc' 68);rng=(Seed)}
    $row.cursor=Memory $row.cursor_pointer 20
    $row.model=Memory $row.model_pointer 24
    return $row
}
function Capture-Gameplay {
    $row=@{player=(Memory '80453080' 16);stage=[Convert]::ToUInt32((Memory '8049e750' 4),16);targets=(Memory '8049ed9a' 4);match=(Memory '8046b6a0' 48);rng=(Seed);counters=(Memory '80479d58' 12)}
    $row.ckind=[Convert]::ToUInt32($row.player.Substring(8,8),16)
    if ($row.player.Substring(0,8) -ne '00000002' -or $row.targets -ne '000a000a') { throw 'Wrong human player/initial target counts' }
    $row.targets_initial=10;$row.targets_remaining=10
    $transformed=[Convert]::ToUInt32($row.player.Substring(24,2),16)
    if ($transformed -ne 0) { throw 'Unexpected transformed fighter; 25 CSS profiles only' }
    $row.gobj_pointer=Memory '80453130' 4
    $gobj=[Convert]::ToUInt32($row.gobj_pointer,16)
    if ($gobj -lt 2147483648 -or $gobj+56 -gt 2172649472 -or $gobj%4) { throw 'Invalid GObj bounds' }
    $row.gobj=Memory $row.gobj_pointer 56
    $row.fighter_pointer=$row.gobj.Substring(88,8)
    $fighter=[Convert]::ToUInt32($row.fighter_pointer,16)
    if ($fighter -lt 2147483648 -or $fighter+9196 -gt 2172649472 -or $fighter%4) { throw 'Invalid fighter bounds' }
    $row.fighter_header=Memory $row.fighter_pointer 16
    if ($row.fighter_header.Substring(0,8) -ne $row.gobj_pointer -or $row.fighter_header.Substring(24,2) -ne '00') { throw 'Wrong fighter backlink/player' }
    $row.ftkind=[Convert]::ToUInt32($row.fighter_header.Substring(8,8),16)
    $row.position=Memory ([long]($fighter+176)).ToString('x') 12
    $row.action=Memory ([long]($fighter+16)).ToString('x') 4
    $row.costume=[Convert]::ToUInt32((Memory ([long]($fighter+1561)).ToString('x') 1),16)
    $row.controller=Memory ([long]($fighter+1562)).ToString('x') 1
    if ($row.controller -ne '00') { throw 'Wrong fighter controller' }
    return $row
}
function Require-Value($actual,$expected,[string]$label) {
    if ($actual -ne $expected) { throw ('Profile mismatch '+$label+': expected '+$expected+', got '+$actual) }
}
$movieBytes=[IO.File]::ReadAllBytes($movie)
if($movieBytes[11] -ne 15 -or $movieBytes[12] -ne 0 -or $movieBytes[137] -ne 1) { throw 'Require four-port cold-boot movie with embedded config' }
$result.recording_start_time=[BitConverter]::ToUInt64($movieBytes,129)
$result.capture_request_sha256=(Get-FileHash $requestPath -Algorithm SHA256).Hash.ToLower()
$result.observer_sha256=(Get-FileHash $observerSource -Algorithm SHA256).Hash.ToLower()
$result.game_sha256=(Get-FileHash -LiteralPath $iso -Algorithm SHA256).Hash.ToLower()
$result.game_md5=(Get-FileHash -LiteralPath $iso -Algorithm MD5).Hash.ToLower()
$movieGameMD5=([BitConverter]::ToString($movieBytes[113..128])).Replace('-','').ToLower()
if($result.game_md5 -ne $movieGameMD5){throw 'Movie/game MD5 mismatch'}
$result.embedded_configuration=([BitConverter]::ToString($movieBytes[137..168])).Replace('-','').ToLower()
$result.tick_budget=[Math]::Min($Count,[int]$captureRequest.limits.max_ticks)
$result.stop_condition='terminal_or_explicit_budget'
if($captureRequest.endpoint.kind -eq 'bounded'){$result.tick_budget=[Math]::Min($result.tick_budget,[int]$captureRequest.endpoint.tick)}
function Observe-Movie {
    $state=$observer.Observe()
    if($state[0] -ne 1 -or $state[1] -ne 2) { throw 'Movie exhausted or playback not read-only' }
    return @{read_only=$state[0];play_mode=$state[1];payload_byte=$state[2];vi_frame=$state[3];input_count=$state[4]}
}
function Checked-Address([string]$value,[int]$size) {
    $address=[Convert]::ToInt64($value,16)
    if($address%4 -ne 0 -or $address -lt 2147483648 -or $address+$size -gt 2172649472){throw 'Entity pointer out of bounds'}
    return $address
}
function Capture-Entities {
    $table=Checked-Address (Memory '804d782c' 4) 40
    $current=Memory ($table+36).ToString('x') 4
    $slots=Memory '8049ec64' 84
    $items=New-Object 'System.Collections.Generic.List[object]'
    $seen=@{}
    while($current -ne '00000000') {
        if($seen.ContainsKey($current) -or $items.Count -ge 256){throw 'Cyclic or oversized item list'}
        $seen[$current]=$true
        $address=Checked-Address $current 56
        $gobj=Memory $current 56
        if($gobj.Substring(0,6) -ne '000609' -or $gobj.Substring(14,2) -ne '06'){throw 'Unexpected item GObj type'}
        $item=Checked-Address $gobj.Substring(88,8) 4044
        $header=Memory $item.ToString('x') 88
        if($header.Substring(8,8) -ne $current){throw 'Item entity backlink mismatch'}
        $row=@{header=$header}
        if($header.Substring(32,8) -eq '000000d1') {
            $joint=Memory ($item+3540).ToString('x') 4
            $slot=-1
            for($j=0;$j -lt 21;$j++){if($slots.Substring(8*$j,8) -eq $joint){$slot=199+$j;break}}
            if($slot -lt 199){throw 'Target has no stable stage slot'}
            $row.target_slot=$slot
        }
        $items.Add($row);$current=$gobj.Substring(16,8)
    }
    return ,$items.ToArray()
}

function Capture-Core {
    $gobj=Memory '80453130' 4
    $fighterHex=Memory ([Convert]::ToInt64($gobj,16)+44).ToString('x') 4
    $fighter=[Convert]::ToInt64($fighterHex,16)
    if($fighter -lt 2147483648 -or $fighter+9196 -gt 2172649472) { throw 'Invalid fighter' }
    return @{stage=(Memory '8049e750' 4);targets=(Memory '8049ed9a' 4);match=(Memory '8046b6a0' 48);
        fighter=@{kind=(Memory ($fighter+4).ToString('x') 4);action=(Memory ($fighter+16).ToString('x') 4);position=(Memory ($fighter+176).ToString('x') 12);velocity=(Memory ($fighter+128).ToString('x') 12);animation=(Memory ($fighter+2196).ToString('x') 4)};
        control=@{flags=(Memory ($fighter+8728).ToString('x') 16);input=(Memory ($fighter+1568).ToString('x') 80)};
        collision=(Memory ($fighter+0x6f0).ToString('x') 0x1a0);stock=(Memory '8045310e' 1);
        # dtm-gameplay-v5 first-divergence fields, read for every request so a v5 baseline
        # can be compared; import ignores them against baselines that lack them.
        state=@{facing=(Memory ($fighter+0x2c).ToString('x') 4);air=(Memory ($fighter+0xe0).ToString('x') 16);frame_speed=(Memory ($fighter+0x89c).ToString('x') 4);
            percent=(Memory ($fighter+0x1830).ToString('x') 4);hitlag_frames=(Memory ($fighter+0x195c).ToString('x') 4);jumps=(Memory ($fighter+0x1968).ToString('x') 2);
            command_vars=(Memory ($fighter+0x2200).ToString('x') 16)}}
}

$diagnosticPath=Join-Path $repo ('research\target-test\local\captures\launch-requests\'+$DiagnosticRequest)
$diagnostic=Get-Content -LiteralPath $diagnosticPath -Raw | ConvertFrom-Json
if($diagnostic.schema -ne 'btt.diagnostic-request.v5' -or $diagnostic.profile -notin @('fighter','effects')){throw 'Unknown diagnostic request'}
if($diagnostic.window[0] -lt 1 -or $diagnostic.window[1] -lt $diagnostic.window[0] -or $diagnostic.window[1] -gt $result.tick_budget){throw 'Invalid diagnostic window'}
if($diagnostic.case_request_sha256 -ne (Get-FileHash -LiteralPath $requestPath -Algorithm SHA256).Hash.ToLower()){throw 'Diagnostic case request differs'}
Copy-Item -LiteralPath $diagnosticPath -Destination (Join-Path $root 'diagnostic-request.json')
$result.diagnostic_request_sha256=(Get-FileHash -LiteralPath $diagnosticPath -Algorithm SHA256).Hash.ToLower()
$result.diagnostic_events=New-Object 'System.Collections.Generic.List[object]'
$script:hooks=@{}
$script:returns=New-Object 'System.Collections.Generic.List[object]'
$script:diagnosticActive=$false;$script:diagnosticTick=0;$script:diagnosticOrdinal=0
$allowedHooks=@{'8006a360'='Fighter_procAnim';'8006c80c'='Fighter_procCollPos';'8006d1ec'='Fighter_procCollResolve';'803804f8'='HSD_Rand';'80380528'='HSD_Randf';'800424dc'='mpColl_LoadECB_JObj'}
if($diagnostic.profile -eq 'effects'){$allowedHooks+=@{'8005c9a4'='efLib_particles_proc_main';'8005c9d0'='efLib_particles_proc_aux';'8039ee24'='hsd_8039EE24';'8006744c'='efAsync_QueueProcessDeferred'}}
# Effect-pass context hooks carry no fighter argument; they bracket RNG draws only.
$contextHooks=@('efLib_particles_proc_main','efLib_particles_proc_aux','hsd_8039EE24','efAsync_QueueProcessDeferred')
# Generators family: at entry to each effect pass, the generator list in order
# (with the insertion cursor hsd_804D78F8 as a list index) and every particle
# list. Pointers are reported as list indices: -1 for one outside the list.
function Diagnostic-Generators([string]$symbol) {
    $index=@{};$gen=Memory '804d78fc' 4;$count=0
    while($gen -ne '00000000') {
        if($count -ge 512){throw 'Diagnostic generator list exceeds 512'}
        $address=Checked-Address $gen 0x54
        $raw=Memory $address.ToString('x') 0x54
        $index[$gen]=$count
        $event=Diagnostic-Header 'generators' 'entry' $symbol ('generator:'+$count)
        $event.kind=[Convert]::ToUInt32($raw.Substring(8,8),16)
        $event.random=$raw.Substring(16,8);$event.count=$raw.Substring(24,8)
        $event.has_jobj=($raw.Substring(32,8) -ne '00000000')
        $event.gen_life=[Convert]::ToUInt32($raw.Substring(40,4),16)
        $event.type=[Convert]::ToUInt32($raw.Substring(44,4),16)
        $event.bank=[Convert]::ToUInt32($raw.Substring(48,2),16)
        $event.link=[Convert]::ToUInt32($raw.Substring(50,2),16)
        $event.idnum=[Convert]::ToUInt32($raw.Substring(56,4),16)
        $event.life=[Convert]::ToUInt32($raw.Substring(60,4),16)
        $event.num_child=[Convert]::ToUInt32($raw.Substring(160,8),16)
        $result.diagnostic_events.Add($event)
        $count++;$gen=$raw.Substring(0,8)
    }
    $cursor=Memory '804d78f8' 4
    $event=Diagnostic-Header 'generators' 'entry' $symbol 'generator_cursor'
    $event.generators=$count
    if($cursor -eq '00000000'){$event.cursor=$null}elseif($index.ContainsKey($cursor)){$event.cursor=$index[$cursor]}else{$event.cursor=-1}
    $result.diagnostic_events.Add($event)
    $heads=Memory '804d0908' 64
    for($list=0;$list -lt 16;$list++) {
        $particle=$heads.Substring($list*8,8);$n=0
        while($particle -ne '00000000') {
            if($n -ge 1024){throw 'Diagnostic particle list exceeds 1024'}
            $address=Checked-Address $particle 0x8c
            $raw=Memory $address.ToString('x') 0x8c
            $event=Diagnostic-Header 'generators' 'entry' $symbol ('particle:'+$list+'/'+$n)
            $event.kind=[Convert]::ToUInt32($raw.Substring(8,8),16)
            $event.bank=[Convert]::ToUInt32($raw.Substring(16,2),16)
            $event.idnum=[Convert]::ToUInt32($raw.Substring(60,4),16)
            $event.cmd_ptr=[Convert]::ToUInt32($raw.Substring(72,4),16)
            $event.life=[Convert]::ToUInt32($raw.Substring(84,4),16)
            $owner=$raw.Substring(272,8)
            if($owner -eq '00000000'){$event.generator=$null}elseif($index.ContainsKey($owner)){$event.generator=$index[$owner]}else{$event.generator=-1}
            $result.diagnostic_events.Add($event)
            $n++;$particle=$raw.Substring(0,8)
        }
    }
}
function Diagnostic-Context([string]$symbol,[string]$phase) {
    if($diagnostic.families -contains 'callbacks') {
        $event=Diagnostic-Header 'callbacks' $phase $symbol 'context'
        $result.diagnostic_events.Add($event)
    }
    if(($diagnostic.families -contains 'generators') -and $phase -eq 'entry' -and $symbol -ne 'efAsync_QueueProcessDeferred') {
        Diagnostic-Generators $symbol
    }
}
foreach($hook in $diagnostic.hooks) {
    if($allowedHooks[$hook.address] -ne $hook.symbol){throw 'Unsupported diagnostic hook'}
    $script:hooks[$hook.address]=$hook.symbol
}
function Diagnostic-Header([string]$family,[string]$phase,[string]$symbol,[string]$entity) {
    $script:diagnosticOrdinal++
    return @{diagnostic='btt.diagnostic-event.v1';tick=$script:diagnosticTick;ordinal=$script:diagnosticOrdinal;family=$family;phase=$phase;symbol=$symbol;entity=$entity}
}
function Float-Bits([string]$raw) {
    $values=@();for($n=0;$n -lt $raw.Length;$n+=8){$values+= $raw.Substring($n,8)}
    return ,$values
}
function Diagnostic-Fighter([string]$symbol,[string]$phase,[string]$object) {
    $gobj=Checked-Address $object 48
    $fp=Checked-Address (Memory ($gobj+44).ToString('x') 4) 9196
    $slot=[Convert]::ToUInt32((Memory ($fp+12).ToString('x') 1),16)
    $entity='fighter:'+ $slot
    $action=[Convert]::ToInt32((Memory ($fp+16).ToString('x') 4),16)
    if($diagnostic.families -contains 'callbacks') {
        $event=Diagnostic-Header 'callbacks' $phase $symbol $entity
        $event.action=$action;$result.diagnostic_events.Add($event)
    }
    if(($diagnostic.families -contains 'collision') -and $symbol -ne 'Fighter_procAnim') {
        $event=Diagnostic-Header 'collision' $phase $symbol $entity
        $event.action=$action;$event.position=Float-Bits (Memory ($fp+176).ToString('x') 12)
        $event.velocity=Float-Bits (Memory ($fp+128).ToString('x') 12)
        $event.floor=[Convert]::ToInt32((Memory ($fp+0x6f0+0x14c).ToString('x') 4),16)
        $event.flags=[Convert]::ToUInt32((Memory ($fp+0x6f0+0x134).ToString('x') 4),16)
        $event.floor_flags=[Convert]::ToUInt32((Memory ($fp+0x6f0+0x150).ToString('x') 4),16)
        $event.normal=Float-Bits (Memory ($fp+0x6f0+0x154).ToString('x') 12)
        $result.diagnostic_events.Add($event)
    }
    if($diagnostic.families -contains 'joints') {
        $joint=Checked-Address (Memory ($gobj+40).ToString('x') 4) 120
        $event=Diagnostic-Header 'joints' $phase $symbol ($entity+'/root')
        $event.flags=[Convert]::ToUInt32((Memory ($joint+20).ToString('x') 4),16)
        $event.rotation=Float-Bits (Memory ($joint+28).ToString('x') 16)
        $event.scale=Float-Bits (Memory ($joint+44).ToString('x') 12)
        $event.translation=Float-Bits (Memory ($joint+56).ToString('x') 12)
        $event.matrix=Float-Bits (Memory ($joint+68).ToString('x') 48)
        $result.diagnostic_events.Add($event)
    }
}
# Skeleton family: each joint-sourced ECB load of the observed fighter, with its
# CollData position and ECBs, then every joint of the fighter tree depth first
# (child before next sibling). Matrices are read as stored, without evaluation.
function Diagnostic-Skeleton([string]$phase,[string]$object) {
    if(-not ($diagnostic.families -contains 'skeleton')){return}
    $coll=Checked-Address $object 0xc4
    $gobjHex=Memory ([long]$coll).ToString('x') 4
    if($gobjHex -ne (Memory '80453130' 4)){return}
    $gobj=Checked-Address $gobjHex 48
    $fp=Checked-Address (Memory ($gobj+44).ToString('x') 4) 9196
    if($fp+0x6f0 -ne $coll){return}
    $slot=[Convert]::ToUInt32((Memory ($fp+12).ToString('x') 1),16)
    $event=Diagnostic-Header 'skeleton' $phase 'mpColl_LoadECB_JObj' ('fighter:'+$slot+'/ecb')
    $event.position=Float-Bits (Memory ($coll+4).ToString('x') 12)
    $event.desired_ecb=Float-Bits (Memory ($coll+0x84).ToString('x') 32)
    $event.ecb=Float-Bits (Memory ($coll+0xa4).ToString('x') 32)
    $result.diagnostic_events.Add($event)
    $pending=New-Object 'System.Collections.Generic.Stack[string]'
    $joint=Memory ($gobj+40).ToString('x') 4
    if($joint -eq '00000000'){throw 'Diagnostic fighter root missing'}
    $index=0
    while($joint -ne '00000000') {
        if($index -ge 256){throw 'Diagnostic skeleton exceeds 256 joints'}
        $address=Checked-Address $joint 0x74
        $raw=Memory ($address+8).ToString('x') 108
        $event=Diagnostic-Header 'skeleton' $phase 'mpColl_LoadECB_JObj' ('fighter:'+$slot+'/joint:'+$index)
        $event.flags=[Convert]::ToUInt32($raw.Substring(24,8),16)
        $event.rotation=Float-Bits $raw.Substring(40,32)
        $event.scale=Float-Bits $raw.Substring(72,24)
        $event.translation=Float-Bits $raw.Substring(96,24)
        $event.matrix=Float-Bits $raw.Substring(120,96)
        $result.diagnostic_events.Add($event)
        $index++
        $next=$raw.Substring(0,8);$child=$raw.Substring(16,8)
        if($child -ne '00000000'){if($next -ne '00000000'){$pending.Push($next)};$joint=$child}
        elseif($next -ne '00000000'){$joint=$next}
        elseif($pending.Count){$joint=$pending.Pop()}
        else{$joint='00000000'}
    }
}
function Diagnostic-Stop([string]$pc) {
    if($script:returns.Count -gt 0 -and $script:returns[$script:returns.Count-1].address -eq $pc) {
        $frame=$script:returns[$script:returns.Count-1];$script:returns.RemoveAt($script:returns.Count-1)
        if($frame.symbol -like 'HSD_Rand*') {
            $event=Diagnostic-Header 'rng' 'draw' $frame.symbol 'shared_rng'
            $event.seed_before=$frame.seed;$event.seed_after=Seed;$event.caller_address=$frame.address
            if($frame.symbol -eq 'HSD_Rand'){$event.value=[Convert]::ToUInt32((Request 'p3'),16)}
            else {$fpr=Request 'p21';$value=[BitConverter]::Int64BitsToDouble([Convert]::ToInt64($fpr,16));$event.value=@(([BitConverter]::ToString([BitConverter]::GetBytes([single]$value)[3..0])).Replace('-','').ToLower())}
            $event.callback=$null
            foreach($parent in $script:returns){if($parent.symbol -notlike 'HSD_Rand*'){$event.callback=$parent.symbol}}
            $result.diagnostic_events.Add($event)
        } elseif($contextHooks -contains $frame.symbol) {Diagnostic-Context $frame.symbol 'exit'}
        elseif($frame.symbol -eq 'mpColl_LoadECB_JObj') {Diagnostic-Skeleton 'exit' $frame.object}
        else {Diagnostic-Fighter $frame.symbol 'exit' $frame.object}
        return $true
    }
    if(-not $script:hooks.ContainsKey($pc)){return $false}
    $symbol=$script:hooks[$pc];$return=(Request 'p43').ToLower()
    $frame=@{address=$return;symbol=$symbol}
    if($symbol -like 'HSD_Rand*'){$frame.seed=Seed}
    elseif($contextHooks -contains $symbol){Diagnostic-Context $symbol 'entry'}
    elseif($symbol -eq 'mpColl_LoadECB_JObj'){$frame.object=(Request 'p3').ToLower();Diagnostic-Skeleton 'entry' $frame.object}
    else {$frame.object=(Request 'p3').ToLower();Diagnostic-Fighter $symbol 'entry' $frame.object}
    if($script:returns.Count -ge 64){throw 'Diagnostic call stack exhausted'}
    $script:returns.Add($frame);Expect-OK ('Z0,'+$return+',4')
    return $true
}

try {
    Get-ExternalState | ConvertTo-Json -Depth 10 | Set-Content -LiteralPath (Join-Path $root 'external-before.json') -Encoding ASCII
    Get-FirewallState | ConvertTo-Json -Depth 10 | Set-Content -LiteralPath (Join-Path $root 'firewall-before.json') -Encoding ASCII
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
    Expect-OK 'Z0,8015ffa8,4'
    $reply=Request 'c'; Check-Stop '8015ffa8' '4bec83e5'
    $result.rng_initial=Seed
    $observer=New-Object DtmMovieObserver($process.Id,$movieBytes)
    $observer.Locate()
    $result.movie_observer_address=$observer.HeaderAddress.ToString('x')
    $result.movie_at_boot=Observe-Movie
    Progress 'movie_cursor_located' $result.movie_observer_address
    Move-To '8015ffa8' '801b6428';Check-Stop '801b6428' '7c0802a6'
    $result.before_course_setup=@{rng=(Read-Rng);movie=(Observe-Movie);route=(Memory '80479d30' 6)}
    $result.raw_productions=New-Object 'System.Collections.Generic.List[object]'
    if($Observation -eq 'Input') {$script:observeProduction=$true;Expect-OK 'Z0,80376a28,4'}
    Move-To '801b6428' '8016e2bc'
    $result.before_fighter_spawn=@{rng=(Read-Rng);movie=(Observe-Movie)}
    Move-To '8016e2bc' '801a4de8';Check-Stop '801a4de8' '4be74af9'
    $result.gameplay=Capture-Gameplay
    if($result.gameplay.costume -ne $expectedSetup.costume){throw 'Unexpected costume'}
    $result.startup=@{rng=(Read-Rng);movie=(Observe-Movie);pad_lib=(Memory '804c1f78' 52);master=(Memory '804c1fac' 272);copy=(Memory '804c20bc' 272);game=(Memory '804c21cc' 272);origin=(Memory '804a89b0' 48);serial_mode_spec=(Memory '804d5c40' 8)}
    if($result.gameplay.ckind -ne $expectedSetup.selection -or $result.gameplay.ftkind -ne $expectedSetup.fighter -or $result.gameplay.stage -ne $expectedSetup.stage -or $result.gameplay.controller -ne '00') { throw 'Unexpected fighter/course/controller setup' }
    $rows=New-Object 'System.Collections.Generic.List[object]'
    $result.samples=$rows
    for($i=1;$i -le $result.tick_budget;$i++) {
        $script:diagnosticTick=$i
        if($i -eq $diagnostic.window[0]) {
            foreach($address in $script:hooks.Keys){Expect-OK ('Z0,'+$address+',4')}
            $script:diagnosticActive=$true
        }
        $row=@{tick=$i;before=(Memory '80479d58' 12);movie_before=(Observe-Movie)}
        if($Observation -eq 'Input') {
            Move-To '801a4de8' '80377538';Check-Stop '80377538' '881e0003'
            $lib=Memory '804c1f78' 52
            $slots=[Convert]::ToInt32($lib.Substring(0,2),16);$read=[Convert]::ToInt32($lib.Substring(2,2),16);$queued=[Convert]::ToInt32($lib.Substring(6,2),16)
            $pointer=[Convert]::ToInt64($lib.Substring(16,8),16)
            if($slots -eq 0 -or $read -ge $slots -or $queued -lt 1 -or $queued -gt $slots -or $pointer -lt 2147483648 -or $pointer+48*$slots -gt 2172649472) { throw 'Invalid input queue' }
            $selected=$pointer+48*$read
            $script:eventSequence++;$row.consumption_sequence=$script:eventSequence
            $row.pad_lib=$lib;$row.raw=Memory $selected.ToString('x') 48
            $row.movie_consumption=Observe-Movie
            $row.origin=Memory '804a89b0' 48
            Move-To '80377538' '80377584';Check-Stop '80377584' '3b7e0028'
            if([Convert]::ToInt64((Request 'p19'),16) -ne $selected) { throw 'Selected raw queue entry differs' }
            Move-To '80377584' '801a4dec';Check-Stop '801a4dec' '800d9368'
            $row.master=Memory '804c1fac' 272
            Move-To '801a4dec' '801a4ff0'
        } else { Move-To '801a4de8' '801a4ff0' }
        Check-Stop '801a4ff0' '481d924d'
        $row.finish=Memory '80479d58' 12;$row.rng=Read-Rng
        $row.gameplay=Capture-Core
        $row.entities=Capture-Entities
        $row.game=Memory '804c21cc' 272;$row.copy=Memory '804c20bc' 272
        $row.movie_after=Observe-Movie
        $rows.Add($row)
        if($i -eq $diagnostic.window[1]) {
            if($script:returns.Count){throw 'Diagnostic call spans completed tick'}
            foreach($address in $script:hooks.Keys){Expect-OK ('z0,'+$address+',4')}
            $script:diagnosticActive=$false
        }
        if($i%60 -eq 0) { Progress 'capture_tick' $i }
        $outcome=[Convert]::ToInt32($row.gameplay.match.Substring(16,2),16)
        if($outcome -ne 0) { $result.terminal_tick=$i;$result.terminal_outcome=$outcome;break }
        if($i -lt $result.tick_budget) { Move-To '801a4ff0' '801a4de8' }
    }
    $result.status='observed'
    $result.endpoint=if($result.terminal_tick){'terminal'}else{'bounded'}
    Progress 'observation_finished' $rows.Count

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
    if ($observer) { $observer.Dispose() }
    if ($client) { $client.Dispose() }
    if ($process -and -not $process.HasExited) {
        $null=$process.CloseMainWindow()
        if (-not $process.WaitForExit(5000)) { $process.Kill();$process.WaitForExit() }
    }
    Progress 'runtime_closed' ($null -eq $process -or $process.HasExited) -WindowState
    try {
        $stableAfter=Get-TreeHash $runtime
        $stableAfter | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath (Join-Path $root 'installation-after.json') -Encoding ASCII
        $result.stable_installation_unchanged=($stableBefore.Count -eq $stableAfter.Count)
        foreach ($key in $stableBefore.Keys) { if ($stableBefore[$key] -ne $stableAfter[$key]) { $result.stable_installation_unchanged=$false } }
        Get-ExternalState | ConvertTo-Json -Depth 10 | Set-Content -LiteralPath (Join-Path $root 'external-after.json') -Encoding ASCII
        Get-FirewallState | ConvertTo-Json -Depth 10 | Set-Content -LiteralPath (Join-Path $root 'firewall-after.json') -Encoding ASCII
        $result.original_save_sha256_after=(Get-FileHash $saveSource -Algorithm SHA256).Hash.ToLower()
        if (-not $result.stable_installation_unchanged -or $result.original_save_sha256_after -ne $saveHash) { $result.status='rejected';$result.error='Installation or original save changed' }
    } catch { $result.isolation_diagnostic_error=$_.Exception.Message;$result.status='rejected' }
    $result.finished_utc=[DateTime]::UtcNow.ToString('o')
    $result.runtime_closed=($null -eq $process -or $process.HasExited)
    $events | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath (Join-Path $root 'rsp-events.json') -Encoding ASCII
    $result | ConvertTo-Json -Depth 12 | Set-Content -LiteralPath (Join-Path $root 'result.json') -Encoding ASCII
}
Progress 'result_saved' $result.status
if ($result.status -ne 'observed') { exit 2 }
