param([ValidatePattern('^[a-z0-9-]+$')][string]$Trial = 'rng-failure-01', [ValidateSet(177)][int]$Count = 177, [ValidateRange(0,500)][int]$PauseMs = 0, [switch]$Connected, [switch]$FixedRTC, [ValidateSet('Continue','Step')][string]$AdvanceMode = 'Continue', [ValidateSet(0,1)][int]$CPUCore = 1, [ValidatePattern('^[a-z0-9-]+\.dtm$')][string]$MovieName = 'pichu-transition-x-v3.dtm', [ValidateRange(30,900)][int]$MaxSeconds = 600, [ValidateRange(60,120)][int]$StopWaitSeconds = 120, [ValidateSet('Trace','Preflight')][string]$Observation = 'Trace')
$ErrorActionPreference = 'Stop'
$repo = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..\..'))
# Preflight runs through the stable launcher, which has already acquired its lease
# and rejected an existing Dolphin or debugger listener. It starts no process.
if($Observation -eq 'Preflight') {
    [ordered]@{status='rng_failure_preflight_idle';utc=[DateTime]::UtcNow.ToString('o');
        dolphin_processes=@(Get-Process Dolphin -ErrorAction SilentlyContinue | Select-Object Id,Path);
        debugger_listeners=@(Get-NetTCPConnection -LocalPort 55121 -State Listen -ErrorAction SilentlyContinue | Select-Object OwningProcess,LocalAddress,LocalPort);
        launcher_lease='owned by invoking stable launcher';dolphin_started=$false} | ConvertTo-Json -Depth 5
    return
}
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
$result = [ordered]@{ status='running'; scope='Read-only original DOL RNG callsites and death-effect generator/particle inventories, completed ticks175..177 on retained neutral axes/X85..94 route; no guest data writes'; pause_ms=$PauseMs; connected_requested=[bool]$Connected; fixed_rtc=[bool]$FixedRTC; advance_mode=$AdvanceMode; cpu_core=$CPUCore; cpu_thread=$false; debugger_cli=$true; port=$port; initial_save_sha256=$saveHash; movie_sha256=(Get-FileHash $movie -Algorithm SHA256).Hash.ToLower(); samples=@(); dolphin_sha256=(Get-FileHash (Join-Path $runtime 'Dolphin.exe') -Algorithm SHA256).Hash.ToLower(); script_sha256=(Get-FileHash $PSCommandPath -Algorithm SHA256).Hash.ToLower() }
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
$result.runner_version='rng-failure-v1'
$result.initial_save_source=$saveSource
$result.external_original_save_before=$externalSaveBefore
$result.rng_calls=@();$result.generator_events=@();$result.inventories=@();$result.hook_control_ranges=@()
$result.observation_window=@(175,177)
$result.source_sha256=@{}
foreach($relative in @('src/sysdolphin/baselib/random.c','src/sysdolphin/baselib/generator.c','src/sysdolphin/baselib/particle.c','src/sysdolphin/baselib/psstructs.h','src/melee/ef/eflib.c','src/melee/if/ifstatus.c','config/GALE01/symbols.txt')) {
    $result.source_sha256[$relative]=(Get-FileHash (Join-Path $repo $relative) -Algorithm SHA256).Hash.ToLower()
}
$result.original_dol_sha1=(Get-FileHash (Join-Path $repo 'research\target-test\local\extracted\sys\main.dol') -Algorithm SHA1).Hash.ToLower()
if($result.original_dol_sha1 -ne '08e0bf20134dfcb260699671004527b2d6bb1a45'){throw 'Original DOL identity mismatch'}
if($result.support_sha256 -ne '15107c0b47b284367b9d593da7711557df7aeb3fb66f32f1d54dfd5ce6383a5c'){throw 'Stable runner support identity mismatch'}
if($result.movie_sha256 -ne 'e10894cf60a068091436cb540ef8ce18a9a819ad32c28df3b9b6a1efbf60c0dd' -or $CPUCore -ne 1 -or -not $Connected -or -not $FixedRTC -or $AdvanceMode -ne 'Continue' -or $PauseMs -ne 0){throw 'Retained route fixture/settings changed'}
$controlPath=Join-Path $repo 'research\target-test\local\gdb-r21\terminal-trace-01\result.json'
$result.control_sha256=(Get-FileHash $controlPath -Algorithm SHA256).Hash.ToLower()
if($result.control_sha256 -ne '090c4a4428de65424d9266dcd9fd67d2bcd69639120af8cc1a43cddfa3743b19'){throw 'Retained original route control changed'}
$control=Get-Content -LiteralPath $controlPath -Raw | ConvertFrom-Json
if($control.samples.Count -ne 160 -or $control.terminal_samples.Count -ne 18){throw 'Retained terminal control extent changed'}
$controlRows=@($control.samples)+@($control.terminal_samples | Where-Object {$_.tick -gt 160} | ForEach-Object {$_.row})
if($controlRows.Count -ne 177 -or $controlRows[175].rng -ne '474865f2' -or $controlRows[176].rng -ne '3e7a275f'){throw 'Retained death RNG boundaries changed'}
$result.control_ticks=177
$result.controller_route=@(@{tick=1;buttons='neutral';axes='neutral'},@{tick=85;buttons='X';axes='neutral'},@{tick=95;buttons='neutral';axes='neutral'})

$script:rngArmed=$false;$script:rngTick=0
# HSD_Randi in this DOL updates the seed directly; it does not call HSD_Rand.
$rngSites=[ordered]@{
    '803804f8'=@{kind='HSD_Rand';word='808da8f4';end='80380524'}
    '80380528'=@{kind='HSD_Randf';word='9421fff0';end='8038057c'}
    '80380580'=@{kind='HSD_Randi';word='80ada8f4';end='803805b8'}
}
$generatorSites=[ordered]@{
    '8039f05c'=@{kind='constructor_entry';word='7c0802a6'}
    '8039f6b8'=@{kind='constructor_initialized';word='bb410028'}
    '8039dad4'=@{kind='emit_entry';word='7c0802a6'}
    '80398f0c'=@{kind='particle_emit_entry';word='7c0802a6'}
}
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
    Expect-OK ('Z0,'+$next+',4');Expect-OK ('z0,'+$old+',4')
    do {
        $reply=Request 'c';if($reply -notmatch '^T05'){throw ('Unexpected continue reply: '+$reply)}
        $pc=(Request 'p40').ToLower()
        if($pc -eq $next){return}
        if($script:rngArmed -and $rngSites.Contains($pc)){Capture-RngCall $pc;continue}
        if($script:rngArmed -and $generatorSites.Contains($pc)){Capture-GeneratorHook $pc;continue}
        throw ('Unexpected intermediate stop '+$pc)
    } while($true)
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
# Every pointer has a bounded MEM1 check; lists are capped and reject cycles.
function Generator-Raw([string]$pointer) {
    $null=Checked-Address $pointer 148
    return (Memory $pointer 148)
}
function Bank-Descriptor([int]$bank,[int]$index) {
    if($bank -lt 0 -or $bank -gt 64){throw 'Generator bank out of bounds'}
    $countRaw=Hex-Memory (2152533336+4*$bank) 4 # psCmdListArray 804D0D58
    $count=[Convert]::ToUInt32($countRaw,16)
    if($index -lt 0 -or $index -ge $count -or $count -gt 16384){throw 'Generator index/count out of bounds'}
    $table=Hex-Memory (2152533596+4*$bank) 4 # ptclref_804D0E5C
    $tableAddress=Checked-Address $table (4*[int]$count)
    $pointer=Hex-Memory ($tableAddress+4*$index) 4
    if($pointer -eq '00000000'){return @{bank=$bank;index=$index;count=$count;table=$table;pointer=$pointer;raw=$null}}
    $address=Checked-Address $pointer 124
    # Retain the exact initialized header and a bounded script prefix. A script
    # terminator may occur before this prefix ends; trailing bytes are not events.
    return @{bank=$bank;index=$index;count=$count;table=$table;pointer=$pointer;header=(Memory $pointer 60);script_prefix=(Hex-Memory ($address+60) 64)}
}
function Inventory([string]$label,[int]$tick) {
    $start=$events.Count;$head=Memory '804d78fc' 4;$gp=$head;$seen=@{};$gens=@()
    while($gp -ne '00000000') {
        if($gens.Count -ge 128 -or $seen.ContainsKey($gp)){throw 'Generator inventory cap/cycle'}
        $seen[$gp]=$true;$raw=Generator-Raw $gp
        $gens+=@{pointer=$gp;raw=$raw};$gp=$raw.Substring(0,8)
    }
    $heads=Memory '804d0908' 64;$particles=@();$seen=@{}
    for($link=0;$link -lt 16;$link++) {
        $pp=$heads.Substring(8*$link,8)
        while($pp -ne '00000000') {
            if($particles.Count -ge 512 -or $seen.ContainsKey($pp)){throw 'Particle inventory cap/cycle'}
            $seen[$pp]=$true;$null=Checked-Address $pp 152;$raw=Memory $pp 152
            $particles+=@{pointer=$pp;link=$link;raw=$raw};$pp=$raw.Substring(0,8)
        }
    }
    $result.inventories+=@{label=$label;tick=$tick;rng=(Read-Rng);counters=(Memory '80479d58' 12);generator_head=$head;generators=$gens;particle_heads=$heads;particles=$particles;counts=(Memory '804d78d8' 16);event_range=@($start,$events.Count)}
    Progress 'rng_inventory' ($label+' tick'+$tick+' generators'+$gens.Count+' particles'+$particles.Count) | Out-Host
}
function Hooks-Arm([bool]$enable) {
    $start=$events.Count
    foreach($pc in @($rngSites.Keys)+@($generatorSites.Keys)) {
        if($enable){Expect-OK ('Z0,'+$pc+',4')}else{Expect-OK ('z0,'+$pc+',4')}
    }
    $script:rngArmed=$enable
    $result.hook_control_ranges+=@{enabled=$enable;tick=$script:rngTick;event_range=@($start,$events.Count)}
}
function Capture-RngCall([string]$pc) {
    if($result.rng_calls.Count -ge 2048){throw 'RNG call budget exceeded'}
    $start=$events.Count;$site=$rngSites[$pc];Check-Stop $pc $site.word
    $lr=(Request 'p43').ToLower();$null=Checked-Address $lr 4
    $regs=[ordered]@{}
    foreach($r in @('1','3','1c','1e','1f')){$regs[$r]=(Request ('p'+$r)).ToLower()}
    $seedPointerBefore=Memory '804d5f94' 4;$before=Read-Rng
    if($result.rng_calls.Count -gt 0 -and $result.rng_calls[-1].seed_after -ne $before){throw 'Unobserved RNG transition between calls'}
    # These three original routines are leaves, with no internal RNG calls.
    # Stop at their verified BLR after the seed store; step only the return.
    Expect-OK ('Z0,'+$site.end+',4');Expect-OK ('z0,'+$pc+',4')
    $reply=Request 'c';if($reply -notmatch '^T05'){throw 'RNG leaf did not reach return'}
    Check-Stop $site.end '4e800020'
    $seedPointerAfter=Memory '804d5f94' 4;$after=Read-Rng;$r3=(Request 'p3').ToLower();$f1=(Request 'p21').ToLower()
    if($seedPointerAfter -ne $seedPointerBefore){throw 'RNG seed pointer changed within leaf'}
    $expected=([uint64][Convert]::ToUInt32($before,16)*214013+2531011) -band 4294967295
    if($after -ne $expected.ToString('x8')){throw 'RNG leaf seed transition differs'}
    $result.rng_calls+=@{index=$result.rng_calls.Count;tick=$script:rngTick;kind=$site.kind;pc=$pc;caller_lr=$lr;caller_pc=([long]([Convert]::ToUInt32($lr,16)-4)).ToString('x8');registers=$regs;seed_pointer_before=$seedPointerBefore;seed_pointer_after=$seedPointerAfter;seed_before=$before;seed_after=$after;return_r3=$r3;return_f1=$f1;counters=(Memory '80479d58' 12);event_range=@($start,$events.Count)}
    Expect-OK ('z0,'+$site.end+',4');Expect-OK ('Z0,'+$pc+',4')
    $reply=Request 's';if($reply -notmatch '^T05' -or (Request 'p40').ToLower() -ne $lr){throw 'RNG return step differs'}
}
function Capture-GeneratorHook([string]$pc) {
    if($result.generator_events.Count -ge 512){throw 'Generator event budget exceeded'}
    $start=$events.Count;$site=$generatorSites[$pc];Check-Stop $pc $site.word
    $regs=[ordered]@{}
    foreach($r in @('1','3','4','5','6','7','8','9','a','1c','1e','1f','43')){$regs[$r]=(Request ('p'+$r)).ToLower()}
    $point=@{index=$result.generator_events.Count;tick=$script:rngTick;kind=$site.kind;pc=$pc;registers=$regs;rng=(Read-Rng);descriptor=$null;generator_pointer=$null;generator_raw=$null;event_range=$null}
    if($site.kind -eq 'constructor_entry') {
        $point.descriptor=Bank-Descriptor ([int][Convert]::ToUInt32($regs['4'],16)) ([int][Convert]::ToUInt32($regs['5'],16))
    } elseif($site.kind -eq 'particle_emit_entry') {
        $point.particle_arguments=@{link=$regs['3'];bank=$regs['4'];kind=$regs['5'];texture_group=$regs['6'];command_list=$regs['7'];life=$regs['8'];zero=$regs['9'];generator=$regs['a']}
        $address=Checked-Address $regs['7'] 64
        $point.script_prefix=Memory $regs['7'] 64
        $point.float_arguments=[ordered]@{}
        # Original wrapper consumes F1..F8 plus float9 at entry SP+8.
        # Its DOL lfs at80398F30 reads new SP+0x70 after stwu -0x68.
        foreach($r in @('21','22','23','24','25','26','27','28')){$point.float_arguments[$r]=(Request ('p'+$r)).ToLower()}
        $stack=Checked-Address $regs['1'] 12
        $point.float_arguments.stack_float9=Hex-Memory ($stack+8) 4
        if($regs['a'] -ne '00000000'){$point.generator_pointer=$regs['a'];$point.generator_raw=Generator-Raw $regs['a']}
    } elseif($regs['3'] -ne '00000000') {
        $point.generator_pointer=$regs['3'];$point.generator_raw=Generator-Raw $regs['3']
    }
    $point.event_range=@($start,$events.Count);$result.generator_events+=$point
    Expect-OK ('z0,'+$pc+',4')
    $reply=Request 's';if($reply -notmatch '^T05' -or (Request 'p40').ToLower() -ne ([long]([Convert]::ToUInt32($pc,16)+4)).ToString('x8')){throw 'Generator hook step differs'}
    Expect-OK ('Z0,'+$pc+',4')
}
function Require-Control($row,[int]$index) {
    $expected=$controlRows[$index]
    $fields=@('scene_after','finish','route','master','copy','game','rng')
    if($index -lt 160){$fields+=@('scene_before','before','raw','rng_before')}
    foreach($field in $fields) {
        if($row[$field] -cne $expected.$field){throw ('Retained terminal route mismatch tick'+($index+1)+' '+$field)}
    }
    foreach($field in @('kind','action','position','velocity','animation','controller')) {
        if($row.gameplay.fighter[$field] -cne $expected.gameplay.fighter.$field){throw ('Retained terminal fighter mismatch tick'+($index+1)+' '+$field)}
    }
    foreach($field in @('flags','input','input_callback')) {
        if($row.gameplay.control[$field] -cne $expected.gameplay.control.$field){throw ('Retained terminal fighter control mismatch tick'+($index+1)+' '+$field)}
    }
    if($row.gameplay.match -cne $expected.gameplay.match){throw ('Retained terminal match mismatch tick'+($index+1))}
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
        Require-Control $row $i
        if($i+1 -eq 174) {
            Inventory 'before_window' 174
            $result.death_descriptors=@();foreach($id in @(212,213,214,215,216,217,222,223,224)){$result.death_descriptors+=(Bank-Descriptor 0 $id)}
            $script:rngTick=175;Hooks-Arm $true
        }
        if($i+1 -ge 175) {
            Inventory 'completed_tick' ($i+1)
            $calls=@($result.rng_calls | Where-Object {$_.tick -eq $i+1})
            $row.observed_rng_calls=$calls.Count
            if($calls.Count -eq 0) {
                if($row.rng_before -ne $row.rng){throw 'Unobserved RNG transition'}
            } elseif($calls[0].seed_before -ne $row.rng_before -or $calls[-1].seed_after -ne $row.rng) {throw 'RNG call coverage does not span tick seeds'}
            if($i+1 -eq 177){Hooks-Arm $false}else{$script:rngTick=$i+2}
            Progress 'rng_tick_complete' ('tick'+($i+1)+' calls'+$calls.Count) | Out-Host
        }
        $match=$row.gameplay.match
        if($i+1 -lt 177){if($match.Substring(0,2) -ne '00' -or $match.Substring(16,2) -ne '00'){throw 'Premature match phase/outcome'}}elseif($match.Substring(0,2) -ne '01' -or $match.Substring(16,2) -ne '04'){throw 'Natural one-stock failure boundary changed'}
        if ($null -eq $result.first_hud_tick -and $match.Substring(10,2) -ne '00') { $result.first_hud_tick=$i+1;Write-Output ('HUD enabled at tick '+($i+1)) }
        if ($null -eq $result.first_timer_tick -and $match.Substring(72,8) -ne '00000000') { $result.first_timer_tick=$i+1;Write-Output ('Timer active at tick '+($i+1)) }
        if ($i+1 -lt $Count) { Move-To '801a4ff0' '801a4de8' }
    }
    $result.status='rng_failure_capture_pass'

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
if ($result.status -ne 'rng_failure_capture_pass') { exit 2 }
