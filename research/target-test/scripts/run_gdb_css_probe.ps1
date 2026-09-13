param([ValidatePattern('^[a-z0-9-]+$')][string]$Trial = 'css-01', [ValidateRange(1,32)][int]$Count = 8, [ValidateRange(0,500)][int]$PauseMs = 0, [switch]$Connected, [switch]$FixedRTC, [ValidateSet('Continue','Step')][string]$AdvanceMode = 'Continue', [ValidateSet(0,1)][int]$CPUCore = 0, [ValidatePattern('^[a-z0-9-]+\.dtm$')][string]$MovieName = 'pichu-calibration-v3.dtm', [ValidateRange(30,300)][int]$MaxSeconds = 180, [switch]$FirstOnly, [ValidateRange(60,120)][int]$StopWaitSeconds = 60)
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
$result = [ordered]@{ status='running'; scope='original DOL CSS readiness calibration; not gameplay parity'; pause_ms=$PauseMs; connected_requested=[bool]$Connected; fixed_rtc=[bool]$FixedRTC; advance_mode=$AdvanceMode; cpu_core=$CPUCore; cpu_thread=$false; debugger_cli=$true; port=$port; initial_save_sha256=$saveHash; movie_sha256=(Get-FileHash $movie -Algorithm SHA256).Hash.ToLower(); samples=@(); dolphin_sha256=(Get-FileHash (Join-Path $runtime 'Dolphin.exe') -Algorithm SHA256).Hash.ToLower(); script_sha256=(Get-FileHash $PSCommandPath -Algorithm SHA256).Hash.ToLower() }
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
function Capture-CSS([string]$label,[string]$pc) {
    $row=@{label=$label;pc=$pc;captured_utc=[DateTime]::UtcNow.ToString('o');route=(Memory '80479d30' 6);counters=(Memory '80479d58' 12);flags=(Memory '804d6cec' 16);pad_lib=(Memory '804c1f78' 52);copy=(Memory '804c20bc' 272);master=(Memory '804c1fac' 272);game=(Memory '804c21cc' 272);trigger_r7=(Request 'p7').ToLower();doors=(Memory '803f0dfc' 144)}
    $ptr=Memory '804a0bc0' 4;$address=[Convert]::ToUInt32($ptr,16)
    if ($address -lt 2147483648 -or $address+20 -gt 2172649472 -or $address%4) { throw 'Invalid CSS cursor pointer' }
    $row.cursor_pointer=$ptr;$row.cursor=Memory $ptr 20
    $gobj=$row.cursor.Substring(0,8);$gaddr=[Convert]::ToUInt32($gobj,16)
    if ($gaddr -lt 2147483648 -or $gaddr+48 -gt 2172649472 -or $gaddr%4) { throw 'Invalid CSS cursor GObj' }
    $row.cursor_backlink=Memory ([long]($gaddr+44)).ToString('x') 4
    if ($row.cursor_backlink -ne $ptr) { throw 'CSS cursor backlink mismatch' }
    $ptr=Memory '804a0bd0' 4;$address=[Convert]::ToUInt32($ptr,16)
    if ($address -lt 2147483648 -or $address+24 -gt 2172649472 -or $address%4) { throw 'Invalid CSS model pointer' }
    $row.model_pointer=$ptr;$row.model=Memory $ptr 24
    return $row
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
    $result.css_samples=@()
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
    if ($result.target_test_entry -ne '0f0f01000000') { throw 'Wrong Target Test entry route' }
    Write-Output 'Target Test entry; waiting for CSS readiness calculation'
    # Arm the interior Start site before CSS code is first executed/compiled.
    Expect-OK 'Z0,80263264,4'
    Move-To '801b6808' '80263250';Check-Stop '80263250' '880db652'
    $result.css_samples+=Capture-CSS 'first_readiness' '80263250'
    Write-Output ('First CSS snapshot '+$result.css_samples[-1].flags)
    if ($FirstOnly) { $result.status='css_first_readiness_captured' } else {
    Move-To '80263250' '80263264';Check-Stop '80263264' '880db657'
    $result.css_samples+=Capture-CSS 'start_ready_test' '80263264'
    Write-Output ('Start readiness snapshot '+$result.css_samples[-1].flags)
    Move-To '80263264' '80263334';Check-Stop '80263334' '80010034'
    $result.css_samples+=Capture-CSS 'after_start_test' '80263334'
    $result.status='css_start_decision_captured'
    }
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
            if ($response.ToLower() -eq '0f0f01000000') {
                $result.interrupted_css_flags=Memory '804d6cec' 16
                $result.interrupted_css_copy=Memory '804c20bc' 272
            }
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
    $result.finished_utc=[DateTime]::UtcNow.ToString('o')
    $result.runtime_closed=($null -eq $process -or $process.HasExited)
    $events | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath (Join-Path $root 'rsp-events.json') -Encoding ASCII
    $result | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath (Join-Path $root 'result.json') -Encoding ASCII
}
$result | ConvertTo-Json -Depth 8
if ($result.status -notin @('css_start_decision_captured','css_first_readiness_captured')) { exit 2 }
