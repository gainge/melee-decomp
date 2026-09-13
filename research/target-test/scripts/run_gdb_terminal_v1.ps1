param([ValidatePattern('^[a-z0-9-]+$')][string]$Trial = 'paired-01', [ValidateSet(160)][int]$Count = 160, [ValidateSet('Trace','Endpoint')][string]$Observation = 'Trace', [ValidateRange(0,500)][int]$PauseMs = 0, [switch]$Connected, [switch]$FixedRTC, [ValidateSet('Continue','Step')][string]$AdvanceMode = 'Continue', [ValidateSet(0,1)][int]$CPUCore = 1, [ValidatePattern('^[a-z0-9-]+\.dtm$')][string]$MovieName = 'pichu-transition-x-v3.dtm', [ValidateRange(30,900)][int]$MaxSeconds = 600, [ValidateRange(60,120)][int]$StopWaitSeconds = 120)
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
$saveSource='C:\Users\gaing\AppData\Roaming\Dolphin Emulator\GC\MemoryCardA.USA.raw'
$saveHash=(Get-FileHash $saveSource -Algorithm SHA256).Hash.ToLower()
if ($saveHash -ne '0a7e84b44f322e8975ab0127d586dc7b377345501353548df0948428cf3a914e') { throw 'Original save identity mismatch' }
$gc=Join-Path $user 'GC';New-Item -ItemType Directory -Path $gc -Force | Out-Null
$card=Join-Path $gc 'MemoryCardA.USA.raw';Copy-Item -LiteralPath $saveSource -Destination $card
$ini=Join-Path $config 'Dolphin.ini'
$text=(Get-Content -LiteralPath $ini -Raw).Replace('SlotA = 255','SlotA = 1')
Set-Content -LiteralPath $ini -Value ($text+"`nMemcardAPath = "+$card) -Encoding ASCII
Copy-Item -LiteralPath $config -Destination (Join-Path $root 'initial-config') -Recurse
$movieSource=Join-Path (Join-Path $repo 'research\target-test\local\gdb-r21') $MovieName
$movie=Join-Path $root 'input.dtm'
Copy-Item -LiteralPath $movieSource -Destination $movie
$events = New-Object 'System.Collections.Generic.List[object]'
$result = [ordered]@{ status='running'; scope='Natural game-over and result export with paired prefix or zero gameplay-interior stops'; pause_ms=$PauseMs; connected_requested=[bool]$Connected; fixed_rtc=[bool]$FixedRTC; advance_mode=$AdvanceMode; cpu_core=$CPUCore; cpu_thread=$false; debugger_cli=$true; port=$port; initial_save_sha256=$saveHash; movie_sha256=(Get-FileHash $movie -Algorithm SHA256).Hash.ToLower(); samples=@(); dolphin_sha256=(Get-FileHash (Join-Path $runtime 'Dolphin.exe') -Algorithm SHA256).Hash.ToLower(); script_sha256=(Get-FileHash $PSCommandPath -Algorithm SHA256).Hash.ToLower() }
$result.schema_version=2
$result.runner_version='terminal-v1'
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
$result.stop_condition='tick_budget'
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

function Compare-Record($actual,$expected,[string]$path='') {
    if ($actual -is [Collections.IDictionary]) {
        $names=@($expected.PSObject.Properties.Name)
        if ($actual.Count -ne $names.Count) { return @{field=($path+'.keys');actual=@($actual.Keys);expected=$names} }
        foreach($key in @($actual.Keys | Sort-Object)) {
            if ($key -notin $names) { return @{field=($path+'.'+$key);actual=$actual[$key];expected=$null} }
            $difference=Compare-Record $actual[$key] $expected.$key ($path+'.'+$key)
            if ($null -ne $difference) { return $difference }
        }
    } elseif ($actual -is [Collections.IList]) {
        if ($actual.Count -ne $expected.Count) { return @{field=($path+'.length');actual=$actual.Count;expected=$expected.Count} }
        for($n=0;$n -lt $actual.Count;$n++) { $difference=Compare-Record $actual[$n] $expected[$n] ($path+'['+$n+']');if($null -ne $difference){return $difference} }
    } elseif ($actual -cne $expected) { return @{field=$path;actual=$actual;expected=$expected} }
    return $null
}
function Require-EqualRecord($actual,$expected,[string]$label) {
    $difference=Compare-Record $actual $expected
    if ($null -ne $difference) { $result.first_difference=@{label=$label;difference=$difference;event_end=$events.Count};throw ('Reference difference '+$label+' '+$difference.field) }
}
function Stock-Stats { return (Memory '80453108' 8) }
function Capture-Completed([int]$tick) {
    $start=$events.Count
    Check-Stop '801a4ff0' '481d924d'
    $finish=Memory '80479d58' 12
    $row=@{scene_after=[Convert]::ToUInt32($finish.Substring(0,8),16);finish=$finish;route=(Memory '80479d30' 6);master=(Memory '804c1fac' 272);copy=(Memory '804c20bc' 272);game=(Memory '804c21cc' 272);rng=(Read-Rng);gameplay=(Capture-Gameplay)}
    $rowEnd=$events.Count
    $stats=Stock-Stats
    $record=@{tick=$tick;row=$row;stock_stats=$stats;row_event_range=@($start,$rowEnd);event_range=@($start,$events.Count)}
    $result.terminal_samples+=$record
    $expected=[ordered]@{}
    foreach($key in $row.Keys) {$expected[$key]=$history.samples[$tick-1].$key}
    $expectedObject=($expected | ConvertTo-Json -Depth 8 | ConvertFrom-Json)
    Require-EqualRecord $row $expectedObject ('completed-'+$tick)
    Progress 'terminal_tick' $tick -WindowState
    return $record
}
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
    if($point.exit_info.Substring(32,2) -ne '04'){throw 'Export is not natural game-over'}
    if($point.exit_info.Substring(40,8) -ne $point.match.Substring(72,8)){throw 'Exported frame count differs from stopped match timer'}
    Progress 'export_point' ($label+' frames='+$point.exit_info.Substring(40,8)) -WindowState
    return $point
}
$controlPath=Join-Path $repo 'research\target-test\local\gdb-r21\stable-x-01\result.json'
$result.control_sha256=(Get-FileHash $controlPath -Algorithm SHA256).Hash.ToLower()
if($result.control_sha256 -ne 'b12db1fb2553d487d9d478ec9ed209731ac79870c01aa3074c8770d3accaf71b'){throw 'Control identity changed'}
$control=Get-Content $controlPath -Raw | ConvertFrom-Json
$historyPath=Join-Path $repo 'research\target-test\local\gdb-r21\transition-x-02\result.json'
$result.history_sha256=(Get-FileHash $historyPath -Algorithm SHA256).Hash.ToLower()
$history=Get-Content $historyPath -Raw | ConvertFrom-Json
if($history.status -ne 'rejected' -or $history.samples.Count -ne 177){throw 'Historical diagnostic scope changed'}
if($CPUCore -ne 1 -or -not $Connected -or -not $FixedRTC -or $AdvanceMode -ne 'Continue' -or $result.movie_sha256 -ne $control.movie_sha256){throw 'Terminal fixture settings mismatch'}
$contractPath=Join-Path $repo 'research\target-test\experiments\terminal-contract-v1.json'
$result.contract_sha256=(Get-FileHash $contractPath -Algorithm SHA256).Hash.ToLower()
if($result.contract_sha256 -ne '5d1eddac73dfef2e1bf4e023cfa3ce8dcf3d5cf9e45da209ea5596e5d577c9f1'){throw 'Terminal source contract changed'}
Copy-Item $contractPath (Join-Path $root 'terminal-contract.json')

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
    Progress 'navigation_wait' 'normal Target Test entry' -WindowState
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
        Progress 'scene_entry' $route -WindowState
        Move-To '801a4d34' '801a4d38'
        Expect-OK 'Z0,801a4d34,4';Expect-OK 'z0,801a4d38,4'
    }
    Expect-OK 'z0,801a4d34,4'
    Check-Stop '801b6808' '7c0802a6'
    $result.target_test_entry=Memory '80479d30' 6
    Progress 'target_test_entry' 'waiting for course setup' -WindowState
    Move-To '801b6808' '801b6428';Check-Stop '801b6428' '7c0802a6'
    $result.course_setup=Memory '80479d30' 6
    Progress 'course_setup' 'checking gameplay identity' -WindowState
    $result.gameplay_event_start=$events.Count
    if($Observation -eq 'Trace') {
    Move-To '801b6428' '801a4de8'
    for ($i=0;$i -lt $Count;$i++) {
        Progress 'capture_tick' ($i+1)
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
        Move-To '801a4dec' '801a4ff0'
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
        Require-EqualRecord $row $control.samples[$i] ('paired-'+($i+1))
        $match=$row.gameplay.match
        if ($match.Substring(0,2) -ne '00' -or $match.Substring(16,2) -ne '00') { throw 'Match phase/outcome changed' }
        if ($null -eq $result.first_hud_tick -and $match.Substring(10,2) -ne '00') { $result.first_hud_tick=$i+1;Write-Output ('HUD enabled at tick '+($i+1)) }
        if ($null -eq $result.first_timer_tick -and $match.Substring(72,8) -ne '00000000') { $result.first_timer_tick=$i+1;Write-Output ('Timer active at tick '+($i+1)) }
        if ($i+1 -lt $Count) { Move-To '801a4ff0' '801a4de8' }
    }

    $result.prefix_event_end=$events.Count
    $result.capture_status='pichu_paired_input_capture_pass'
    Progress 'capture_complete' $Count -WindowState
    $last=Capture-Completed 160
    for($tick=161;$tick -le 176;$tick++) {
        $reply=Request 'c';if($reply -notmatch '^T05'){throw 'Terminal continuation failed'}
        $last=Capture-Completed $tick
    }
    if($last.row.gameplay.fighter.action -ne '00000000' -or $last.stock_stats.Substring(12,2) -ne '00'){throw 'Expected natural death/stock exhaustion at176'}
    Move-To '801a4ff0' '8016cfe0'
    $point=Capture-Point 'before_outcome_poll' '8016cfe0' '7c0802a6'
    Move-To '8016cfe0' '8016c35c'
    $point=Capture-Point 'outcome_function_entry' '8016c35c' '7c0802a6'
    $returnPC=$point.lr.ToLower()
    if($returnPC -notin @('8016d294','8016d2cc')){throw 'Unexpected outcome caller'}
    Move-To '8016c35c' $returnPC
    $point=Capture-Point 'outcome_return_before_store' $returnPC '987f0008'
    if($point.r3 -ne '00000004'){throw 'Unexpected outcome return'}
    Move-To $returnPC '8016d300'
    $point=Capture-Point 'after_outcome_phase_store' '8016d300' '4800000c'
    Move-To '8016d300' '801a4ff0'
    $last=Capture-Completed 177
    Move-To '801a4ff0' '8016e9c8'
    } else {
        $result.tick_budget=0
        Progress 'capture_complete' 0 -WindowState
        Move-To '801b6428' '8016e9c8'
    }
    $point=Capture-Point 'vs_exit_entry' '8016e9c8' '7c0802a6'
    $exitPointer=[Convert]::ToUInt32($point.r3,16)
    Move-To '8016e9c8' '8016ea38'
    $export=Capture-Export 'after_result_generation' '8016ea38' '387e000c' $exitPointer
    Move-To '8016ea38' '801b65ec'
    Check-Stop '801b65ec' '7c7e1b78'
    $exportPointer=[Convert]::ToUInt32((Request 'p3'),16)
    if($exportPointer -ne $exitPointer){throw 'Mode exit received another result object'}
    $export=Capture-Export 'target_mode_exit' '801b65ec' '7c7e1b78' $exportPointer
    $result.status='natural_game_over_export_observed'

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
if ($result.status -ne 'natural_game_over_export_observed') { exit 2 }
