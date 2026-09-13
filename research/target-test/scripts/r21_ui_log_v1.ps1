# One writer per file. Readers accept only newline-terminated UTF-8 JSON events.
function Write-R21UIEvent([string]$Path,[object]$Entry) {
    $bytes=[Text.Encoding]::UTF8.GetBytes(($Entry | ConvertTo-Json -Depth 10 -Compress)+"`n")
    $file=$null
    for($attempt=0;$attempt -lt 25;$attempt++) {
        try { $file=[IO.File]::Open($Path,[IO.FileMode]::Append,[IO.FileAccess]::Write,[IO.FileShare]::ReadWrite);break }
        catch [IO.IOException] { if($attempt -eq 24){throw};Start-Sleep -Milliseconds 20 }
    }
    try { $file.Write($bytes,0,$bytes.Length);$file.Flush() } finally { if($file){$file.Dispose()} }
}
function Read-R21UIEvents([string]$Path) {
    if (-not (Test-Path -LiteralPath $Path)) { return }
    $file=[IO.File]::Open($Path,[IO.FileMode]::Open,[IO.FileAccess]::Read,[IO.FileShare]::ReadWrite)
    $reader=New-Object IO.StreamReader($file,[Text.Encoding]::UTF8)
    try { $text=$reader.ReadToEnd() } finally { $reader.Dispose();$file.Dispose() }
    $last=$text.LastIndexOf([char]10)
    if ($last -lt 0) { return }
    foreach($line in $text.Substring(0,$last).Split([char]10)) {
        if ($line.Trim().Length) { $line | ConvertFrom-Json }
    }
}
