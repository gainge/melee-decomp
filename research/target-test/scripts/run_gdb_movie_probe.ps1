param([ValidatePattern('^[a-z0-9-]+$')][string]$Trial = 'movie-01', [ValidateRange(1,32)][int]$Count = 8, [ValidateRange(0,500)][int]$PauseMs = 0, [switch]$Connected, [switch]$FixedRTC, [ValidateSet('Continue','Step')][string]$AdvanceMode = 'Continue')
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
CPUCore = 0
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
Copy-Item -LiteralPath $config -Destination (Join-Path $root 'initial-config') -Recurse
$movieSource=Join-Path $repo 'research\target-test\local\gdb-r21\input-edges.dtm'
$movie=Join-Path $root 'input.dtm'
Copy-Item -LiteralPath $movieSource -Destination $movie
$events = New-Object 'System.Collections.Generic.List[object]'
$result = [ordered]@{ status='running'; scope='original DOL startup movie button-edge capture; not Target Test parity'; pause_ms=$PauseMs; connected_requested=[bool]$Connected; fixed_rtc=[bool]$FixedRTC; advance_mode=$AdvanceMode; cpu_core=0; cpu_thread=$false; debugger_cli=$true; port=$port; movie_sha256=(Get-FileHash $movie -Algorithm SHA256).Hash.ToLower(); samples=@(); dolphin_sha256=(Get-FileHash (Join-Path $runtime 'Dolphin.exe') -Algorithm SHA256).Hash.ToLower(); script_sha256=(Get-FileHash $PSCommandPath -Algorithm SHA256).Hash.ToLower() }
$process=$null; $client=$null; $stream=$null
function Read-Byte {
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
        try { $client.Connect('127.0.0.1',$port); break } catch { $client.Dispose(); Start-Sleep -Milliseconds 200 }
    } while ([DateTime]::UtcNow -lt $deadline -and -not $process.HasExited)
    if (-not $client.Connected) { throw 'No debugger connection within 30 seconds' }
    $stream=$client.GetStream();$stream.ReadTimeout=30000;$stream.WriteTimeout=5000
    $result.initial_stop=Request '?'
    $result.initial_pc=Request 'p40'
    Expect-OK 'Z0,801a4de8,4'
    $stop=Request 'c'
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
        if ($raw.Substring(0,22) -notin @('0000000000000000000000','0400000000000000000000')) { throw 'Unexpected movie port 0 raw state' }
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
        $rng=Read-Rng
        if ((Memory '80479d30' 6) -ne $route) { throw 'Mode routing changed within paired tick' }
        $sceneBefore=[Convert]::ToUInt32($before.Substring(0,8),16)
        $sceneAfter=[Convert]::ToUInt32($finish.Substring(0,8),16)
        if ($sceneAfter -ne $sceneBefore+1 -or ($i -gt 0 -and $sceneBefore -ne $result.samples[-1].scene_after)) { throw 'Paired tick discontinuity' }
        $result.samples+=@{scene_before=$sceneBefore;scene_after=$sceneAfter;before=$before;finish=$finish;route=$route;msr=$msr;pad_lib=$lib;selected_address=$selected.ToString('x');raw=$raw;consumed_lib=$consumed;selected_register=$selectedRegister;master=$master;game=$game;rng_before=$rngBefore;rng=$rng;repeat_reads_equal=$true}
        if ($i+1 -lt $Count) { Move-To '801a4ff0' '801a4de8' }
    }
    $result.status='startup_movie_input_capture_pass'
} catch {
    $result.status='rejected';$result.error=$_.Exception.Message; Write-Output $result.error
    if ($stream) {
        try {
            $stream.ReadTimeout=5000;$stream.WriteByte(3)
            $result.timeout_interrupt=Receive-Packet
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
if ($result.status -ne 'startup_movie_input_capture_pass') { exit 2 }
