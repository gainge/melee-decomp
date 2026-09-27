# Shared only by the launcher and its tests. Existing capture runners are unchanged.
function Get-R21LauncherHash([string]$Path) {
    return (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLowerInvariant()
}

function Read-R21LauncherRegistry([string]$Path) {
    $registry = Get-Content -LiteralPath $Path -Raw | ConvertFrom-Json
    if ($registry.schema_version -ne 1 -or $null -eq $registry.probes) { throw 'Unsupported launcher registry' }
    return $registry
}

function Get-R21RunnerParameters([string]$Path, [hashtable]$Overrides) {
    $tokens = $null; $parseErrors = $null
    $ast = [System.Management.Automation.Language.Parser]::ParseFile($Path, [ref]$tokens, [ref]$parseErrors)
    if ($parseErrors.Count -ne 0 -or $null -eq $ast.ParamBlock) { throw 'Runner has invalid or missing parameter block' }
    $effective = @{}
    foreach ($parameter in $ast.ParamBlock.Parameters) {
        $name = $parameter.Name.VariablePath.UserPath
        $types = @($parameter.Attributes | Where-Object { $_ -is [System.Management.Automation.Language.TypeConstraintAst] })
        if ($types.Count -ne 1) { throw ('Expected one parameter type: ' + $name) }
        $type = $types[0].TypeName.FullName.ToLowerInvariant()
        if ($type -notin @('string', 'int', 'switch')) { throw ('Unsupported parameter type: ' + $name) }
        if ($Overrides.ContainsKey($name)) { $value = $Overrides[$name] }
        elseif ($null -ne $parameter.DefaultValue) { $value = $parameter.DefaultValue.SafeGetValue() }
        elseif ($type -eq 'switch') { $value = $false }
        else { throw ('Missing runner parameter: ' + $name) }
        switch ($type) {
            'string' { if ($value -isnot [string]) { throw ('Expected string: ' + $name) } }
            'int' {
                if ($value -isnot [int] -and $value -isnot [long]) { throw ('Expected integer: ' + $name) }
                $value = [int]$value
            }
            'switch' {
                if ($value -isnot [bool] -and $value -isnot [System.Management.Automation.SwitchParameter]) {
                    throw ('Expected boolean switch: ' + $name)
                }
                $value = [bool]$value
            }
        }
        foreach ($attribute in $parameter.Attributes) {
            if ($attribute -is [System.Management.Automation.Language.TypeConstraintAst]) { continue }
            if ($attribute.NamedArguments.Count -ne 0) { throw ('Unsupported named parameter attribute: ' + $name) }
            $values = @($attribute.PositionalArguments | ForEach-Object { $_.SafeGetValue() })
            switch ($attribute.TypeName.FullName.ToLowerInvariant()) {
                'validatepattern' {
                    if ($values.Count -ne 1 -or [string]$value -notmatch $values[0]) { throw ('Parameter pattern rejected: ' + $name) }
                }
                'validateset' {
                    if ($value -notin $values) { throw ('Parameter set rejected: ' + $name) }
                }
                'validaterange' {
                    if ($values.Count -ne 2 -or $value -lt $values[0] -or $value -gt $values[1]) { throw ('Parameter range rejected: ' + $name) }
                }
                default { throw ('Unsupported parameter attribute: ' + $name) }
            }
        }
        $effective[$name] = $value
    }
    foreach ($name in $Overrides.Keys) {
        if (-not $effective.ContainsKey($name)) { throw ('Runner does not support parameter: ' + $name) }
    }
    return $effective
}

function New-R21LaunchPlan([string]$Scripts, [string]$RegistryPath, [string]$Probe, [hashtable]$Overrides) {
    if ($Probe -cnotmatch '^[a-z0-9]+(?:-[a-z0-9]+)*$') { throw 'Invalid probe name' }
    $registry = Read-R21LauncherRegistry $RegistryPath
    $entry = $registry.probes.PSObject.Properties[$Probe]
    if ($null -eq $entry) { throw ('Unregistered probe: ' + $Probe) }
    $profile = $entry.Value
    if ($profile.runner -cnotmatch '^run_gdb_[a-z0-9_]+\.ps1$' -or $profile.sha256 -cnotmatch '^[0-9a-f]{64}$') {
        throw 'Invalid runner registry entry'
    }
    $runner = Join-Path $Scripts $profile.runner
    $info = Get-Item -LiteralPath $runner -ErrorAction Stop
    if ($info.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Runner must not be a link/reparse point' }
    if ((Get-R21LauncherHash $runner) -ne $profile.sha256) {
        throw ('Registered runner changed: ' + $Probe + '. Preserve executed versions; register a new runner version.')
    }
    $parameters = Get-R21RunnerParameters $runner $Overrides
    if (-not $parameters.ContainsKey('Trial') -or $parameters.Trial -cnotmatch '^[a-z0-9]+(?:-[a-z0-9]+)*$') {
        throw 'A fresh, explicitly named trial is required'
    }
    return [ordered]@{
        schema_version = 1; probe = $Probe; runner = $runner; runner_sha256 = $profile.sha256
        parameters = $parameters
        validation_scope = 'Registry identity and declared parameter types/constraints. Runner-specific fixture checks remain authoritative.'
    }
}

function Assert-R21LaunchPaths($Plan, [string]$CaptureRoot, [string]$ArchiveRoot) {
    $trial = $Plan.parameters.Trial
    foreach ($root in @($CaptureRoot, $ArchiveRoot)) {
        if (Test-Path -LiteralPath (Join-Path $root $trial)) { throw ('Preserve existing trial or launch record: ' + $trial) }
    }
    if ($Plan.parameters.ContainsKey('MovieName')) {
        $movie = $Plan.parameters.MovieName
        if ($movie -cnotmatch '^[a-z0-9-]+\.dtm$' -or -not (Test-Path -LiteralPath (Join-Path $CaptureRoot $movie) -PathType Leaf)) {
            throw 'Movie must be an existing DTM directly in local/gdb-r21'
        }
    }
    if ($Plan.parameters.ContainsKey('RepeatControl') -and $Plan.parameters.RepeatControl -ne '') {
        $control = $Plan.parameters.RepeatControl
        if ($control -cnotmatch '^[a-z0-9]+(?:-[a-z0-9]+)*$' -or
            -not (Test-Path -LiteralPath (Join-Path $CaptureRoot ($control + '\result.json')) -PathType Leaf)) {
            throw 'RepeatControl must name an existing local trial with result.json'
        }
    }
    if ($Plan.parameters.ContainsKey('RepeatControl') -and $Plan.parameters.Observation -eq 'Trace' -and
        $Plan.parameters.RepeatControl -eq '') { throw 'This Trace runner requires RepeatControl' }
}

function Open-R21LaunchLease([string]$Path) {
    try { return [IO.File]::Open($Path, [IO.FileMode]::OpenOrCreate, [IO.FileAccess]::ReadWrite, [IO.FileShare]::None) }
    catch { throw 'Another launcher holds the run lease, or the lease path is inaccessible. Do not delete the lease file to force a run.' }
}

function Assert-R21DolphinIdle {
    if (@(Get-Process -Name Dolphin -ErrorAction SilentlyContinue).Count -ne 0) { throw 'Dolphin is already running; leave it undisturbed' }
    if (Get-NetTCPConnection -LocalPort 55121 -State Listen -ErrorAction SilentlyContinue) { throw 'R21 debugger port is occupied; leave its owner undisturbed' }
}

function Invoke-R21SelectedRunner([string]$Path, [hashtable]$Parameters, [hashtable]$Outcome) {
    # Typed splatting preserves explicit false switches and avoids command-string evaluation.
    $global:LASTEXITCODE = 0
    & $Path @Parameters
    $succeeded = $?
    $Outcome.exit_code = $global:LASTEXITCODE
    if (-not $succeeded -and $Outcome.exit_code -eq 0) { $Outcome.exit_code = 1 }
}
