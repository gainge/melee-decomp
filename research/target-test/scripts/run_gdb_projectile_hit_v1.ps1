param([ValidatePattern('^[a-z0-9-]+$')][string]$Trial = 'projectile-hit-01', [ValidateSet(500)][int]$Count = 500, [ValidateRange(0,500)][int]$PauseMs = 0, [switch]$Connected, [switch]$FixedRTC, [ValidateSet('Continue','Step')][string]$AdvanceMode = 'Continue', [ValidateSet(0,1)][int]$CPUCore = 1, [ValidatePattern('^[a-z0-9-]+\.dtm$')][string]$MovieName = 'pichu-route-aligned-v1.dtm', [ValidateRange(30,1800)][int]$MaxSeconds = 1200, [ValidateRange(60,120)][int]$StopWaitSeconds = 120)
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
$saveSource='C:\Users\gaing\AppData\Roaming\Dolphin Emulator\GC\MemoryCardA.USA.raw'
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
$result = [ordered]@{ status='running'; scope='Successful route with original invocation observer plus read-only Pichu part-map prefixes and interpolation links at the existing 97 joint boundaries'; pause_ms=$PauseMs; connected_requested=[bool]$Connected; fixed_rtc=[bool]$FixedRTC; advance_mode=$AdvanceMode; cpu_core=$CPUCore; cpu_thread=$false; debugger_cli=$true; port=$port; initial_save_sha256=$saveHash; movie_sha256=(Get-FileHash $movie -Algorithm SHA256).Hash.ToLower(); samples=@(); dolphin_sha256=(Get-FileHash (Join-Path $runtime 'Dolphin.exe') -Algorithm SHA256).Hash.ToLower(); script_sha256=(Get-FileHash $PSCommandPath -Algorithm SHA256).Hash.ToLower() }
$result.schema_version=2
$result.runner_version='projectile-hit-v1'

$result.projectile_points=@();$result.projectile_boundaries=@();$result.projectile_lifecycle_points=@();$result.projectile_control_ranges=@();$result.projectile_window=@(148,150)
$script:projectileArmed=$false;$script:projectileCurrent=$null;$script:projectileInvocation=0
$projectileSites=[ordered]@{
    '80269c5c'=@{kind='wrapper_entry';word='7c0802a6';resume='80269c60';resume_word='90010004'}
    '80269c74'=@{kind='wrapper_after_reset';word='7fe3fb78';resume='80269c78';resume_word='48006771'}
    '80269c8c'=@{kind='wrapper_after_resolution';word='80010024';resume='80269c90';resume_word='83e1001c'}
    '8026f9ac'=@{kind='damage_log';word='7c0802a6';resume='8026f9f0';resume_word='4800002c'}
}
$projectileLifeSites=@('80267af0','8026a8ec','8026ae48','80390314')

$result.partmap_points=@()
$result.joint_points=@()
$result.scheduler_points=@()
$result.scheduler_events=@()
$result.scheduler_control_ranges=@()
$schedulerSites=[ordered]@{
    '80390028'=@{kind='gobj_constructor_fields';word='b37f0000';resume='80390074';resume_word='418200ac'}
    '8038fe0c'=@{kind='proc_queued';word='7fc3f378';resume='8038fe10';resume_word='bb610024'}
    '8038feb8'=@{kind='proc_free';word='4bfeae69';resume='8038febc';resume_word='8001001c'}
    '8038ff38'=@{kind='proc_free_all';word='4bfeade9';resume='8038ff3c';resume_word='7f7cdb78'}
}
$script:schedulerActive=@{}
$result.invocation_events=@()
$result.invocation_control_ranges=@()
$result.invocation_window=@(154,157)
$script:invocationArmed=$false
$invocationSites=[ordered]@{
    '80390d64'=@{kind='pass_begin';word='3b800000';resume='80390d68';resume_word='3ba00000'}
    '80390d80'=@{kind='visit';word='801b0004';resume='80390d84';resume_word='808dc19c'}
    '80390df8'=@{kind='invoke';word='7d8803a6';resume='80390dfc';resume_word='4e800021'}
    '80390e00'=@{kind='return';word='801b0004';resume='80390e04';resume_word='900dc190'}
    '80390e84'=@{kind='advance';word='836dc190';resume='80390e88';resume_word='281b0000'}
    '80390ea4'=@{kind='pass_end';word='bb010010';resume='80390ea8';resume_word='80010034'}
}

$result.lifecycle_points=@()
$result.lifecycle_control_ranges=@()
$result.lifecycle_boundaries=@()
$result.lifecycle_window=@(154,180)
$lifeSites=[ordered]@{
    '80267af0'=@{kind='item_identity_initialized';mode='fixed';word='4bfffe89';resume='80267af4'}
    '8026a8ec'=@{kind='item_destroy_requested';mode='fixed';word='7c0802a6';resume='8026a8f0'}
    '8026ae48'=@{kind='item_userdata_free';mode='fixed';word='4810fed9';resume='8026ae4c'}
    '80390314'=@{kind='gobj_unlinked_free';mode='fixed';word='4bfeaa0d';resume='80390318'}
    '80008440'=@{kind='victims_clear';mode='leaf';word='38800000';resume=''}
    '800084fc'=@{kind='victims_copy';mode='leaf';word='81230074';resume=''}
    '80008688'=@{kind='victims_insert_1';mode='leaf';word='3800000c';resume=''}
    '80008820'=@{kind='victims_insert_2';mode='leaf';word='3800000c';resume=''}
    '800089b8'=@{kind='victims_remove_1';mode='leaf';word='38000002';resume=''}
    '80008a5c'=@{kind='victims_update';mode='leaf';word='80030000';resume=''}
 }
$script:lifeFighter=0
$script:lifeArmed=$false
$result.audio_backend_requested='No Audio Output'
$result.damage_points=@()
$result.damage_event_ranges=@()
$result.boundary_points=@()
$result.terminal_points=@()
$result.export_points=@()
$result.terminal_samples=@()
$result.terminal_trigger=$null
$result.geometry_points=@()
$result.damage_geometry=@()
$result.input_first_difference=$null
$result.input_prediction_count=0
$result.prefix_event_end=$null
$result.first_target_tick=$null
$result.tick_limit=$Count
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
    Expect-OK ('Z0,'+$next+',4');Expect-OK ('z0,'+$old+',4')
    do {
        $reply=Request 'c';if($reply -notmatch '^T05'){throw 'Unexpected continue reply'}
        $pc=(Request 'p40').ToLower()
        if($pc -eq $next){return}
        if($script:projectileArmed -and $projectileSites.Contains($pc)){Capture-ProjectileHook $pc ($events.Count-4);continue}
        if($script:projectileArmed -and $pc -in $projectileLifeSites){Capture-ProjectileLife $pc ($events.Count-4) $next;continue}
        if($script:invocationArmed -and $invocationSites.Contains($pc)){Capture-Invocation $pc ($events.Count-4);continue}
        if($script:schedulerActive.ContainsKey($pc)){Capture-SchedulerEvent $pc ($events.Count-4);continue}
        if($script:lifeArmed -and $lifeSites.Contains($pc)){Capture-Lifecycle $pc ($events.Count-4) $next;continue}
        if($pc -ne '802d85f4' -or $result.damage_points.Count -ge 20){throw ('Unexpected intermediate stop '+$pc)}
        $start=$events.Count
        $before=Damage-Point 'damage_callback_entry' '802d85f4' '7c0802a6'
        $remaining=10-($result.damage_points.Count-1)/2
        if($before.targets -ne ('000a'+([int]$remaining).ToString('x4'))){throw 'Unexpected target count before damage'}
        Expect-OK 'Z0,802d8604,4';Expect-OK 'z0,802d85f4,4'
        $reply=Request 'c';if($reply -notmatch '^T05'){throw 'Damage callback did not return from counter update'}
        $after=Damage-Point 'after_counter_update' '802d8604' '38600001'
        if($after.targets -ne ('000a'+([int]($remaining-1)).ToString('x4')) -or $before.counters -ne $after.counters){throw 'Damage did not decrement exactly one target in the same tick'}
        Expect-OK 'z0,802d8604,4'
        if($remaining -gt 1){Expect-OK 'Z0,802d85f4,4'}
        $result.damage_event_ranges+=,@($start,$events.Count)
    } while($true)
}
function Checked-Address([string]$value,[int]$size) {
    $address=[Convert]::ToUInt32($value,16)
    if($address%4 -ne 0 -or $address -lt 2147483648 -or $address+$size -gt 2172649472){throw 'Geometry pointer out of bounds'}
    return [long]$address
}



function Invocation-Arm([bool]$enable) {
    $start=$events.Count
    foreach($pc in $invocationSites.Keys){
        if($enable){Expect-OK ('Z0,'+$pc+',4')}else{Expect-OK ('z0,'+$pc+',4')}
    }
    $script:invocationArmed=$enable
    $result.invocation_control_ranges+=@{enabled=$enable;event_range=@($start,$events.Count)}
}
function Capture-Invocation([string]$pc,[int]$start) {
    if($result.invocation_events.Count -ge 6000){throw 'Invocation event budget exceeded'}
    $site=$invocationSites[$pc];Check-Stop $pc $site.word
    $regs=[ordered]@{}
    foreach($r in @('3','c','18','1b','1c','1e','1f','43')){$regs[$r]=(Request ('p'+$r)).ToLower()}
    $point=[ordered]@{index=$result.invocation_events.Count;kind=$site.kind;pc=$pc;registers=$regs;
        counters=(Memory '80479d58' 12);globals=(Memory '804d7830' 24);current_owner=(Memory '804d781c' 4);
        delayed=(Memory '804ce3e4' 16);process_data=$null;owner_pointer=$null;owner_header=$null;
        resume_pc=$site.resume;after_counters=$null;after_registers=$null;event_range=$null}
    # Only decision/call boundaries have a qualified live process. In particular,
    # advance can retain r27 after delayed destruction, so never dereference it.
    if($site.kind -in @('visit','invoke')){
        $address=Checked-Address $regs['1b'] 24
        $point.process_data=Memory $regs['1b'] 24
        $point.owner_pointer=$point.process_data.Substring(32,8)
        $ownerAddress=Checked-Address $point.owner_pointer 8
        $point.owner_header=Memory $point.owner_pointer 8
    }
    Expect-OK ('Z0,'+$site.resume+',4');Expect-OK ('z0,'+$pc+',4')
    $reply=Request 'c';if($reply -notmatch '^T05'){throw 'Invocation instruction did not resume'}
    Check-Stop $site.resume $site.resume_word
    $point.after_counters=Memory '80479d58' 12
    $point.after_registers=[ordered]@{'1b'=(Request 'p1b').ToLower();'43'=(Request 'p43').ToLower()}
    if($point.after_counters -ne $point.counters){throw 'Invocation instruction crossed counters'}
    Expect-OK ('z0,'+$site.resume+',4');Expect-OK ('Z0,'+$pc+',4')
    $point.event_range=@($start,$events.Count);$result.invocation_events+=$point
    if($site.kind -in @('pass_begin','pass_end')){Progress 'invocation_pass' ($site.kind+' '+$point.counters+' events='+$result.invocation_events.Count) | Out-Host}
}

function Scheduler-Arm([string]$phase,[bool]$enable) {
    $start=$events.Count
    $pcs=@($schedulerSites.Keys);if($phase -eq 'setup'){$pcs=@('80390028')}
    foreach($pc in $pcs){
        if($enable){Expect-OK ('Z0,'+$pc+',4');$script:schedulerActive[$pc]=$true}
        else{Expect-OK ('z0,'+$pc+',4');$script:schedulerActive.Remove($pc)}
    }
    $result.scheduler_control_ranges+=@{phase=$phase;enabled=$enable;event_range=@($start,$events.Count)}
}
function Capture-SchedulerEvent([string]$pc,[int]$start) {
    if($result.scheduler_events.Count -ge 4096){throw 'Scheduler event budget exceeded'}
    $site=$schedulerSites[$pc];Check-Stop $pc $site.word
    $regs=[ordered]@{}
    foreach($r in @('3','4','1a','1b','1c','1d','1e','1f')){$regs[$r]=(Request ('p'+$r)).ToLower()}
    $point=[ordered]@{index=$result.scheduler_events.Count;kind=$site.kind;pc=$pc;registers=$regs;counters=(Memory '80479d58' 12);pointer=$null;before=$null;after=$null;owner_pointer=$null;owner=$null;resume_pc=$site.resume;after_counters=$null;event_range=$null}
    if($site.kind -eq 'gobj_constructor_fields'){
        $point.pointer=$regs['1f'];$address=Checked-Address $point.pointer 56
        $point.before=Memory $point.pointer 56
    } else {
        if($site.kind -eq 'proc_queued'){$point.pointer=$regs['1e']}
        else{if($regs['3'] -ne '804ce3b8'){throw 'Wrong process allocator'};$point.pointer=$regs['4']}
        $address=Checked-Address $point.pointer 24
        $point.before=Memory $point.pointer 24
        $point.owner_pointer=$point.before.Substring(32,8)
        $ownerAddress=Checked-Address $point.owner_pointer 56
        # The owner GObj is still allocated, even when its userdata has been removed.
        $point.owner=Memory $point.owner_pointer 56
    }
    Expect-OK ('Z0,'+$site.resume+',4');Expect-OK ('z0,'+$pc+',4')
    $reply=Request 'c';if($reply -notmatch '^T05'){throw 'Scheduler event did not reach next instruction'}
    Check-Stop $site.resume $site.resume_word
    $point.after_counters=Memory '80479d58' 12
    if($point.after_counters -ne $point.counters){throw 'Scheduler helper crossed counter boundary'}
    # Only constructor/setup records have a live after-payload. Never read a freed process.
    if($site.kind -eq 'gobj_constructor_fields'){$point.after=Memory $point.pointer 56}
    elseif($site.kind -eq 'proc_queued'){$point.after=Memory $point.pointer 24}
    Expect-OK ('z0,'+$site.resume+',4');Expect-OK ('Z0,'+$pc+',4')
    $point.event_range=@($start,$events.Count);$result.scheduler_events+=$point
    Progress 'scheduler_event' ($point.index.ToString()+' '+$site.kind+' '+$point.pointer) | Out-Host
}
function Capture-Scheduler([int]$tick) {
    $start=$events.Count
    $init=Memory '804ce380' 12
    $pmax=[Convert]::ToUInt32($init.Substring(0,2),16);$smax=[Convert]::ToUInt32($init.Substring(4,2),16)
    if($pmax -gt 63 -or $smax -gt 31){throw 'Unexpected scheduler dimensions'}
    $maskPointer=$init.Substring(16,8);$maskAddress=Checked-Address $maskPointer 8;$mask=Memory $maskPointer 8
    $pHeads=Memory '804d782c' 4;$pTails=Memory '804d7828' 4
    $ph=Checked-Address $pHeads (4*($pmax+1));$pt=Checked-Address $pTails (4*($pmax+1))
    $heads=Memory $pHeads (4*($pmax+1));$tails=Memory $pTails (4*($pmax+1))
    $objects=@();$seen=@{}
    for($link=0;$link -le $pmax;$link++){
        $current=$heads.Substring(8*$link,8);$previous='00000000';$ordinal=0
        while($current -ne '00000000'){
            if($seen.ContainsKey($current) -or $objects.Count -ge 1024){throw 'Cyclic/oversized scheduler object graph'}
            $seen[$current]=$true;$address=Checked-Address $current 56;$bytes=Memory $current 56
            if($bytes.Substring(4,2) -ne $link.ToString('x2') -or $bytes.Substring(24,8) -ne $previous){throw 'Scheduler object p-link/backlink differs'}
            $objects+=@{pointer=$current;plink=$link;ordinal=$ordinal;data=$bytes};$previous=$current;$current=$bytes.Substring(16,8);$ordinal++
        }
        if($tails.Substring(8*$link,8) -ne $previous){throw 'Scheduler object tail differs'}
    }
    $globals=Memory '804d7830' 24;$currentOwner=Memory '804d781c' 4;$delayed=Memory '804ce3e4' 16
    $queuePointer=$globals.Substring(32,8);$indexPointer=$globals.Substring(40,8)
    $qh=Checked-Address $queuePointer (4*($smax+1));$qi=Checked-Address $indexPointer (4*($smax+1)*($pmax+1))
    $queueHeads=Memory $queuePointer (4*($smax+1));$queueIndex=Read-Block $qi (4*($smax+1)*($pmax+1))
    $procs=@();$seenProcs=@{}
    for($priority=0;$priority -le $smax;$priority++){
        $current=$queueHeads.Substring(8*$priority,8);$previous='00000000';$ordinal=0
        while($current -ne '00000000'){
            if($seenProcs.ContainsKey($current) -or $procs.Count -ge 2048){throw 'Cyclic/oversized process queues'}
            $seenProcs[$current]=$true;$address=Checked-Address $current 24;$bytes=Memory $current 24
            if($bytes.Substring(24,2) -ne $priority.ToString('x2') -or $bytes.Substring(16,8) -ne $previous){throw 'Process priority/backlink differs'}
            $owner=$bytes.Substring(32,8);if(-not $seen.ContainsKey($owner)){throw 'Process owner absent from object lists'}
            $procs+=@{pointer=$current;slink=$priority;ordinal=$ordinal;data=$bytes};$previous=$current;$current=$bytes.Substring(8,8);$ordinal++
        }
    }
    $result.scheduler_points+=@{tick=$tick;init=$init;mask_pointer=$maskPointer;mask=$mask;plink_heads_pointer=$pHeads;plink_tails_pointer=$pTails;plink_heads=$heads;plink_tails=$tails;objects=$objects;globals=$globals;current_owner=$currentOwner;delayed=$delayed;queue_heads_pointer=$queuePointer;queue_index_pointer=$indexPointer;queue_heads=$queueHeads;queue_index=$queueIndex;procs=$procs;event_range=@($start,$events.Count)}
    Progress 'scheduler_snapshot' ($tick.ToString()+' objects='+$objects.Count+' procs='+$procs.Count) | Out-Host
}

function Projectile-Item([string]$gobjPointer) {
    $s=Lifecycle-LiveItem $gobjPointer
    $ip=Checked-Address $s.item_pointer 4044
    $s.data=Read-Block $ip 4044
    if($s.data.Substring(0,64) -ne $s.item_header){throw 'Projectile Item header overlap changed'}
    $s.root_pointer=$s.gobj.Substring(80,8);$ja=Checked-Address $s.root_pointer 136
    $s.root_data=Memory $s.root_pointer 136;$s.hit_joints=@()
    for($h=0;$h -lt 4;$h++){
        $off=0x5d4+0x13c*$h
        if($s.data.Substring(2*$off,8) -eq '00000000'){continue}
        $jp=$s.data.Substring(2*($off+72),8)
        if($jp -eq '00000000'){continue}
        $ja=Checked-Address $jp 136
        $s.hit_joints+=@{index=$h;pointer=$jp;data=(Memory $jp 136)}
    }
    return $s
}
function Projectile-FromData([string]$itemPointer) {
    $ip=Checked-Address $itemPointer 4044
    $gp=Memory ($ip+4).ToString('x') 4
    $s=Projectile-Item $gp
    if($s.item_pointer -ne $itemPointer){throw 'Projectile userdata binding changed'}
    return $s
}
function Projectile-Boundary([int]$tick) {
    $start=$events.Count;$geometry=$result.geometry_points[-1]
    if($geometry.tick -ne $tick){throw 'Projectile boundary lacks existing geometry'}
    $point=@{tick=$tick;counters=(Memory '80479d58' 12);next_serial=(Memory '804d6d10' 4);items=@();event_range=$null}
    foreach($s in $geometry.items){$point.items+=Projectile-Item $s.gobj_pointer}
    $point.event_range=@($start,$events.Count);$result.projectile_boundaries+=$point
    Progress 'projectile_boundary' ($tick.ToString()+' items='+$point.items.Count) | Out-Host
}
function Projectile-Arm([bool]$enable) {
    $start=$events.Count
    foreach($pc in @($projectileSites.Keys)+$projectileLifeSites){
        if($enable){Expect-OK ('Z0,'+$pc+',4')}else{Expect-OK ('z0,'+$pc+',4')}
    }
    if($null -ne $script:projectileCurrent){throw 'Projectile window boundary inside collision wrapper'}
    $script:projectileArmed=$enable
    $result.projectile_control_ranges+=@{enabled=$enable;event_range=@($start,$events.Count)}
}
function Capture-ProjectileLife([string]$pc,[int]$start,[string]$pending) {
    $old=$result.lifecycle_points;$result.lifecycle_points=$result.projectile_lifecycle_points
    try{Capture-Lifecycle $pc $start $pending}
    finally{$result.projectile_lifecycle_points=$result.lifecycle_points;$result.lifecycle_points=$old}
    $p=$result.projectile_lifecycle_points[-1]
    if($null -ne $script:projectileCurrent -and $p.kind -in @('item_userdata_free','gobj_unlinked_free') -and $p.subject.gobj_pointer -eq $script:projectileCurrent.gobj_pointer){$script:projectileCurrent.retired=$true}
}
function Capture-ProjectileHook([string]$pc,[int]$start) {
    if($result.projectile_points.Count -ge 256){throw 'Projectile hook event budget exceeded'}
    $site=$projectileSites[$pc];Check-Stop $pc $site.word
    $regs=[ordered]@{}
    foreach($reg in @('3','4','5','6','7','16','17','1b','1f','43')){$regs[$reg]=(Request ('p'+$reg)).ToLower()}
    $point=@{index=$result.projectile_points.Count;kind=$site.kind;pc=$pc;registers=$regs;counters=(Memory '80479d58' 12);log_count=(Memory '804d6d18' 4);log_table=(Memory '804a0e70' 240);invocation=$null;subject=$null;retired=$false;attacker=$null;victim=$null;fighter=$null;after_log_count=$null;after_log_table=$null;after_attacker=$null;after_victim=$null;after_counters=$null;event_range=$null}
    if($site.kind -eq 'wrapper_entry'){
        if($null -ne $script:projectileCurrent){throw 'Nested collision wrapper requires a new observer version'}
        $point.subject=Projectile-Item $regs['3']
        $script:projectileCurrent=@{id=$script:projectileInvocation;gobj_pointer=$regs['3'];retired=$false}
        $script:projectileInvocation++
    }
    if($null -eq $script:projectileCurrent){throw 'Projectile hook outside observed collision wrapper'}
    $point.invocation=$script:projectileCurrent.id
    if($site.kind -in @('wrapper_after_reset','wrapper_after_resolution')){
        if($regs['1f'] -ne $script:projectileCurrent.gobj_pointer){throw 'Collision wrapper subject changed'}
        $point.retired=$script:projectileCurrent.retired
        if(-not $point.retired){$point.subject=Projectile-Item $regs['1f']}
        if($site.kind -eq 'wrapper_after_reset' -and $point.log_count -ne '00000000'){throw 'Damage log did not reset'}
    }
    if($site.kind -eq 'damage_log'){
        $type=[Convert]::ToInt32($regs['3'],16)
        if($type -notin @(1,2)){throw 'Unknown damage-log source type'}
        $expectedLR=if($type -eq 2){'80270bf4'}else{'802705e8'}
        if($regs['43'] -ne $expectedLR){throw 'Unqualified damage-log caller'}
        if([Convert]::ToUInt32($point.log_count,16) -ge 15){throw 'Damage-log overflow path'}
        $point.fighter=Capture-Gameplay
        if($type -eq 2){$point.attacker=Projectile-FromData $regs['4']}
        else{
            if($regs['4'] -ne $point.fighter.fighter_pointer){throw 'Non-primary fighter damage source'}
            $fp=Checked-Address $regs['4'] 9196
            $point.attacker=@{fighter_pointer=$regs['4'];data=(Read-Block $fp 9196)}
        }
        $point.victim=Projectile-FromData $regs['6']
        if($point.victim.gobj_pointer -ne $script:projectileCurrent.gobj_pointer){throw 'Damage-log victim differs from wrapper subject'}
    }
    Expect-OK ('Z0,'+$site.resume+',4');Expect-OK ('z0,'+$pc+',4')
    $reply=Request 'c';if($reply -notmatch '^T05'){throw 'Projectile hook resume failed'}
    Check-Stop $site.resume $site.resume_word
    $point.after_counters=Memory '80479d58' 12
    if($point.counters -ne $point.after_counters){throw 'Projectile hook crossed tick boundary'}
    if($site.kind -eq 'damage_log'){
        $point.after_log_count=Memory '804d6d18' 4;$point.after_log_table=Memory '804a0e70' 240
        if([Convert]::ToUInt32($point.after_log_count,16) -ne [Convert]::ToUInt32($point.log_count,16)+1){throw 'Damage-log append count differs'}
        $expected=$regs['3']+$regs['4']+$regs['5']+$regs['7']
        if($point.after_log_table.Substring(32*[Convert]::ToInt32($point.log_count,16),32) -ne $expected){throw 'Damage-log append fields differ'}
        if($type -eq 2){$point.after_attacker=Projectile-FromData $regs['4']}
        else{$point.after_attacker=@{fighter_pointer=$regs['4'];data=(Read-Block $fp 9196)}}
        $point.after_victim=Projectile-FromData $regs['6']
    }
    Expect-OK ('z0,'+$site.resume+',4');Expect-OK ('Z0,'+$pc+',4')
    if($site.kind -eq 'wrapper_after_resolution'){$script:projectileCurrent=$null}
    $point.event_range=@($start,$events.Count);$result.projectile_points+=$point
    if($site.kind -eq 'damage_log'){Progress 'projectile_damage_log' ($point.counters+' type='+$type+' invocation='+$point.invocation) | Out-Host}
}


function Lifecycle-Boundary([int]$tick) {
    $start=$events.Count
    $serial=Memory '804d6d10' 4
    $result.lifecycle_boundaries+=@{tick=$tick;next_serial=$serial;event_range=@($start,$events.Count)}
}
function Lifecycle-Arm([bool]$enable) {
    $start=$events.Count
    foreach($pc in $lifeSites.Keys){
        if($enable){Expect-OK ('Z0,'+$pc+',4')}else{Expect-OK ('z0,'+$pc+',4')}
    }
    $script:lifeArmed=$enable
    $result.lifecycle_control_ranges+=@{enabled=$enable;event_range=@($start,$events.Count)}
}
function Lifecycle-LiveItem([string]$gobjPointer,[string]$itemPointer='') {
    $objAddress=Checked-Address $gobjPointer 56
    $gobj=Memory $gobjPointer 56
    if($gobj.Substring(0,6) -ne '000609' -or $gobj.Substring(14,2) -ne '06'){throw 'Lifecycle live item GObj mismatch'}
    $observed=$gobj.Substring(88,8)
    if($itemPointer -ne '' -and $observed -ne $itemPointer){throw 'Lifecycle userdata argument mismatch'}
    $ip=Checked-Address $observed 32
    $head=Memory $observed 32
    if($head.Substring(8,8) -ne $gobjPointer){throw 'Lifecycle entity backlink mismatch'}
    return @{gobj_pointer=$gobjPointer;item_pointer=$observed;gobj=$gobj;item_header=$head}
}
function Capture-Lifecycle([string]$pc,[int]$start,[string]$pending) {
    if($result.lifecycle_points.Count -ge 4096){throw 'Lifecycle capture budget exceeded'}
    $site=$lifeSites[$pc]
    Check-Stop $pc $site.word
    $regs=[ordered]@{}
    foreach($reg in @('3','4','5','1a','1c','1f','43')){$regs[$reg]=(Request ('p'+$reg)).ToLower()}
    $point=[ordered]@{index=$result.lifecycle_points.Count;kind=$site.kind;pc=$pc;registers=$regs;counters=(Memory '80479d58' 12);subject=$null;capsule_pointer=$null;hitbox_index=$null;capsule_before=$null;capsule_after=$null;copy_source=$null;resume_pc=$null;resume_word=$null;return_r3=$null;after_counters=$null;event_range=$null}
    if($site.kind -eq 'item_identity_initialized'){
        $point.subject=Lifecycle-LiveItem $regs['1a'] $regs['1c']
    } elseif($site.kind -eq 'item_destroy_requested'){
        $point.subject=Lifecycle-LiveItem $regs['3']
    } elseif($site.kind -eq 'item_userdata_free'){
        if($regs['3'] -ne '804a0be0'){throw 'Wrong item allocator'}
        $ip=Checked-Address $regs['4'] 32
        $entity=Memory ($ip+4).ToString('x') 4
        $point.subject=Lifecycle-LiveItem $entity $regs['4']
    } elseif($site.kind -eq 'gobj_unlinked_free'){
        if($regs['3'] -ne '804ce38c'){throw 'Wrong GObj allocator'}
        $objAddress=Checked-Address $regs['4'] 56
        # Userdata may already be freed. Read only the GObj, before its own free call.
        $point.subject=@{gobj_pointer=$regs['4'];gobj=(Memory $regs['4'] 56)}
    } else {
        $cap=$regs['3'];if($site.kind -eq 'victims_copy'){$cap=$regs['4']}
        $capAddress=[Convert]::ToUInt32($cap,16)
        $delta=$capAddress-$script:lifeFighter-2324
        if($delta -ge 0 -and $delta -lt 1248 -and $delta%312 -eq 0){
            $point.capsule_pointer=$cap;$point.hitbox_index=[int]($delta/312)
            $point.capsule_before=Memory $cap 312
            if($site.kind -eq 'victims_copy'){
                $srcAddress=Checked-Address $regs['3'] 312
                $point.copy_source=Memory $regs['3'] 312
            }
        }
    }
    $resume=$site.resume
    if($site.mode -eq 'leaf'){$resume=$regs['43']}
    if($resume -eq $pending -or $lifeSites.Contains($resume) -or [Convert]::ToUInt32($resume,16)%4 -ne 0){throw 'Lifecycle resume conflicts with active breakpoint'}
    $point.resume_pc=$resume;$point.resume_word=Memory $resume 4
    Expect-OK ('Z0,'+$resume+',4');Expect-OK ('z0,'+$pc+',4')
    $reply=Request 'c';if($reply -notmatch '^T05'){throw 'Lifecycle did not reach return/next instruction'}
    Check-Stop $resume $point.resume_word
    $point.return_r3=(Request 'p3').ToLower()
    $point.after_counters=Memory '80479d58' 12
    if($point.counters -ne $point.after_counters){throw 'Lifecycle crossed gameplay boundary'}
    if($null -ne $point.capsule_pointer){$point.capsule_after=Memory $point.capsule_pointer 312}
    Expect-OK ('z0,'+$resume+',4');Expect-OK ('Z0,'+$pc+',4')
    $point.event_range=@($start,$events.Count)
    $result.lifecycle_points+=$point
    if($site.mode -ne 'leaf' -or $null -ne $point.hitbox_index){Progress 'lifecycle' ($point.index.ToString()+' '+$site.kind+' '+$point.counters+' hitbox='+$point.hitbox_index) | Out-Host}
}

function Item-Geometry([string]$gobjPointer) {
    $gobjPointer=$gobjPointer.ToLower()
    $address=Checked-Address $gobjPointer 56
    $gobj=Memory $gobjPointer 56
    if($gobj.Substring(0,6) -ne '000609' -or $gobj.Substring(14,2) -ne '06'){throw 'Wrong item GObj classifier/plink/userdata kind'}
    $itemPointer=$gobj.Substring(88,8);$item=Checked-Address $itemPointer 4044
    $head=Memory $itemPointer 88
    if($head.Substring(8,8) -ne $gobjPointer.ToLower()){throw 'Item entity backlink differs'}
    $record=@{gobj_pointer=$gobjPointer.ToLower();gobj=$gobj;item_pointer=$itemPointer;item_header=$head}
    if($head.Substring(32,8) -eq '000000d1') {
        $record.target_joint=Memory ($item+3540).ToString('x') 4
        $record.hurt_capsules=Memory ($item+2760).ToString('x') 140
    }
    return $record
}
function Capture-Geometry($row,[int]$tick) {
    $start=$events.Count
    $table=Memory '804d782c' 4;$tableAddress=Checked-Address $table 40
    $head=Memory ($tableAddress+36).ToString('x') 4
    $slots=Memory '8049ec64' 84
    $items=@();$seen=@{};$current=$head
    while($current -ne '00000000') {
        if($seen.ContainsKey($current) -or $items.Count -ge 64){throw 'Cyclic or oversized item list'}
        $seen[$current]=$true;$item=Item-Geometry $current;$items+=$item;$current=$item.gobj.Substring(16,8)
    }
    $fighter=Checked-Address $row.gameplay.fighter_pointer 9196
    $point=@{tick=$tick;list_table_pointer=$table;list_head_pointer=$head;stage_target_slots=$slots;items=$items;fighter_pointer=$row.gameplay.fighter_pointer;fighter_hit_capsules=(Memory ($fighter+2324).ToString('x') 1248);fighter_facing=(Memory ($fighter+44).ToString('x') 8);fighter_ground_air=(Memory ($fighter+224).ToString('x') 4)}
    $point.event_range=@($start,$events.Count);$result.geometry_points+=$point
}
function Capture-JointBindings($row,[int]$tick) {
    $start=$events.Count
    $fp=Checked-Address $row.gameplay.fighter_pointer 9196
    $table=Memory '804d6544' 4
    $tableAddress=Checked-Address $table 128
    $kindTable=Memory ($tableAddress+23*4).ToString('x') 4
    $kindAddress=Checked-Address $kindTable 12
    $descriptor=Memory $kindTable 12
    $count=[Convert]::ToUInt32($descriptor.Substring(16,8),16)
    if($count -lt 1 -or $count -gt 140){throw 'Invalid fighter parts count'}
    $parts=Memory ($fp+1512).ToString('x') 4
    $partsAddress=Checked-Address $parts (16*$count)
    $partRecords=Memory $parts (16*$count)
    $rootJoint=$row.gameplay.gobj.Substring(80,8)
    $nodes=@();$seen=@{}
    for($part=0;$part -lt $count;$part++) {
        $joint=$partRecords.Substring($part*32,8)
        if($joint -eq '00000000'){continue}
        if($seen.ContainsKey($joint)){throw 'Duplicate main fighter joint in part table'}
        $seen[$joint]=$true
        $address=Checked-Address $joint 136
        # Read only links/flags. No matrix setup, animation evaluation or guest writes.
        $nodes+=@{part_index=$part;pointer=$joint;links_flags=(Memory ($address+8).ToString('x') 16)}
    }
    $result.joint_points+=@{tick=$tick;fighter_pointer=$row.gameplay.fighter_pointer;root_pointer=$rootJoint;table_pointer=$table;kind_table_pointer=$kindTable;descriptor=$descriptor;parts_pointer=$parts;parts_count=$count;parts=$partRecords;nodes=$nodes;event_range=@($start,$events.Count)}
}
function Capture-PartMaps($row,[int]$tick) {
    $start=$events.Count
    $fp=Checked-Address $row.gameplay.fighter_pointer 9196
    $point=$result.joint_points[-1]
    if($point.tick -ne $tick -or $point.parts_count -ne 46){throw 'Part-map fixture requires the existing 46-part Pichu boundary'}
    $jointToPart=$point.descriptor.Substring(0,8)
    $partToJoint=$point.descriptor.Substring(8,8)
    $null=Checked-Address $jointToPart 46
    $null=Checked-Address $partToJoint 54
    $animRoot=Memory ($fp+2220).ToString('x') 4
    $null=Checked-Address $animRoot 136
    $jointMap=Memory $jointToPart 46
    # This is a bounded common-part prefix 0..53, not an inferred whole allocation.
    $partMap=Memory $partToJoint 54
    $nodes=@();$seen=@{};$main=@{}
    foreach($node in $point.nodes){$main[$node.pointer]=$true}
    for($part=0;$part -lt $point.parts_count;$part++) {
        $joint=$point.parts.Substring($part*32+8,8)
        if($joint -eq '00000000'){throw 'Unexpected null interpolation slot in this fixture'}
        if($seen.ContainsKey($joint) -or $main.ContainsKey($joint)){throw 'Interpolation joint alias'}
        $seen[$joint]=$true
        $address=Checked-Address $joint 136
        $nodes+=@{part_index=$part;pointer=$joint;links_flags=(Memory ($address+8).ToString('x') 16)}
    }
    $result.partmap_points+=@{tick=$tick;fighter_pointer=$row.gameplay.fighter_pointer;anim_root_pointer=$animRoot;joint_to_part_pointer=$jointToPart;part_to_joint_pointer=$partToJoint;joint_to_part=$jointMap;part_to_joint_prefix=$partMap;nodes=$nodes;event_range=@($start,$events.Count)}
}
function Damage-Point([string]$label,[string]$pc,[string]$word) {
    $start=$events.Count;Check-Stop $pc $word
    $point=@{label=$label;pc=$pc;r3=(Request 'p3');lr=(Request 'p43');counters=(Memory '80479d58' 12);targets=(Memory '8049ed9a' 4);stage_flags=(Memory '8049e74c' 4);match=(Memory '8046b6a0' 48);route=(Memory '80479d30' 6)}
    $point.event_range=@($start,$events.Count);$result.damage_points+=$point
    if($label -eq 'damage_callback_entry'){
        $geoStart=$events.Count;$geo=Item-Geometry $point.r3
        $result.damage_geometry+=@{point_index=($result.damage_points.Count-1);item=$geo;event_range=@($geoStart,$events.Count)}
    }
    Progress 'target_damage' ($label+' '+$point.targets+' '+$point.counters) | Out-Host
    return $point
}
function Capture-Gameplay {
    $row=@{player=(Memory '80453080' 16);stage=(Memory '8049e750' 4);targets=(Memory '8049ed9a' 4);match=(Memory '8046b6a0' 48)}
    if ($row.player.Substring(0,16) -ne '0000000200000018' -or $row.stage -ne '00000038' -or $row.targets -ne ('000a'+([int](10-$result.damage_points.Count/2)).ToString('x4'))) { throw 'Wrong active Pichu/course/targets' }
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
    Progress 'terminal_tick' $tick -WindowState | Out-Host
    return $record
}
function Capture-Point([string]$label,[string]$pc,[string]$word) {
    $start=$events.Count;Check-Stop $pc $word
    $point=@{label=$label;pc=$pc;r3=(Request 'p3');lr=(Request 'p43');counters=(Memory '80479d58' 12);route=(Memory '80479d30' 6);match=(Memory '8046b6a0' 48);stock_stats=(Stock-Stats);targets=(Memory '8049ed9a' 4)}
    $point.event_range=@($start,$events.Count);$result.terminal_points+=$point
    Progress 'terminal_point' ($label+' '+$point.counters+' '+$point.match.Substring(0,18)) -WindowState | Out-Host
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
    if($point.exit_info.Substring(32,2) -ne $result.outcome_hex){throw 'Export outcome differs from observed outcome return'}
    if($point.exit_info.Substring(40,8) -ne $point.match.Substring(72,8)){throw 'Exported frame count differs from stopped match timer'}
    Progress 'export_point' ($label+' frames='+$point.exit_info.Substring(40,8)) -WindowState | Out-Host
    return $point
}
$controlPath=Join-Path $repo 'research\target-test\local\gdb-r21\stable-neutral-01\result.json'
$result.control_sha256=(Get-FileHash $controlPath -Algorithm SHA256).Hash.ToLower()
if($result.control_sha256 -ne '527d380f1e0e260de587c0d93dd8c7522f72b83c37d4760ef0c9092403e889ec'){throw 'Neutral control changed'}
$control=Get-Content $controlPath -Raw | ConvertFrom-Json
$routeControlPath=Join-Path $repo 'research\target-test\local\gdb-r21\route-aligned-01\result.json'
$result.route_control_sha256=(Get-FileHash $routeControlPath -Algorithm SHA256).Hash.ToLower()
if($result.route_control_sha256 -ne '7efbe1b91ac17936dd54e62ecca0a57014ed6aad27c05c2879fc292f99835056'){throw 'Route control changed'}
$routeControl=Get-Content $routeControlPath -Raw | ConvertFrom-Json
$recipe=Join-Path $repo 'research\target-test\local\gdb-r21\pichu-route-candidate-v1.json'
$result.recipe_sha256=(Get-FileHash $recipe -Algorithm SHA256).Hash.ToLower()
Copy-Item $recipe (Join-Path $root 'route-recipe.json')
$logicalRecipe=Get-Content $recipe -Raw | ConvertFrom-Json
$alignmentRecipe=Join-Path $repo 'research\target-test\local\gdb-r21\pichu-route-aligned-v1.json'
Copy-Item $alignmentRecipe (Join-Path $root 'alignment-recipe.json')
$result.alignment_recipe_sha256=(Get-FileHash $alignmentRecipe -Algorithm SHA256).Hash.ToLower()
if($result.movie_sha256 -ne 'd4bf9f0099daabd6253ac24a4188e2d84ceeb7401d9645dae500e21df1d17836' -or $CPUCore -ne 1 -or -not $Connected -or -not $FixedRTC -or $AdvanceMode -ne 'Continue'){throw 'Candidate fixture/settings changed'}

$bindingControlPath=Join-Path $repo 'research\target-test\local\gdb-r21\route-aligned-03\result.json'
$result.binding_control_sha256=(Get-FileHash $bindingControlPath -Algorithm SHA256).Hash.ToLower()
if($result.binding_control_sha256 -ne '677374716af128af1b353afa47585067e36af281a5921c1d93e6bf677eabdc11'){throw 'Full-route binding control changed'}
$bindingControl=Get-Content -LiteralPath $bindingControlPath -Raw | ConvertFrom-Json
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
        if($i -lt 180){Require-EqualRecord $row $routeControl.samples[$i] ('route-prefix-'+($i+1))}
        Require-EqualRecord $row $bindingControl.samples[$i] ('full-route-'+($i+1))
        if($i -ge 84){
            $entry=if($i-84 -lt $logicalRecipe.expanded_entries.Count){$logicalRecipe.expanded_entries[$i-84]}else{@{buttons='';axes=@(128,128,128,128)}}
            $bits=@{A=256;B=512;X=1024;Y=2048;Z=16;L=64;R=32;S=4096};$button=0
            foreach($letter in $entry.buttons.ToCharArray()){$button=$button -bor $bits[[string]$letter]}
            $expectedRaw=$button.ToString('x4')+(($entry.axes | ForEach-Object { (([int]$_-128+256)%256).ToString('x2') }) -join '')
            $result.input_prediction_count++
            if($row.raw.Substring(0,12) -ne $expectedRaw){$result.input_first_difference=@{tick=($i+1);source_entry_one_based=($i-83);expected_raw_prefix=$expectedRaw;actual_raw_prefix=$row.raw.Substring(0,12)}}
        }
        $boundaryStart=$events.Count
        $boundary=@{tick=($i+1);stage_flags=(Memory '8049e74c' 4);stock_stats=(Stock-Stats)}
        $boundary.event_range=@($boundaryStart,$events.Count);$result.boundary_points+=$boundary
        if(([Convert]::ToUInt32($boundary.stage_flags,16) -band 32) -ne 0 -and $row.gameplay.targets -ne '000a0000'){throw 'Completion flag before final target'}
        if($i -eq 0 -or ($i -ge 84 -and $i -lt 180)){Capture-Geometry $row ($i+1);Capture-JointBindings $row ($i+1);Capture-PartMaps $row ($i+1)}
        if($i+1 -in @(148,149,150)){Projectile-Boundary ($i+1)}
        if($i -eq 147){Projectile-Arm $true}
        if($i -eq 149){Projectile-Arm $false}
        if($i -ge 153 -and $i -le 179){Lifecycle-Boundary ($i+1)}
        if($i -eq 153){$script:lifeFighter=Checked-Address $row.gameplay.fighter_pointer 9196;Lifecycle-Arm $true}
        if($i -eq 179){Lifecycle-Arm $false}
        if($i+1 -in @(154,157,168,180)){Capture-Scheduler ($i+1)}
        if($i -eq 153){Scheduler-Arm 'gameplay' $true;Invocation-Arm $true}
        if($i -eq 179){Scheduler-Arm 'gameplay' $false}
        if($i -eq 156){Invocation-Arm $false}
        if($null -ne $result.input_first_difference){break}
        if($i -eq 83){$result.prefix_event_end=$events.Count;Expect-OK 'Z0,802d85f4,4'}
        $match=$row.gameplay.match
        if ($match.Substring(0,2) -ne '00' -or $match.Substring(16,2) -ne '00') { throw 'Match phase/outcome changed' }
        if ($null -eq $result.first_hud_tick -and $match.Substring(10,2) -ne '00') { $result.first_hud_tick=$i+1;Write-Output ('HUD enabled at tick '+($i+1)) }
        if ($null -eq $result.first_timer_tick -and $match.Substring(72,8) -ne '00000000') { $result.first_timer_tick=$i+1;Write-Output ('Timer active at tick '+($i+1)) }
        if($result.damage_points.Count -ge 2 -and $null -eq $result.first_target_tick){$result.first_target_tick=$i+1}
        if($row.gameplay.targets -eq '000a0000' -or $boundary.stock_stats.Substring(12,2) -eq '00') {
            $result.terminal_trigger=@{tick=($i+1);targets=$row.gameplay.targets;stock_stats=$boundary.stock_stats;stage_flags=$boundary.stage_flags}
            break
        }
        if ($i+1 -lt $Count) { Move-To '801a4ff0' '801a4de8' }
    }
    $result.tick_budget=$result.samples.Count
    $result.prefix_event_end=$events.Count
    $result.capture_status='pichu_paired_input_capture_pass'
    Progress 'capture_complete' $result.tick_budget -WindowState
    if($null -ne $result.input_first_difference){
        $result.status='route_input_prediction_mismatch'
    } elseif($null -eq $result.terminal_trigger) {
        $result.status='route_horizon_observed'
    } else {
        Expect-OK 'z0,802d85f4,4'
        Move-To '801a4ff0' '8016cfe0'
        $point=Capture-Point 'before_outcome_poll' '8016cfe0' '7c0802a6'
        Move-To '8016cfe0' '8016c35c'
        $point=Capture-Point 'outcome_function_entry' '8016c35c' '7c0802a6'
        $returnPC=$point.lr.ToLower()
        if($returnPC -notin @('8016d294','8016d2cc')){throw 'Unexpected outcome caller'}
        Move-To '8016c35c' $returnPC
        $point=Capture-Point 'outcome_return_before_store' $returnPC '987f0008'
        if($point.r3 -notin @('00000004','00000006')){throw 'Unexpected terminal outcome return'}
        $result.outcome_hex=$point.r3.Substring(6,2)
        Move-To $returnPC '8016d300'
        $point=Capture-Point 'after_outcome_phase_store' '8016d300' '4800000c'
        Move-To '8016d300' '801a4ff0'
        $last=Capture-Completed ($result.tick_budget+1)
        Move-To '801a4ff0' '8016e9c8'
        $point=Capture-Point 'vs_exit_entry' '8016e9c8' '7c0802a6'
        $exitPointer=[Convert]::ToUInt32($point.r3,16)
        Move-To '8016e9c8' '8016ea38'
        $export=Capture-Export 'after_result_generation' '8016ea38' '387e000c' $exitPointer
        Move-To '8016ea38' '801b65ec'
        Check-Stop '801b65ec' '7c7e1b78'
        $exportPointer=[Convert]::ToUInt32((Request 'p3'),16)
        if($exportPointer -ne $exitPointer){throw 'Mode exit received another result object'}
        $export=Capture-Export 'target_mode_exit' '801b65ec' '7c7e1b78' $exportPointer
        $result.status='route_terminal_export_observed'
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
if ($result.status -notin @('route_terminal_export_observed','route_horizon_observed','route_input_prediction_mismatch')) { exit 2 }
