param([ValidateSet('Start','Inspect','Capture','Stop')][string]$Action = 'Inspect',
      [ValidateSet('lua-qualification','boundary-r21','ring-r21','writer-r21')][string]$Experiment = 'lua-qualification')
$ErrorActionPreference = 'Stop'
$repo = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..\..'))
$runtime = Join-Path $repo ('research\target-test\local\' + $Experiment + '\runtime')
$pidfile = Join-Path $runtime 'User\Research\process-id.txt'
if ($Action -eq 'Start') {
    if (-not (Test-Path (Join-Path $runtime '..\setup.json'))) { throw 'Runtime preparation is not complete' }
    if (Test-Path $pidfile) {
        $existingId = [int](Get-Content $pidfile)
        if (Get-Process -Id $existingId -ErrorAction SilentlyContinue) { throw 'Probe process already exists' }
    }
    $exe = Join-Path $runtime 'Dolphin.exe'
    $iso = 'C:\Users\gaing\Desktop\Gaming\ISOs\Super Smash Bros. Melee (USA) (v1.02).iso'
    $boot = $iso
    if ($Experiment -ne 'lua-qualification') {
        $boot = Join-Path $runtime '..\probe.iso'
        if (-not (Test-Path (Join-Path $runtime '..\disc-build.json'))) { throw 'Experimental disc preparation is incomplete' }
    }
    $user = Join-Path $runtime 'User'
    $argsForDolphin = '-u "' + $user + '" -e "' + $boot + '"'
    $process = Start-Process -FilePath $exe -WorkingDirectory $runtime -ArgumentList $argsForDolphin -PassThru
    Set-Content -Path $pidfile -Value $process.Id
    Write-Output ('Started isolated Dolphin PID ' + $process.Id)
} elseif (Test-Path $pidfile) {
    $probeId = [int](Get-Content $pidfile)
    $process = Get-Process -Id $probeId -ErrorAction SilentlyContinue
    if ($process) {
        if ($process.Path -ne (Join-Path $runtime 'Dolphin.exe')) { throw 'PID no longer belongs to probe executable' }
        if ($Action -eq 'Stop') {
            $null = $process.CloseMainWindow()
            if (-not $process.WaitForExit(10000)) { $process.Kill() }
            Remove-Item -LiteralPath $pidfile -ErrorAction SilentlyContinue
            Write-Output 'Closed isolated probe process'
        } elseif ($Action -eq 'Capture') {
            Add-Type -AssemblyName System.Drawing
            Add-Type @'
using System;
using System.Runtime.InteropServices;
public class ProbeWindow {
 [StructLayout(LayoutKind.Sequential)] public struct Rect { public int L,T,R,B; }
 [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out Rect r);
 [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
}
'@
            $handle = $process.MainWindowHandle
            if ($handle -eq [IntPtr]::Zero) { throw 'No probe window available' }
            $null = [ProbeWindow]::SetForegroundWindow($handle)
            Start-Sleep -Milliseconds 250
            $rect = New-Object ProbeWindow+Rect
            $null = [ProbeWindow]::GetWindowRect($handle, [ref]$rect)
            $bitmap = New-Object Drawing.Bitmap(($rect.R-$rect.L), ($rect.B-$rect.T))
            $graphics = [Drawing.Graphics]::FromImage($bitmap)
            $graphics.CopyFromScreen($rect.L,$rect.T,0,0,$bitmap.Size)
            $bitmap.Save((Join-Path $runtime 'User\Research\window.png'))
            $graphics.Dispose(); $bitmap.Dispose()
            Write-Output 'Captured isolated probe window'
        } else {
            $process | Select-Object Id, MainWindowTitle, Responding, CPU, WorkingSet64 | ConvertTo-Json
        }
    } else {
        if ($Action -eq 'Stop') { Remove-Item -LiteralPath $pidfile -ErrorAction SilentlyContinue }
        Write-Output 'Probe process has exited'
    }
} else {
    $owned = @(Get-Process -Name Dolphin -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq (Join-Path $runtime 'Dolphin.exe') })
    foreach ($process in $owned) {
        if ($Action -eq 'Stop') {
            $null = $process.CloseMainWindow()
            if (-not $process.WaitForExit(10000)) { $process.Kill() }
            Write-Output 'Closed isolated probe process without PID file'
        } else { $process | Select-Object Id, MainWindowTitle, Responding | ConvertTo-Json }
    }
    if ($owned.Count -eq 0) { Write-Output 'Probe has not been started' }
}
