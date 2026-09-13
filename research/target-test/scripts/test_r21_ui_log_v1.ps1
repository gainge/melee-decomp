param([switch]$Child,[string]$EvidencePath,[ValidatePattern('^[a-z0-9-]+$')][string]$Trial='ui-log-test-01')
$ErrorActionPreference='Stop'
. (Join-Path $PSScriptRoot 'r21_ui_log_v1.ps1')
if ($Child) {
    for($i=0;$i -lt 100;$i++) { Write-R21UIEvent $EvidencePath @{sequence=$i;payload=([string][char]0x03bb)*5000};Start-Sleep -Milliseconds 2 }
    exit 0
}
$repo=[IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..\..'))
$root=Join-Path $repo ('research\target-test\local\gdb-r21\'+$Trial)
if(Test-Path $root){throw 'Preserve prior test evidence'}
New-Item -ItemType Directory -Path $root | Out-Null
$path=Join-Path $root 'concurrent.jsonl'
$childProcess=$null;$reads=0
try {
    $args='-NoProfile -ExecutionPolicy Bypass -File "'+$PSCommandPath+'" -Child -EvidencePath "'+$path+'"'
    $childProcess=Start-Process (Join-Path $PSHOME 'powershell.exe') -ArgumentList $args -PassThru -WindowStyle Hidden
    $null=$childProcess.Handle
    $deadline=[DateTime]::UtcNow.AddSeconds(30)
    do {
        $rows=@(Read-R21UIEvents $path);$reads++
        for($i=0;$i -lt $rows.Count;$i++) { if($rows[$i].sequence -ne $i -or $rows[$i].payload -cne ([string][char]0x03bb)*5000){throw 'Concurrent event corruption'} }
        if([DateTime]::UtcNow -gt $deadline){throw 'Concurrent test timeout'}
    } while (-not $childProcess.HasExited)
    $rows=@(Read-R21UIEvents $path)
    if($childProcess.ExitCode -ne 0 -or $rows.Count -ne 100){throw 'Incomplete writer'}
    $partial=Join-Path $root 'partial.jsonl'
    [IO.File]::WriteAllText($partial,"{`"sequence`":0}`n{`"sequence`":1",[Text.Encoding]::UTF8)
    $rows=@(Read-R21UIEvents $partial)
    if($rows.Count -ne 1 -or $rows[0].sequence -ne 0){throw 'Incomplete trailing event was accepted'}
    @{status='pass';events=100;concurrent_reads=$reads;partial_line_rejected=$true;child_closed=$childProcess.HasExited} | ConvertTo-Json | Set-Content (Join-Path $root 'result.json')
    Write-Output ('UI JSONL protocol passed: 100 concurrent events, '+$reads+' reads, incomplete trailing line ignored')
} finally { if($childProcess -and -not $childProcess.HasExited){$childProcess.Kill();$childProcess.WaitForExit()} }
