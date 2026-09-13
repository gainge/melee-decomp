param([ValidatePattern('^[a-z0-9-]+$')][string]$Trial = 'menu-01', [ValidateRange(1,32)][int]$Count = 8, [ValidateRange(0,500)][int]$PauseMs = 0, [switch]$Connected, [switch]$FixedRTC, [ValidateSet('Continue','Step')][string]$AdvanceMode = 'Continue', [ValidateSet(0,1)][int]$CPUCore = 0, [ValidatePattern('^[a-z0-9-]+\.dtm$')][string]$MovieName = 'pichu-navigation-v2.dtm', [ValidateRange(30,300)][int]$MaxSeconds = 180)
$ErrorActionPreference = 'Stop'
$repo = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..\..'))
$root = Join-Path $repo ('research\target-test\local\gdb-r21\' + $Trial)
if (Test-Path $root) { throw 'Preserve prior evidence: choose a new trial name' }
$source = 'C:\Users\gaing\Desktop\Gaming\dolphin-master-5.0-21460-x64\Dolphin-x64'
$iso = 'C:\Users\gaing\Desktop\Gaming\ISOs\Super Smash Bros. Melee (USA) (v1.02).iso'
$port = 55121
if (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue) { throw 'Probe port occupied' }
$runtime = Join-Path $root 'runtime'
New-Item -ItemType Directory -Path $runtime -Force | Out-Null
Get-ChildItem -LiteralPath $source | Where-Object { $_.Name -notin @('User','portable.txt') } | Copy-Item -Destination $runtime -Recurse
$user = Join-Path $runtime 'User'
$config = Join-Path $user 'Config'
New-Item -ItemType Directory -Path $config -Force | Out-Null
@"
[General]
GDBPort = $port
[Analytics]
Enabled = False
PermissionAsked = True
[Interface]
ConfirmStop = False
UsePanicHandlers = False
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
$result = [ordered]@{ status='running'; scope='original DOL sparse menu action calibration; not gameplay parity'; pause_ms=$PauseMs; connected_requested=[bool]$Connected; fixed_rtc=[bool]$FixedRTC; advance_mode=$AdvanceMode; cpu_core=$CPUCore; cpu_thread=$false; debugger_cli=$true; port=$port; initial_save_sha256=$saveHash; movie_sha256=(Get-FileHash $movie -Algorithm SHA256).Hash.ToLower(); samples=@(); dolphin_sha256=(Get-FileHash (Join-Path $runtime 'Dolphin.exe') -Algorithm SHA256).Hash.ToLower(); script_sha256=(Get-FileHash $PSCommandPath -Algorithm SHA256).Hash.ToLower() }
$process=$null; $client=$null; $stream=$null; $attemptDeadline=$null; $diagnosing=$false
function Read-Byte {
    if ($attemptDeadline -and -not $diagnosing) {
        $remaining=($attemptDeadline-[DateTime]::UtcNow).TotalMilliseconds
        if ($remaining -le 0) { throw 'Overall navigation deadline exceeded' }
        $stream.ReadTimeout=[int][Math]::Max(1,[Math]::Min(60000,$remaining))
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
try {
    $process=Start-Process -FilePath (Join-Path $runtime 'Dolphin.exe') -WorkingDirectory $runtime -ArgumentList ('-d -u "'+$user+'" -e "'+$iso+'" -m "'+$movie+'"') -PassThru
    $result.process_id=$process.Id
    $deadline=[DateTime]::UtcNow.AddSeconds(30)
    do {
        $client=New-Object Net.Sockets.TcpClient
        try { $client.Connect('127.0.0.1',$port); $client.NoDelay=$true; break } catch { $client.Dispose(); Start-Sleep -Milliseconds 200 }
    } while ([DateTime]::UtcNow -lt $deadline -and -not $process.HasExited)
    if (-not $client.Connected) { throw 'No debugger connection within 30 seconds' }
    $stream=$client.GetStream();$stream.ReadTimeout=30000;$stream.WriteTimeout=5000
    $result.initial_stop=Request '?'
    $result.initial_pc=Request 'p40'
    $attemptDeadline=[DateTime]::UtcNow.AddSeconds($MaxSeconds)
    $result.max_navigation_seconds=$MaxSeconds
    $result.scene_entries=@(); $result.menu_actions=@()
    # Each action breakpoint is after its input test and before the selection mutation.
    $points=@{
        '8022db50'=@('38000005','8022dd24','bb61001c','main_confirm')
        '8022dc8c'=@('38600002','8022dd24','bb61001c','main_up')
        '8022dce0'=@('38600002','8022dd24','bb61001c','main_down')
        '8022d838'=@('3ba00001','8022dafc','bb410018','one_player_confirm')
        '8022da64'=@('38600002','8022dafc','bb410018','one_player_up')
        '8022dab8'=@('38600002','8022dafc','bb410018','one_player_down')
        '8022cc68'=@('38000005','8022ce4c','8001002c','regular_confirm')
        '8022c810'=@('38000005','8022ca40','bb61001c','stadium_confirm')
    }
    foreach ($key in $points.Keys) { Expect-OK ('Z0,'+$key+',4') }
    Expect-OK 'Z0,801b6808,4'; Expect-OK 'Z0,801a4d34,4'
    for ($entry=0;$entry -lt 64;$entry++) {
        if ((Request 'c') -notmatch '^T05') { throw 'Unexpected navigation stop reply' }
        $pc=(Request 'p40').ToLower()
        if ($pc -eq '801b6808') {
            Check-Stop $pc '7c0802a6'
            $result.target_test_entry=Memory '80479d30' 6
            $result.status='target_test_menu_entry_observed'
            break
        }
        if ($pc -eq '801a4d34') {
            Check-Stop $pc '7c0802a6'
            $route=Memory '80479d30' 6
            $result.scene_entries+=@{pc=$pc;route=$route;counters=(Memory '80479d58' 12)}
            Write-Output ('Scene entry '+$route)
            $major=[Convert]::ToInt32($route.Substring(0,2),16)
            if ($major -notin @(40,24,0,1,15)) { throw ('Wrong major mode '+$major) }
            Move-To $pc '801a4d38'
            Check-Stop '801a4d38' '3c808048'
            Expect-OK ('Z0,'+$pc+',4'); Expect-OK 'z0,801a4d38,4'
            continue
        }
        if (-not $points.ContainsKey($pc)) { throw ('Unexpected action PC '+$pc) }
        $point=$points[$pc]; Check-Stop $pc $point[0]
        $row=@{pc=$pc;action=$point[3];route=(Memory '80479d30' 6);before=(Memory '804a04f0' 24);cooldown=(Memory '804d6bc8' 8);pad_lib=(Memory '804c1f78' 52);counters=(Memory '80479d58' 12);master=(Memory '804c1fac' 272);game=(Memory '804c21cc' 272)}
        $result.menu_actions+=$row
        Move-To $pc $point[1]; Check-Stop $point[1] $point[2]
        $row.after=Memory '804a04f0' 24
        $row.after_counters=Memory '80479d58' 12
        Write-Output ($point[3]+' '+$row.before.Substring(0,8)+' -> '+$row.after.Substring(0,8)+' input '+$row.before.Substring(16,16))
        Expect-OK ('Z0,'+$pc+',4'); Expect-OK ('z0,'+$point[1]+',4')
    }
    if ($result.status -eq 'running') { throw 'Navigation event bound exceeded' }
} catch {
    $result.status='rejected';$result.error=$_.Exception.Message; Write-Output $result.error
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
    $result.runtime_closed=($null -eq $process -or $process.HasExited)
    $events | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath (Join-Path $root 'rsp-events.json') -Encoding ASCII
    $result | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath (Join-Path $root 'result.json') -Encoding ASCII
}
$result | ConvertTo-Json -Depth 8
if ($result.status -ne 'target_test_menu_entry_observed') { exit 2 }
