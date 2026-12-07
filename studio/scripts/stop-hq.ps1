# Folder-Scoped Stop Script — stops ONLY processes belonging to `...\Videos\yt\studio\`
# Never kills unrelated Python apps or Chrome browser windows!
$studioDir = Split-Path -Parent $PSScriptRoot
$matchFragment = $studioDir.ToLower()
$stopped = @()

Get-CimInstance Win32_Process | Where-Object {
    $_.CommandLine -and $_.CommandLine.ToLower().Contains($matchFragment) -and (
        $_.CommandLine -match "server\.py|telegram_bot\.py|ceo_orchestrator\.py|scheduler\.py"
    )
} | ForEach-Object {
    try {
        Stop-Process -Id $_.ProcessId -Force -ErrorAction Stop
        $stopped += ("PID {0} ({1})" -f $_.ProcessId, $_.Name)
    } catch {
        Write-Warning ("Could not stop PID {0}: {1}" -f $_.ProcessId, $_)
    }
}

$lockFile = Join-Path $studioDir "state\scheduler.lock"
if (Test-Path $lockFile) {
    Remove-Item -LiteralPath $lockFile -Force -ErrorAction SilentlyContinue
}

if ($stopped.Count -gt 0) {
    Write-Output ("Stopped studio HQ processes: " + ($stopped -join ", "))
} else {
    Write-Output "No running studio HQ processes found."
}
