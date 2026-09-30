param([ValidatePattern('^[a-z0-9-]+$')][string]$Trial = 'platform-numeric-02', [ValidateSet(27)][int]$Count = 27, [ValidateRange(0,500)][int]$PauseMs = 0, [switch]$Connected, [switch]$FixedRTC, [ValidateSet('Continue','Step')][string]$AdvanceMode = 'Continue', [ValidateSet(0,1)][int]$CPUCore = 1, [ValidatePattern('^[a-z0-9-]+\.dtm$')][string]$MovieName = 'pichu-calibration-v3.dtm', [ValidateRange(30,900)][int]$MaxSeconds = 600, [ValidateRange(60,120)][int]$StopWaitSeconds = 120)
$ErrorActionPreference = 'Stop'
$repo = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..\..'))
$root = Join-Path $repo ('research\target-test\local\gdb-r21\' + $Trial)
if (Test-Path $root) { throw 'Preserve prior evidence: choose a new trial name' }
$source = 'C:\Users\gaing\Desktop\Gaming\dolphin-master-5.0-21460-x64\Dolphin-x64'
$iso = 'C:\Users\gaing\Desktop\Gaming\ISOs\Super Smash Bros. Melee (USA) (v1.02).iso'
$port = 55121
if (@(Get-Process Dolphin -ErrorAction SilentlyContinue).Count -ne 0) { throw 'Existing Dolphin process: reconcile first' }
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
EnableCheats = False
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
$saveSource=Join-Path $repo 'research\target-test\local\gdb-r21\menu-02\runtime\User\GC\MemoryCardA.USA.raw'
$externalSave='C:\Users\gaing\AppData\Roaming\Dolphin Emulator\GC\MemoryCardA.USA.raw'
$externalSaveBefore=(Get-FileHash $externalSave -Algorithm SHA256).Hash.ToLower()
$saveHash=(Get-FileHash $saveSource -Algorithm SHA256).Hash.ToLower()
if ($saveHash -ne '0a7e84b44f322e8975ab0127d586dc7b377345501353548df0948428cf3a914e') { throw 'Original save identity mismatch' }
$gc=Join-Path $user 'GC';New-Item -ItemType Directory -Path $gc -Force | Out-Null
$card=Join-Path $gc 'MemoryCardA.USA.raw';Copy-Item -LiteralPath $saveSource -Destination $card
$ini=Join-Path $config 'Dolphin.ini'
$text=(Get-Content -LiteralPath $ini -Raw).Replace('SlotA = 255','SlotA = 1')
Set-Content -LiteralPath $ini -Value ($text+"`nMemcardAPath = "+$card) -Encoding ASCII
# The pinned build uses BACKEND_NULLSOUND = "No Audio Output"; "Null" falls back to Cubeb.
Add-Content -LiteralPath $ini -Value "`n[DSP]`nBackend = No Audio Output" -Encoding ASCII
@"
[Options]
WriteToFile = True
WriteToConsole = False
WriteToWindow = False
Verbosity = 4
[Logs]
Audio = True
"@ | Set-Content -LiteralPath (Join-Path $config 'Logger.ini') -Encoding ASCII
Copy-Item -LiteralPath $config -Destination (Join-Path $root 'initial-config') -Recurse
$movieSource=Join-Path (Join-Path $repo 'research\target-test\local\gdb-r21') $MovieName
$movie=Join-Path $root 'input.dtm'
Copy-Item -LiteralPath $movieSource -Destination $movie
$events = New-Object 'System.Collections.Generic.List[object]'
$result = [ordered]@{ status='running'; scope='original DOL early moving-platform numeric chain; 27 completed ticks and tick26 carry boundaries'; pause_ms=$PauseMs; connected_requested=[bool]$Connected; fixed_rtc=[bool]$FixedRTC; advance_mode=$AdvanceMode; cpu_core=$CPUCore; cpu_thread=$false; debugger_cli=$true; port=$port; initial_save_sha256=$saveHash; movie_sha256=(Get-FileHash $movie -Algorithm SHA256).Hash.ToLower(); samples=@(); dolphin_sha256=(Get-FileHash (Join-Path $runtime 'Dolphin.exe') -Algorithm SHA256).Hash.ToLower(); script_sha256=(Get-FileHash $PSCommandPath -Algorithm SHA256).Hash.ToLower() }
$result.schema_version=2
$result.tick_budget=$Count
$result.stop_condition='tick_budget'
$result.first_hud_tick=$null
$result.first_timer_tick=$null
$result.stop_wait_seconds=$StopWaitSeconds
$result.started_utc=[DateTime]::UtcNow.ToString('o')
$process=$null; $client=$null; $stream=$null; $attemptDeadline=$null; $diagnosing=$false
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
$result.stop_condition='tick_budget'
$result.first_hud_tick=$null
$result.first_timer_tick=$null
$result.stop_wait_seconds=$StopWaitSeconds
$result.started_utc=[DateTime]::UtcNow.ToString('o')
$process=$null; $client=$null; $stream=$null; $attemptDeadline=$null; $diagnosing=$false
$result.runner_version='platform-numeric-v2'
$result.initial_save_source=$saveSource
$result.external_original_save_before=$externalSaveBefore
$result.numeric_points=@()
$result.source_sha256=@{}
foreach($relative in @('src/melee/mp/mplib.c','src/melee/mp/mpcoll.c','src/melee/mp/types.h','src/sysdolphin/baselib/jobj.c','src/sysdolphin/baselib/jobj.h','src/sysdolphin/baselib/aobj.c','src/sysdolphin/baselib/aobj.h','src/sysdolphin/baselib/fobj.c','src/sysdolphin/baselib/fobj.h','src/sysdolphin/baselib/mtx.c','src/MSL/trigf.c','src/MSL/math_data.c','libs/dolphin/src/dolphin/mtx/mtxvec.c','libs/dolphin/src/dolphin/mtx/mtx.c','config/GALE01/symbols.txt')) {
    $result.source_sha256[$relative]=(Get-FileHash (Join-Path $repo $relative) -Algorithm SHA256).Hash.ToLower()
}
$result.asset_sha256=@{}
foreach($name in @('GrTPc.dat','PlPc.dat','PlPcAJ.dat','PlPcNr.dat')) {
    $result.asset_sha256[$name]=(Get-FileHash (Join-Path $repo ('research/target-test/local/extracted/files/'+$name)) -Algorithm SHA256).Hash.ToLower()
}

$result.original_dol_sha1=(Get-FileHash (Join-Path $repo 'research\target-test\local\extracted\sys\main.dol') -Algorithm SHA1).Hash.ToLower()
if($result.original_dol_sha1 -ne '08e0bf20134dfcb260699671004527b2d6bb1a45'){throw 'Original DOL identity mismatch'}
if($result.movie_sha256 -ne 'e971428038fd018cdbb9a23388311b963e966430a80ce48200c15095ef449035' -or $CPUCore -ne 1 -or -not $Connected -or -not $FixedRTC -or $AdvanceMode -ne 'Continue'){throw 'Numeric fixture/settings changed'}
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
    $events.Add(@{direction='receive';body=$body})
    return $body
}
function Request([string]$body) {
    $checksum=0; foreach ($v in [Text.Encoding]::ASCII.GetBytes($body)) { $checksum=($checksum+$v)%256 }
    $packet='$'+$body+'#'+$checksum.ToString('x2')
    $bytes=[Text.Encoding]::ASCII.GetBytes($packet);$stream.Write($bytes,0,$bytes.Length)
    $events.Add(@{direction='send';body=$body})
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
function Checked-Address([string]$value,[int]$size) {
    if($value -notmatch '^[0-9a-fA-F]{8}$'){throw 'Malformed pointer'}
    $address=[Convert]::ToUInt32($value,16)
    if($address%4 -ne 0 -or $address -lt 2147483648 -or [long]$address+$size -gt 2172649472){throw 'Numeric pointer out of bounds'}
    return [long]$address
}
function Hex-Memory([long]$address,[int]$size) { return (Memory $address.ToString('x') $size) }
function Joint-Chain([string]$pointer) {
    $chain=@();$seen=@{}
    while($pointer -ne '00000000') {
        if($chain.Count -ge 8 -or $seen.ContainsKey($pointer)){throw 'Invalid joint parent chain'}
        $seen[$pointer]=$true;$address=Checked-Address $pointer 136;$raw=Memory $pointer 136
        $entry=@{pointer=$pointer;raw=$raw;parent=$raw.Substring(24,8);rotation=$raw.Substring(56,32);scale=$raw.Substring(88,24);translation=$raw.Substring(112,24);matrix=$raw.Substring(136,96);aobj_pointer=$raw.Substring(248,8);fobjs=@()}
        if($entry.aobj_pointer -ne '00000000') {
            $a=Checked-Address $entry.aobj_pointer 28;$entry.aobj=Memory $entry.aobj_pointer 28
            $fp=$entry.aobj.Substring(40,8);$fseen=@{}
            while($fp -ne '00000000') {
                if($entry.fobjs.Count -ge 16 -or $fseen.ContainsKey($fp)){throw 'Invalid FObj list'}
                $fseen[$fp]=$true;$f=Checked-Address $fp 48;$fr=Memory $fp 48
                $length=[Convert]::ToUInt32($fr.Substring(24,8),16)
                if($length -gt 4096){throw 'Unexpected numeric track length'}
                $ad=[long][Convert]::ToUInt32($fr.Substring(16,8),16)
                if($length -eq 0 -or $ad -lt 2147483648 -or $ad+$length -gt 2172649472){throw 'Invalid numeric track stream bounds'}
                $entry.fobjs+=@{pointer=$fp;raw=$fr;stream=(Hex-Memory $ad ([int]$length))}
                $fp=$fr.Substring(0,8)
            }
        }
        $chain+=$entry;$pointer=$entry.parent
    }
    return ,$chain
}
function Platform-Point([string]$label,[int]$tick) {
    $start=$events.Count
    $mapPointer=Memory '804d64b4' 4;$map=Memory (Checked-Address $mapPointer 48).ToString('x') 48
    if($map.Substring(8,8) -ne '00000058' -or $map.Substring(24,8) -ne '00000057' -or $map.Substring(80,8) -ne '0000000c'){throw 'Wrong course collision counts'}
    $vptr=Memory '804d64b8' 4;$lptr=Memory '804d64bc' 4;$jptr=Memory '804d64c0' 4
    $vb=Checked-Address $vptr (88*24);$lb=Checked-Address $lptr (87*8);$jb=Checked-Address $jptr (12*52)
    $line=Hex-Memory ($lb+3*8) 8;$desc=Memory (Checked-Address $line.Substring(0,8) 16).ToString('x') 16
    $v0=[Convert]::ToUInt32($desc.Substring(0,4),16);$v1=[Convert]::ToUInt32($desc.Substring(4,4),16)
    if($v0 -ge 88 -or $v1 -ge 88){throw 'Floor3 vertex indices out of range'}
    $joint=Hex-Memory ($jb+2*52) 52;$inner=Memory (Checked-Address $joint.Substring(8,8) 40).ToString('x') 40
    $vs=[Convert]::ToUInt32($inner.Substring(72,4),16);$vc=[Convert]::ToUInt32($inner.Substring(76,4),16)
    if($v0 -lt $vs -or $v1 -lt $vs -or $v0 -ge $vs+$vc -or $v1 -ge $vs+$vc){throw 'Floor3 not in joint2 vertex range'}
    $pose=Capture-Gameplay
    $point=@{label=$label;tick=$tick;pc=(Request 'p40');counters=(Memory '80479d58' 12);rng=(Read-Rng);gameplay=$pose;map_pointer=$mapPointer;map=$map;vertex_base=$vptr;line_base=$lptr;joint_base=$jptr;line=$line;line_desc=$desc;vertices=@((Hex-Memory ($vb+$v0*24) 24),(Hex-Memory ($vb+$v1*24) 24));joint=$joint;inner=$inner;joint_chain=(Joint-Chain $joint.Substring(64,8));event_range=@($start,$events.Count)}
    $result.numeric_points+=$point
    Progress 'numeric_point' ($label+' tick'+$tick) -WindowState | Out-Host
    return $point
}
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
    Write-Output 'Waiting for normal Target Test entry'
    Expect-OK 'Z0,801b6808,4'
    Expect-OK 'Z0,801a4d34,4'
    $result.scene_entries=@()
    for ($entry=0;$entry -lt 20;$entry++) {
        $stop=Request 'c';$pc=(Request 'p40').ToLower()
        if ($pc -eq '801b6808') { break }
        if ($pc -ne '801a4d34') { throw ('Unexpected navigation stop '+$pc) }
        Check-Stop $pc '7c0802a6'
        $route=Memory '80479d30' 6
        $major=[Convert]::ToInt32($route.Substring(0,2),16)
        if ($major -notin @(40,24,0,1,15)) { throw ('Wrong major mode '+$major) }
        $result.scene_entries+=@{pc=$pc;route=$route}
        Write-Output ('Scene entry '+$route)
        Move-To '801a4d34' '801a4d38'
        Expect-OK 'Z0,801a4d34,4';Expect-OK 'z0,801a4d38,4'
    }
    Expect-OK 'z0,801a4d34,4'
    Check-Stop '801b6808' '7c0802a6'
    $result.target_test_entry=Memory '80479d30' 6
    Write-Output 'Target Test entry reached; waiting for course setup'
    Move-To '801b6808' '801b6428';Check-Stop '801b6428' '7c0802a6'
    $result.course_setup=Memory '80479d30' 6
    Write-Output 'Course setup reached; checking Pichu gameplay identity'
    Move-To '801b6428' '801a4de8'
    for ($i=0;$i -lt $Count;$i++) {
        Write-Output ('Capturing input/tick '+($i+1))
        Check-Stop '801a4de8' '4be74af9'
        $before=Memory '80479d58' 12
        $rngBefore=Read-Rng
        $route=Memory '80479d30' 6
        Move-To '801a4de8' '80377538'
        Check-Stop '80377538' '881e0003'
        $msr=Request 'p41'
        if ($msr -notmatch '^[0-9a-fA-F]{8}$' -or ([Convert]::ToUInt32($msr,16) -band 32768) -ne 0) { throw 'Raw capture requires disabled interrupts' }
        $lib=Memory '804c1f78' 52
        $slots=[Convert]::ToUInt32($lib.Substring(0,2),16)
        $read=[Convert]::ToUInt32($lib.Substring(2,2),16)
        $queued=[Convert]::ToUInt32($lib.Substring(6,2),16)
        $pointer=[Convert]::ToUInt32($lib.Substring(16,8),16)
        if ($slots -eq 0 -or $read -ge $slots -or $queued -eq 0 -or $queued -gt $slots -or $pointer%4 -ne 0 -or $pointer -lt 2147483648 -or ([long]$pointer+48*$slots) -gt 2172649472) { throw 'Invalid selected input queue bounds' }
        $selected=[long]$pointer+48*$read
        $raw=Memory $selected.ToString('x') 48
        if ($raw.Substring(20,2) -ne '00') { throw 'Disconnected raw port 0' }
        if ($PauseMs -gt 0) { Start-Sleep -Milliseconds $PauseMs }
        if ((Memory '804c1f78' 52) -ne $lib -or (Memory $selected.ToString('x') 48) -ne $raw) { throw 'Raw queue changed while halted' }
        Move-To '80377538' '80377584'
        Check-Stop '80377584' '3b7e0028'
        $consumed=Memory '804c1f78' 12
        $selectedRegister=Request 'p19'
        if ($selectedRegister -notmatch '^[0-9a-fA-F]{8}$' -or [Convert]::ToUInt32($selectedRegister,16) -ne $selected) { throw 'Guest selected another raw entry' }
        if ([Convert]::ToUInt32($consumed.Substring(2,2),16) -ne (($read+1)%$slots) -or [Convert]::ToUInt32($consumed.Substring(6,2),16) -ne ($queued-1)) { throw 'Guest did not consume exactly one queued entry' }
        Move-To '80377584' '801a4dec'
        Check-Stop '801a4dec' '800d9368'
        $master=Memory '804c1fac' 272
        $resume='801a4dec'
        if($i+1 -eq 26) {
            Move-To $resume '8006b82c';Check-Stop '8006b82c' '7c0802a6'
            $point=Platform-Point 'fighter_update_entry' 26
            if((Request 'p3').ToLower() -ne $point.gameplay.gobj_pointer){throw 'Wrong fighter update GObj'}
            Move-To '8006b82c' '800567c0';Check-Stop '800567c0' '7c0802a6'
            $point=Platform-Point 'mp_get_speed_entry' 26
            if((Request 'p3') -ne '00000003' -or (Request 'p4').ToLower() -ne ([long]((Checked-Address $point.gameplay.fighter_pointer 9196)+176)).ToString('x')){throw 'Wrong carry floor/position argument'}
            $differencePointer=(Request 'p5').ToLower();$null=Checked-Address $differencePointer 12
            Move-To '800567c0' '800568cc';Check-Stop '800568cc' 'c0210020'
            $point=Platform-Point 'remap_return' 26
            $stack=Checked-Address (Request 'p1') 56
            $point.remapped_xy=@((Hex-Memory ($stack+32) 4),(Hex-Memory ($stack+28) 4))
            Move-To '800568cc' '800568f4';Check-Stop '800568f4' '800d9368'
            $point=Platform-Point 'carry_difference_written' 26
            $point.difference_pointer=$differencePointer;$point.difference=Memory $differencePointer 12
            Move-To '800568f4' '8006c27c';Check-Stop '8006c27c' '7c0802a6'
            $point=Platform-Point 'fighter_map_entry' 26
            if((Request 'p3').ToLower() -ne $point.gameplay.gobj_pointer){throw 'Wrong fighter map GObj'}
            $resume='8006c27c'
        }
        Move-To $resume '801a4ff0' 
        Check-Stop '801a4ff0' '481d924d'
        $finish=Memory '80479d58' 12
        $game=Memory '804c21cc' 272
        $copy=Memory '804c20bc' 272
        $rng=Read-Rng
        if ((Memory '80479d30' 6) -ne $route) { throw 'Mode routing changed within paired tick' }
        $sceneBefore=[Convert]::ToUInt32($before.Substring(0,8),16)
        $sceneAfter=[Convert]::ToUInt32($finish.Substring(0,8),16)
        if ($sceneAfter -ne $sceneBefore+1 -or ($i -gt 0 -and $sceneBefore -ne $result.samples[-1].scene_after)) { throw 'Paired tick discontinuity' }
        $row=@{scene_before=$sceneBefore;scene_after=$sceneAfter;before=$before;finish=$finish;route=$route;msr=$msr;pad_lib=$lib;selected_address=$selected.ToString('x');raw=$raw;consumed_lib=$consumed;selected_register=$selectedRegister;master=$master;game=$game;rng_before=$rngBefore;rng=$rng;repeat_reads_equal=$true;copy=$copy}
        $result.samples+=$row
        if ($route.Substring(0,2) -ne '0f' -or $route.Substring(6,2) -ne '01') { throw 'Not Target Test gameplay' }
        $row.gameplay=Capture-Gameplay
        if($i+1 -ge 24){$null=Platform-Point 'completed_tick' ($i+1)}
        $match=$row.gameplay.match
        if ($match.Substring(0,2) -ne '00' -or $match.Substring(16,2) -ne '00') { throw 'Match phase/outcome changed' }
        if ($null -eq $result.first_hud_tick -and $match.Substring(10,2) -ne '00') { $result.first_hud_tick=$i+1;Write-Output ('HUD enabled at tick '+($i+1)) }
        if ($null -eq $result.first_timer_tick -and $match.Substring(72,8) -ne '00000000') { $result.first_timer_tick=$i+1;Write-Output ('Timer active at tick '+($i+1)) }
        if ($i+1 -lt $Count) { Move-To '801a4ff0' '801a4de8' }
    }
    $result.status='platform_numeric_capture_pass'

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
        $result.external_original_save_after=(Get-FileHash $externalSave -Algorithm SHA256).Hash.ToLower()
        if (-not $result.stable_installation_unchanged -or $result.original_save_sha256_after -ne $saveHash -or $result.external_original_save_after -ne $externalSaveBefore) { $result.status='rejected';$result.error='Installation or original save changed' }
    } catch { $result.isolation_diagnostic_error=$_.Exception.Message;$result.status='rejected' }
    $result.finished_utc=[DateTime]::UtcNow.ToString('o')
    $result.runtime_closed=($null -eq $process -or $process.HasExited)
    $events | ConvertTo-Json -Depth 15 | Set-Content -LiteralPath (Join-Path $root 'rsp-events.json') -Encoding ASCII
    $result | ConvertTo-Json -Depth 15 | Set-Content -LiteralPath (Join-Path $root 'result.json') -Encoding ASCII
}
Progress 'result_saved' $result.status
if ($result.status -ne 'platform_numeric_capture_pass') { exit 2 }
