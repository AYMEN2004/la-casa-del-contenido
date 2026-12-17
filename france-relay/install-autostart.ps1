# Silently auto-start La Casa France Relay every time Windows logs in (~15 MB RAM, no console window!)
$ErrorActionPreference = "Stop"
$relayDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$scriptPath = Join-Path $relayDir "relay_app.py"

$pyw = (Get-Command pythonw.exe -ErrorAction SilentlyContinue).Source
if (-not $pyw) {
    $py = (Get-Command python.exe -ErrorAction SilentlyContinue).Source
    if (-not $py) { throw "Python is not installed on PATH. Install Python 3.11+ first." }
    $pyw = Join-Path (Split-Path -Parent $py) "pythonw.exe"
    if (-not (Test-Path $pyw)) { $pyw = $py }
}

$taskName = "LaCasaFranceRelay"
$action = New-ScheduledTaskAction -Execute $pyw -Argument "`"$scriptPath`" --no-browser" -WorkingDirectory $relayDir
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -ExecutionTimeLimit ([TimeSpan]::Zero)

Unregister-ScheduledTask -TaskName $taskName -Confirm:$false -ErrorAction SilentlyContinue
Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Settings $settings -Description "La Casa del Contenido — Silent France Publisher & Auto-Stats Relay" | Out-Null
Start-ScheduledTask -TaskName $taskName
Write-Host "Installed & started '$taskName'! Manage anytime at http://127.0.0.1:8790" -ForegroundColor Green
