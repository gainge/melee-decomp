[CmdletBinding(DefaultParameterSetName='Run')]
param(
    [Parameter(Mandatory=$true,ParameterSetName='Run')][string]$Probe,
    [Parameter(Mandatory=$true,ParameterSetName='Run')][ValidatePattern('^[a-z0-9]+(?:-[a-z0-9]+)*$')][string]$Trial,
    [Parameter(ParameterSetName='Run')][int]$Count,
    [Parameter(ParameterSetName='Run')][int]$PauseMs,
    [Parameter(ParameterSetName='Run')][switch]$Connected,
    [Parameter(ParameterSetName='Run')][switch]$FixedRTC,
    [Parameter(ParameterSetName='Run')][string]$AdvanceMode,
    [Parameter(ParameterSetName='Run')][int]$CPUCore,
    [Parameter(ParameterSetName='Run')][string]$MovieName,
    [Parameter(ParameterSetName='Run')][string]$Observation,
    [Parameter(ParameterSetName='Run')][string]$RepeatControl,
    [Parameter(ParameterSetName='Run')][int]$MaxSeconds,
    [Parameter(ParameterSetName='Run')][int]$StopWaitSeconds,
    [Parameter(ParameterSetName='Run')][switch]$FirstOnly,
    [Parameter(ParameterSetName='Run')][ValidatePattern('^[a-z0-9-]+\.json$')][string]$ParametersFile,
    [Parameter(ParameterSetName='Run')][switch]$Plan,
    [Parameter(Mandatory=$true,ParameterSetName='List')][switch]$List,
    [Parameter(Mandatory=$true,ParameterSetName='Test')][switch]$SelfTest
)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'r21_launcher_support.ps1')
$launcherRegistryPath = Join-Path $PSScriptRoot 'r21-launch-probes.json'
$launcherBase = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
$launcherCaptureRoot = Join-Path $launcherBase 'local\gdb-r21'
$launcherArchiveRoot = Join-Path $launcherBase 'local\dolphin-launcher'
$launcherLease = $null; $launcherRecord = $null; $launcherExit = 1; $launcherFailure = $null
try {
    if ($SelfTest) { & (Join-Path $PSScriptRoot 'test_r21_launcher.ps1'); exit 0 }
    if ($List) { (Read-R21LauncherRegistry $launcherRegistryPath).probes | ConvertTo-Json -Depth 5; exit 0 }
    $launcherOverrides = @{}
    foreach ($name in @('Trial','Count','PauseMs','Connected','FixedRTC','AdvanceMode','CPUCore','MovieName',
                        'Observation','RepeatControl','MaxSeconds','StopWaitSeconds','FirstOnly')) {
        if ($PSBoundParameters.ContainsKey($name)) { $launcherOverrides[$name] = $PSBoundParameters[$name] }
    }
    if ($ParametersFile) {
        $parameterPath = Join-Path (Join-Path $launcherCaptureRoot 'launch-requests') $ParametersFile
        if ((Get-Item -LiteralPath $parameterPath).Length -gt 65536) { throw 'Parameters JSON exceeds 64 KiB' }
        $extra = Get-Content -LiteralPath $parameterPath -Raw | ConvertFrom-Json
        if ($extra -isnot [pscustomobject]) { throw 'Parameters JSON must contain one object' }
        foreach ($property in $extra.PSObject.Properties) {
            if ($property.Name -in @('Trial','Probe','Plan','List','SelfTest','ParametersFile') -or
                $launcherOverrides.ContainsKey($property.Name)) { throw ('Duplicate or reserved JSON parameter: ' + $property.Name) }
            $launcherOverrides[$property.Name] = $property.Value
        }
    }
    $launcherPlan = New-R21LaunchPlan $PSScriptRoot $launcherRegistryPath $Probe $launcherOverrides
    Assert-R21LaunchPaths $launcherPlan $launcherCaptureRoot $launcherArchiveRoot
    if ($Plan) { $launcherPlan | ConvertTo-Json -Depth 8; exit 0 }
    $null = [IO.Directory]::CreateDirectory($launcherArchiveRoot)
    $launcherLease = Open-R21LaunchLease (Join-Path $launcherArchiveRoot 'run.lock')
    Assert-R21DolphinIdle
    Assert-R21LaunchPaths $launcherPlan $launcherCaptureRoot $launcherArchiveRoot
    $launcherRecordPath = Join-Path $launcherArchiveRoot $Trial
    $null = New-Item -ItemType Directory -Path $launcherRecordPath -ErrorAction Stop
    $launcherRecord = $launcherRecordPath
    foreach ($name in @('r21-launch.ps1','r21_launcher_support.ps1','r21-launch-probes.json')) {
        Copy-Item -LiteralPath (Join-Path $PSScriptRoot $name) -Destination (Join-Path $launcherRecord $name)
    }
    Copy-Item -LiteralPath $launcherPlan.runner -Destination (Join-Path $launcherRecord 'selected-runner.ps1')
    if ($ParametersFile) { Copy-Item -LiteralPath $parameterPath -Destination (Join-Path $launcherRecord 'parameters.json') }
    $launcherPlan.launcher_sha256 = Get-R21LauncherHash (Join-Path $launcherRecord 'r21-launch.ps1')
    $launcherPlan.support_sha256 = Get-R21LauncherHash (Join-Path $launcherRecord 'r21_launcher_support.ps1')
    $launcherPlan.registry_sha256 = Get-R21LauncherHash (Join-Path $launcherRecord 'r21-launch-probes.json')
    $launcherPlan.started_utc = [DateTime]::UtcNow.ToString('o')
    $launcherPlan.wrapper_pid = $PID
    $launcherPlan | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath (Join-Path $launcherRecord 'request.json') -Encoding UTF8
    if ((Get-R21LauncherHash $launcherPlan.runner) -ne $launcherPlan.runner_sha256 -or
        (Get-R21LauncherHash (Join-Path $launcherRecord 'selected-runner.ps1')) -ne $launcherPlan.runner_sha256) {
        throw 'Selected runner changed during preparation'
    }
    $launcherOutcome = @{}
    Invoke-R21SelectedRunner $launcherPlan.runner $launcherPlan.parameters $launcherOutcome
    $launcherExit = [int]$launcherOutcome.exit_code
} catch {
    [Console]::Error.WriteLine($_.Exception.Message)
    $launcherFailure = $_.Exception.Message
    $launcherExit = 1
} finally {
    try {
        if ($null -ne $launcherRecord) {
            @{finished_utc=[DateTime]::UtcNow.ToString('o');exit_code=$launcherExit;error=$launcherFailure} |
                ConvertTo-Json | Set-Content -LiteralPath (Join-Path $launcherRecord 'completion.json') -Encoding UTF8
        }
    } finally {
        if ($null -ne $launcherLease) { $launcherLease.Dispose() }
    }
}
exit $launcherExit
