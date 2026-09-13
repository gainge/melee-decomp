param([ValidatePattern('^[a-z0-9-]+$')][string]$Trial = 'startup-01', [ValidateRange(1,12)][int]$Count = 3)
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
Copy-Item -LiteralPath $config -Destination (Join-Path $root 'initial-config') -Recurse
$events = New-Object 'System.Collections.Generic.List[object]'
$result = [ordered]@{ status='running'; scope='original DOL startup boundary capability, not Target Test parity'; cpu_core=0; cpu_thread=$false; debugger_cli=$true; port=$port; samples=@(); dolphin_sha256=(Get-FileHash (Join-Path $runtime 'Dolphin.exe') -Algorithm SHA256).Hash.ToLower(); script_sha256=(Get-FileHash $PSCommandPath -Algorithm SHA256).Hash.ToLower() }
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
try {
    $process=Start-Process -FilePath (Join-Path $runtime 'Dolphin.exe') -WorkingDirectory $runtime -ArgumentList ('-d -u "'+$user+'" -e "'+$iso+'"') -PassThru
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
    Expect-OK 'Z0,801a4ff0,4'
    for ($i=0;$i -lt $Count;$i++) {
        Write-Output ('Waiting for boundary '+($i+1))
        $stream.ReadTimeout=30000
        $stop=Request 'c'
        $stream.ReadTimeout=30000
        $pc=Request 'p40'
        if ($pc.ToLower() -ne '801a4ff0') { throw ('Unexpected stop PC: '+$pc) }
        $code=Memory '801a4ff0' 4
        if ($code -ne '481d924d') { throw 'Original boundary instruction mismatch' }
        $first=Memory '80479d58' 12
        Start-Sleep -Milliseconds 100
        $second=Memory '80479d58' 12
        if ($first -ne $second -or (Request 'p40').ToLower() -ne $pc.ToLower()) { throw 'Stopped state advanced during reads' }
        $row=@{stop=$stop;pc=$pc;code=$code;scene=[Convert]::ToUInt32($first.Substring(0,8),16);render=[Convert]::ToUInt32($first.Substring(8,8),16);eligible=[Convert]::ToUInt32($first.Substring(16,8),16);repeat_reads_equal=$true}
        if ($i -gt 0 -and $row.scene -ne $result.samples[-1].scene+1) { throw 'Boundary counter discontinuity' }
        $result.samples+= $row
        # Step off the breakpoint with it removed before requesting the next hit.
        Expect-OK 'z0,801a4ff0,4'
        $step=Request 's'
        $stepPC=Request 'p40'
        if ($stepPC.ToLower() -ne '8037e23c') { throw ('Unexpected branch step PC: '+$stepPC) }
        $result.samples[-1].step_pc=$stepPC
        Expect-OK 'Z0,801a4ff0,4'
    }
    $result.status='startup_boundary_capability_pass'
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
if ($result.status -ne 'startup_boundary_capability_pass') { exit 2 }
