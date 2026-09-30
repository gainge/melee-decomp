param([ValidatePattern('^[a-z0-9-]+$')][string]$Trial = 'random-css-new-01', [switch]$Connected, [ValidateSet(1)][int]$CPUCore = 1, [ValidateSet('Startup')][string]$Observation = 'Startup', [ValidatePattern('^[a-z0-9-]+\.dtm$')][string]$MovieName = 'random-css-baseline-v1.dtm', [ValidateRange(30,900)][int]$MaxSeconds = 240, [ValidateRange(60,120)][int]$StopWaitSeconds = 120)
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
# Active movie recordingStartTime is the clock source; no CustomRTC override.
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
$result = [ordered]@{ status='running'; scope='Random CSS character selection and first BTT gameplay tick';  connected_requested=[bool]$Connected;   cpu_core=$CPUCore; cpu_thread=$false; debugger_cli=$true; port=$port; initial_save_sha256=$saveHash; movie_sha256=(Get-FileHash $movie -Algorithm SHA256).Hash.ToLower(); samples=@(); dolphin_sha256=(Get-FileHash (Join-Path $runtime 'Dolphin.exe') -Algorithm SHA256).Hash.ToLower(); script_sha256=(Get-FileHash $PSCommandPath -Algorithm SHA256).Hash.ToLower() }
$result.schema_version=2
$result.runner_version='random-css-startup-v1'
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
function Move-To([string]$old,[string]$next) {
    Expect-OK ('Z0,'+$next+',4')
    Expect-OK ('z0,'+$old+',4')
    $reply=Request 'c'
    if ($reply -notmatch '^T05') { throw ('Unexpected continue reply: '+$reply) }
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
    $row.controller=Memory ([long]($fighter+1562)).ToString('x') 1
    if ($row.controller -ne '00') { throw 'Wrong fighter controller' }
    return $row
}
function Require-Value($actual,$expected,[string]$label) {
    if ($actual -ne $expected) { throw ('Profile mismatch '+$label+': expected '+$expected+', got '+$actual) }
}
$movieBytes=[IO.File]::ReadAllBytes($movie)
if ($movieBytes.Length -lt 264 -or $movieBytes[11] -ne 1 -or $movieBytes[12] -ne 0 -or $movieBytes[137] -ne 0) { throw 'Require single-controller cold DTM with external runtime config' }
if (-not $Connected) { throw 'Require Connected for isolated controller configuration' }
$recipeSource=[IO.Path]::ChangeExtension($movieSource,'.json')
$recipe=Get-Content -LiteralPath $recipeSource -Raw | ConvertFrom-Json
Require-Value $result.movie_sha256 $recipe.movie_sha256 'movie hash'
$result.recording_start_time=[BitConverter]::ToUInt64($movieBytes,129)
Require-Value $result.recording_start_time $recipe.recording_start_time 'movie clock'
Copy-Item $recipeSource (Join-Path $root 'movie-recipe.json')
$result.template_sha256=$recipe.template_sha256
$templateBytes=[byte[]]$movieBytes.Clone()
[Array]::Clear($templateBytes,129,8)
$sha=[Security.Cryptography.SHA256]::Create()
$actualTemplate=([BitConverter]::ToString($sha.ComputeHash($templateBytes))).Replace('-','').ToLower()
Require-Value $actualTemplate $recipe.template_sha256 'template hash'
$result.source_sha256=$recipe.source_sha256
$result.movie_path=('research/target-test/local/gdb-r21/'+$MovieName)
$configCanonical=(Get-Content -LiteralPath $ini -Raw).Replace($card,'<TRIAL_CARD>')
$configHash=([BitConverter]::ToString($sha.ComputeHash([Text.Encoding]::ASCII.GetBytes($configCanonical)))).Replace('-','').ToLower()
$sha.Dispose()
$result.fixture_identity=@{executable_sha256=$pinnedExeHash;save_sha256=$saveHash;gecko_config_sha256=$result.game_settings_sha256;runtime_config_sha256=$configHash}
if ($null -ne $recipe.fixture_identity) {
    foreach($key in $result.fixture_identity.Keys){Require-Value $result.fixture_identity[$key] $recipe.fixture_identity.$key ('fixture '+$key)}
}
$result.expected=$recipe.expected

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
    # Original DOL: seed store8015ffa4, stop before audio init8015ffa8.
    Expect-OK 'Z0,8015ffa8,4'
    $reply=Request 'c'
    Check-Stop '8015ffa8' '4bec83e5'
    $result.rng_initial=Seed
    Progress 'rng_initialized' $result.rng_initial
    Move-To '8015ffa8' '80263250'
    Check-Stop '80263250' '880db652'
    $result.css=Capture-CSS
    $result.css.patch=Memory '801bfa20' 4
    Require-Value $result.css.route '0f0f28000000' 'boot route'
    Require-Value $result.css.patch '3860000f' 'boot patch'
    Progress 'btt_css_observed' $result.css.cursor -WindowState
    Move-To '80263250' '8025fb50'
    Check-Stop '8025fb50' '7c0802a6'
    $before=Capture-CSS
    $lr=(Request 'p43').ToLower()
    Require-Value $lr '80260ae4' 'random hot-zone A caller'
    $icons=Memory '803f0b24' 700
    $states=@();$kindTable=@()
    for($i=0;$i -lt 25;$i++) {
        $states += [Convert]::ToUInt32($icons.Substring(56*$i+4,2),16)
        $kindTable += [Convert]::ToUInt32($icons.Substring(56*$i+2,2),16)
    }
    if (@($states | Where-Object {$_ -lt 2}).Count -ne 0) { throw 'Random hot-zone requires all25 unlocked icons' }
    $result.random_selection=@{rng_before=$before.rng;caller_lr=$lr;icon_states=$states;ckind_table=$kindTable;css_tick=[Convert]::ToUInt32($before.flags.Substring(0,8),16);before=$before}
    Move-To '8025fb50' '80260ae4'
    # Return from random character chooser, before the caller consumes costume RNG.
    $result.random_selection.rng_after_character=Seed
    $result.random_selection.after=Capture-CSS
    $icon=[Convert]::ToUInt32($result.random_selection.after.doors.Substring(28,2),16)
    if ($icon -ge 25) { throw 'Random selection did not produce a character' }
    $result.random_selection.icon_index=$icon
    $result.random_selection.ckind=$kindTable[$icon]
    Progress 'random_character_selected' ($icon.ToString()+' ckind='+$kindTable[$icon]) -WindowState
    Move-To '80260ae4' '80263264'
    Check-Stop '80263264' '880db657'
    $result.css_start=Capture-CSS
    Require-Value $result.css_start.flags.Substring(22,2) '01' 'ready Start'
    Require-Value ([Convert]::ToUInt32($result.css_start.doors.Substring(28,2),16)) $icon 'selected icon at Start'
    Move-To '80263264' '801b6428'
    Check-Stop '801b6428' '7c0802a6'
    Move-To '801b6428' '801a4de8'
    Check-Stop '801a4de8' '4be74af9'
    $result.gameplay=Capture-Gameplay
    Require-Value $result.gameplay.ckind $kindTable[$icon] 'CSS/gameplay ckind'
    if ($null -ne $recipe.expected) {
        foreach($key in @('rng_initial')) {Require-Value $result.$key $recipe.expected.$key $key}
        Require-Value $result.random_selection.rng_before $recipe.expected.rng_before 'preselection RNG'
        Require-Value $icon $recipe.expected.icon_index 'selected icon'
        foreach($key in @('ckind','ftkind','stage')){Require-Value $result.gameplay.$key $recipe.expected.$key $key}
    }
    Progress 'character_course_observed' ($result.gameplay.ckind.ToString()+' stage='+$result.gameplay.stage) -WindowState
    $result.status='random_css_startup_observed'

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
if ($result.status -ne 'random_css_startup_observed') { exit 2 }
