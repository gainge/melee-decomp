# Helpers for video exports; no Dolphin process is started by loading this file.
function Set-VideoIni([string]$Path, [string]$Section, [string]$Key, [string]$Value) {
    $lines = if (Test-Path -LiteralPath $Path) { @(Get-Content -LiteralPath $Path) } else { @() }
    $output = New-Object 'System.Collections.Generic.List[string]'
    $inside = $false; $written = $false; $found = $false
    foreach ($line in $lines) {
        if ($line -match '^\s*\[([^]]+)\]\s*$') {
            if ($inside -and -not $written) { $output.Add("$Key = $Value"); $written = $true }
            $inside = $Matches[1] -eq $Section
            if ($inside) { $found = $true }
        }
        if ($inside -and $line -match ('^\s*' + [regex]::Escape($Key) + '\s*=')) {
            if (-not $written) { $output.Add("$Key = $Value"); $written = $true }
        } else { $output.Add($line) }
    }
    if (-not $written) {
        if (-not $found) { $output.Add("[$Section]") }
        $output.Add("$Key = $Value")
    }
    [IO.File]::WriteAllLines($Path, $output, (New-Object Text.UTF8Encoding($false)))
}
