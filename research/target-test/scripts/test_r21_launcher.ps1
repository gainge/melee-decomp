# Synthetic fixtures only: never dispatch a real capture runner or start Dolphin.
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'r21_launcher_support.ps1')
$testRoot = Join-Path ([IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))) ('local\dolphin-launcher-tests\' + [guid]::NewGuid().ToString('N'))
$null = New-Item -ItemType Directory -Path $testRoot
$script:launcherChecks = 0
function Check([bool]$Condition, [string]$Message) {
    if (-not $Condition) { throw ('Self-test failed: ' + $Message) }
    $script:launcherChecks++
}
function Reject([scriptblock]$Action, [string]$Pattern) {
    $failure = $null
    try { & $Action | Out-Null } catch { $failure = $_.Exception.Message }
    Check ($null -ne $failure -and $failure -match $Pattern) ('Expected rejection: ' + $Pattern + '; got ' + $failure)
}
$fixture = Join-Path $testRoot 'run_gdb_fixture_v1.ps1'
@'
param([ValidatePattern('^[a-z0-9-]+$')][string]$Trial='default',
      [ValidateRange(1,10)][int]$Count=3, [switch]$Connected,
      [ValidateSet('Control','Trace')][string]$Observation='Control',
      [string]$Payload='literal', [string]$MovieName='fixture.dtm', [string]$RepeatControl='')
@{trial=$Trial;count=$Count;connected=[bool]$Connected;payload=$Payload;script=$PSCommandPath;root=$PSScriptRoot} |
    ConvertTo-Json | Set-Content -LiteralPath (Join-Path $PSScriptRoot 'received.json') -Encoding UTF8
exit 7
'@ | Set-Content -LiteralPath $fixture -Encoding UTF8
$registry = Join-Path $testRoot 'registry.json'
@{schema_version=1;probes=@{'fixture-v1'=@{runner='run_gdb_fixture_v1.ps1';sha256=(Get-R21LauncherHash $fixture)}}} |
    ConvertTo-Json -Depth 5 | Set-Content -LiteralPath $registry -Encoding UTF8
$overrides = @{Trial='fresh';Connected=$false;Payload='$(throw "evaluated"); literal'}
$plan = New-R21LaunchPlan $testRoot $registry 'fixture-v1' $overrides
Check ($plan.parameters.Count -eq 3) 'default value preserved'
Check ($plan.parameters.Connected -eq $false) 'explicit false switch preserved'
Check (-not (Test-Path (Join-Path $testRoot 'received.json'))) 'planning did not execute runner'
Reject { New-R21LaunchPlan $testRoot $registry '../fixture-v1' $overrides } 'Invalid probe'
Reject { New-R21LaunchPlan $testRoot $registry 'missing-v1' $overrides } 'Unregistered'
Reject { Get-R21RunnerParameters $fixture @{Trial='fresh';Extra=1} } 'does not support'
Reject { Get-R21RunnerParameters $fixture @{Count=11} } 'range rejected'
Reject { Get-R21RunnerParameters $fixture @{Observation='Oops'} } 'set rejected'
Reject { Get-R21RunnerParameters $fixture @{Trial='../old'} } 'pattern rejected'
Reject { Get-R21RunnerParameters $fixture @{Count='3'} } 'Expected integer'
Reject { Get-R21RunnerParameters $fixture @{Connected='false'} } 'Expected boolean'
$capture = Join-Path $testRoot 'captures'; $archive = Join-Path $testRoot 'archives'
$null = New-Item -ItemType Directory -Path $capture,$archive
Reject { Assert-R21LaunchPaths $plan $capture $archive } 'existing DTM'
Set-Content -LiteralPath (Join-Path $capture 'fixture.dtm') -Value 'synthetic'
Assert-R21LaunchPaths $plan $capture $archive
$script:launcherChecks++
$null = New-Item -ItemType Directory -Path (Join-Path $archive 'fresh')
Reject { Assert-R21LaunchPaths $plan $capture $archive } 'Preserve existing'
$plan.parameters.Trial='next'; $plan.parameters.Observation='Trace'
Reject { Assert-R21LaunchPaths $plan $capture $archive } 'requires RepeatControl'
$plan.parameters.RepeatControl='../outside'
Reject { Assert-R21LaunchPaths $plan $capture $archive } 'RepeatControl must name'
$plan.parameters.RepeatControl='control'
$null = New-Item -ItemType Directory -Path (Join-Path $capture 'control')
Set-Content -LiteralPath (Join-Path $capture 'control\result.json') -Value '{}'
Assert-R21LaunchPaths $plan $capture $archive
$script:launcherChecks++
$plan.parameters.MovieName='../fixture.dtm'
Reject { Assert-R21LaunchPaths $plan $capture $archive } 'existing DTM'
$leasePath = Join-Path $testRoot 'run.lock'
$lease = Open-R21LaunchLease $leasePath
try { Reject { Open-R21LaunchLease $leasePath } 'run lease' } finally { $lease.Dispose() }
$lease = Open-R21LaunchLease $leasePath
$lease.Dispose()
Check (Test-Path -LiteralPath $leasePath) 'lease can reopen without deleting lock file'
$outcome = @{}
Invoke-R21SelectedRunner $fixture $plan.parameters $outcome
$received = Get-Content -LiteralPath (Join-Path $testRoot 'received.json') -Raw | ConvertFrom-Json
Check ($outcome.exit_code -eq 7) ('child exit status preserved; got ' + $outcome.exit_code)
Check ($received.payload -eq $overrides.Payload) 'payload passed literally'
Check ($received.connected -eq $false -and $received.count -eq 3) 'typed dispatch'
Check ($received.script -eq $fixture -and $received.root -eq $testRoot) 'runner self-path preserved'
Add-Content -LiteralPath $fixture -Value '# modified'
Reject { New-R21LaunchPlan $testRoot $registry 'fixture-v1' $overrides } 'Registered runner changed'
$realRegistry = Read-R21LauncherRegistry (Join-Path $PSScriptRoot 'r21-launch-probes.json')
foreach ($entry in $realRegistry.probes.PSObject.Properties) {
    $null = New-R21LaunchPlan $PSScriptRoot (Join-Path $PSScriptRoot 'r21-launch-probes.json') $entry.Name @{Trial='launcher-selftest-plan'}
    $script:launcherChecks++
}
# Exercise the actual launcher's run branch in a separate fixture tree. Only the
# synthetic runner is registered; the idle check is stubbed in the copied support.
$dispatchBase = Join-Path $testRoot 'dispatch'
$dispatchScripts = Join-Path $dispatchBase 'scripts'
$dispatchCapture = Join-Path $dispatchBase 'local\gdb-r21'
$dispatchRequests = Join-Path $dispatchCapture 'launch-requests'
$null = New-Item -ItemType Directory -Path $dispatchScripts,$dispatchRequests
$dispatchLauncher = Join-Path $dispatchScripts 'r21-launch.ps1'
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'r21-launch.ps1') -Destination $dispatchLauncher
$dispatchSupport = Join-Path $dispatchScripts 'r21_launcher_support.ps1'
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'r21_launcher_support.ps1') -Destination $dispatchSupport
Add-Content -LiteralPath $dispatchSupport -Value "`nfunction Assert-R21DolphinIdle { }"
$dispatchFixture = Join-Path $dispatchScripts 'run_gdb_fixture_v1.ps1'
Copy-Item -LiteralPath $fixture -Destination $dispatchFixture
@{schema_version=1;probes=@{'fixture-v1'=@{runner='run_gdb_fixture_v1.ps1';sha256=(Get-R21LauncherHash $dispatchFixture)}}} |
    ConvertTo-Json -Depth 5 | Set-Content -LiteralPath (Join-Path $dispatchScripts 'r21-launch-probes.json') -Encoding UTF8
Set-Content -LiteralPath (Join-Path $dispatchCapture 'fixture.dtm') -Value 'synthetic'
@{Payload=$overrides.Payload;Connected=$false;Count=5} | ConvertTo-Json |
    Set-Content -LiteralPath (Join-Path $dispatchRequests 'extra.json') -Encoding UTF8
& $dispatchLauncher -Probe fixture-v1 -Trial end-to-end -ParametersFile extra.json
Check ($LASTEXITCODE -eq 7) 'whole launcher propagates runner exit code'
$dispatchArchive = Join-Path $dispatchBase 'local\dolphin-launcher\end-to-end'
$request = Get-Content -LiteralPath (Join-Path $dispatchArchive 'request.json') -Raw | ConvertFrom-Json
$completion = Get-Content -LiteralPath (Join-Path $dispatchArchive 'completion.json') -Raw | ConvertFrom-Json
Check ($completion.exit_code -eq 7 -and $null -eq $completion.error) 'completion record preserves runner status'
Check ($request.parameters.Count -eq 5 -and $request.parameters.Connected -eq $false -and
       $request.parameters.Payload -eq $overrides.Payload) 'JSON parameters reach launch record'
Check ($request.runner_sha256 -eq (Get-R21LauncherHash (Join-Path $dispatchArchive 'selected-runner.ps1')) -and
       $request.launcher_sha256 -eq (Get-R21LauncherHash (Join-Path $dispatchArchive 'r21-launch.ps1')) -and
       $request.support_sha256 -eq (Get-R21LauncherHash (Join-Path $dispatchArchive 'r21_launcher_support.ps1')) -and
       $request.registry_sha256 -eq (Get-R21LauncherHash (Join-Path $dispatchArchive 'r21-launch-probes.json'))) 'archive hashes match copied artifacts'
$dispatchReceived = Get-Content -LiteralPath (Join-Path $dispatchScripts 'received.json') -Raw | ConvertFrom-Json
Check ($dispatchReceived.count -eq 5 -and $dispatchReceived.payload -eq $overrides.Payload -and
       $dispatchReceived.connected -eq $false) 'JSON parameters reach synthetic runner'
$released = Open-R21LaunchLease (Join-Path $dispatchBase 'local\dolphin-launcher\run.lock')
$released.Dispose()
$script:launcherChecks++
$preview = & $dispatchLauncher -Probe fixture-v1 -Trial preview-only -Plan | ConvertFrom-Json
Check ($LASTEXITCODE -eq 0 -and $preview.parameters.Trial -eq 'preview-only' -and
       -not (Test-Path (Join-Path $dispatchBase 'local\dolphin-launcher\preview-only')) -and
       -not (Test-Path (Join-Path $dispatchCapture 'preview-only'))) 'whole launcher plan is read-only'
@{passed=$script:launcherChecks;dolphin_started=$false;fixtures=$testRoot;registered_probes=@($realRegistry.probes.PSObject.Properties).Count} |
    ConvertTo-Json | Tee-Object -FilePath (Join-Path $testRoot 'selftest.json')
