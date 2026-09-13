# Invoke only an owned Dolphin menu item; never send global keys or touch prompts.
param([Parameter(Mandatory=$true)][int]$OwnedProcessId,
      [ValidateSet('Save','Load')][string]$Action,
      [Parameter(Mandatory=$true)][string]$EvidencePath)
$ErrorActionPreference='Stop'
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
$log=New-Object 'System.Collections.Generic.List[object]'
function Record([string]$stage,[object]$detail) {
    $log.Add(@{utc=[DateTime]::UtcNow.ToString('o');stage=$stage;detail=$detail})
    ConvertTo-Json -InputObject @($log.ToArray()) -Depth 7 | Set-Content -LiteralPath $EvidencePath -Encoding UTF8
}
function Owned-Items {
    $condition=New-Object Windows.Automation.PropertyCondition([Windows.Automation.AutomationElement]::ProcessIdProperty,$OwnedProcessId)
    $windows=[Windows.Automation.AutomationElement]::RootElement.FindAll([Windows.Automation.TreeScope]::Children,$condition)
    foreach($window in $windows) {
        foreach($item in $window.FindAll([Windows.Automation.TreeScope]::Descendants,[Windows.Automation.Condition]::TrueCondition)) {
            if ($item.Current.ProcessId -eq $OwnedProcessId -and $item.Current.ControlType -eq [Windows.Automation.ControlType]::MenuItem) { $item }
        }
    }
}
try {
    $owned=Get-Process -Id $OwnedProcessId
    if ($owned.ProcessName -ne 'Dolphin') { throw 'Target is not Dolphin' }
    Record 'started' @{pid=$OwnedProcessId;action=$Action;executable=$owned.Path}
    $names=if($Action -eq 'Save'){@('Emulation','Save State','Save State to Selected Slot')}else{@('Emulation','Load State','Load State from Selected Slot')}
    foreach($name in $names) {
        $items=@(Owned-Items)
        Record 'menu_inventory' @($items | ForEach-Object {@{name=$_.Current.Name;enabled=$_.Current.IsEnabled;offscreen=$_.Current.IsOffscreen}})
        $matches=@($items | Where-Object {$_.Current.Name.Replace('&','').Trim() -eq $name -and $_.Current.IsEnabled})
        if ($matches.Count -ne 1) { throw ('Expected one owned menu item: '+$name+'; found '+$matches.Count) }
        $item=$matches[0]
        Record 'invoke_requested' $name
        $pattern=$null
        if ($name -ne $names[-1] -and $item.TryGetCurrentPattern([Windows.Automation.ExpandCollapsePattern]::Pattern,[ref]$pattern)) {
            $pattern.Expand()
        } elseif ($item.TryGetCurrentPattern([Windows.Automation.InvokePattern]::Pattern,[ref]$pattern)) {
            $pattern.Invoke()
        } else { throw ('No supported action for '+$name) }
        Record 'invoke_returned' $name
        Start-Sleep -Milliseconds 200
    }
    Record 'completed' $Action
} catch { Record 'failed' $_.Exception.Message;exit 2 }
