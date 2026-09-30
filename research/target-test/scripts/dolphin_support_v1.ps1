# Read-only host diagnostics and file inventories for the stable capture runners.
Add-Type @'
using System;
using System.Text;
using System.Collections.Generic;
using System.Runtime.InteropServices;
public static class DolphinWindows {
 public delegate bool Callback(IntPtr h, IntPtr p);
 [DllImport("user32.dll")] static extern bool EnumWindows(Callback c, IntPtr p);
 [DllImport("user32.dll")] static extern int GetWindowText(IntPtr h, StringBuilder s, int n);
 [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr h);
 [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr h, out uint p);
 [DllImport("user32.dll")] static extern IntPtr GetForegroundWindow();
 public static uint ForegroundPid() { uint p; GetWindowThreadProcessId(GetForegroundWindow(),out p); return p; }
 public static string[] Relevant(uint owned) {
  var r=new List<string>();
  EnumWindows((h,p)=> { if (!IsWindowVisible(h)) return true;
   uint pid; GetWindowThreadProcessId(h,out pid); var s=new StringBuilder(1024); GetWindowText(h,s,1024);
   string title=s.ToString();
   if (pid==owned || title.IndexOf("firewall",StringComparison.OrdinalIgnoreCase)>=0 || title.IndexOf("Windows Security",StringComparison.OrdinalIgnoreCase)>=0)
    r.Add(pid.ToString()+"|"+title);
   return true; },IntPtr.Zero); return r.ToArray();
 }
}
'@
function Get-TreeHash([string]$directory) {
    $map=[ordered]@{}
    foreach ($f in Get-ChildItem -LiteralPath $directory -File -Recurse | Sort-Object FullName) {
        $map[$f.FullName.Substring($directory.Length).TrimStart('\')]=(Get-FileHash -LiteralPath $f.FullName -Algorithm SHA256).Hash.ToLower()
    }
    return $map
}
function Get-ExternalState {
    $result=[ordered]@{utc=[DateTime]::UtcNow.ToString('o');paths=[ordered]@{}}
    $locations=@('D3DSCache','NVIDIA\DXCache','AMD\DxCache','Dolphin Emulator')
    foreach ($relative in $locations) {
        $dir=Join-Path $env:LOCALAPPDATA $relative
        $files=@();$errors=@()
        if (Test-Path -LiteralPath $dir) {
            $items=@(Get-ChildItem -LiteralPath $dir -Recurse -File -ErrorAction SilentlyContinue -ErrorVariable errors | Select-Object -First 5001)
            foreach ($f in $items | Select-Object -First 5000) {
                $files+=@{name=$f.FullName.Substring($dir.Length);bytes=$f.Length;modified_utc=$f.LastWriteTimeUtc.ToString('o')}
            }
            $result.paths[$relative]=@{exists=$true;files=$files;truncated=($items.Count -gt 5000);read_errors=@($errors | ForEach-Object {$_.Exception.Message})}
        } else { $result.paths[$relative]=@{exists=$false;files=@();truncated=$false;read_errors=@()} }
    }
    $defaultConfig=Join-Path $env:APPDATA 'Dolphin Emulator\Config'
    $result.default_roaming_config=if(Test-Path $defaultConfig){Get-TreeHash $defaultConfig}else{@{}}
    $result.dolphin_registry=try { Get-ItemProperty -LiteralPath 'HKCU:\Software\Dolphin Emulator' -ErrorAction Stop | Select-Object UserConfigPath,LocalUserConfig } catch { @{absent_or_unreadable=$_.Exception.Message} }
    return $result
}
function Get-FirewallState {
    $data=[ordered]@{utc=[DateTime]::UtcNow.ToString('o');mutations_performed=$false}
    try {
        $data.profiles=@(Get-NetFirewallProfile -PolicyStore ActiveStore | Select-Object Name,Enabled,DefaultInboundAction,DefaultOutboundAction,NotifyOnListen)
        $data.rules=@(Get-NetFirewallApplicationFilter -PolicyStore ActiveStore | Where-Object {$_.Program -like '*\Dolphin.exe'} | ForEach-Object {
            $app=$_
            foreach ($rule in @($app | Get-NetFirewallRule)) {
                @{name=$rule.Name;display_name=$rule.DisplayName;program=$app.Program;enabled=[string]$rule.Enabled;action=[string]$rule.Action;direction=[string]$rule.Direction;profile=[string]$rule.Profile;
                  ports=@($rule | Get-NetFirewallPortFilter | Select-Object Protocol,LocalPort,RemotePort);
                  addresses=@($rule | Get-NetFirewallAddressFilter | Select-Object LocalAddress,RemoteAddress)}
            }
        })
    } catch { $data.error=$_.Exception.Message }
    return $data
}
function Progress([string]$stage,[object]$detail=$null,[switch]$WindowState) {
    $entry=[ordered]@{utc=[DateTime]::UtcNow.ToString('o');stage=$stage;detail=$detail}
    if ($WindowState) {
        $owned=if($process){$process.Id}else{0}
        $entry.foreground_pid=[DolphinWindows]::ForegroundPid()
        $entry.owned_process_foreground=($entry.foreground_pid -eq $owned)
        $entry.relevant_windows=@([DolphinWindows]::Relevant($owned))
    }
    $entry | ConvertTo-Json -Depth 6 -Compress | Add-Content -LiteralPath (Join-Path $root 'progress.jsonl') -Encoding ASCII
    Write-Output ($entry.utc+' '+$stage+' '+[string]$detail)
}
