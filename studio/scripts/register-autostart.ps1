# Registers silent Windows logon auto-start for La Casa del Contenido HQ (`127.0.0.1:8787`).
# Safe: runs under your current Windows user, hidden window, ignores duplicate instances.
$ErrorActionPreference = "Stop"

$taskName = "LaCasaDelContenidoHQ"
$startScript = Join-Path $PSScriptRoot "start-hq.ps1"

$action = New-ScheduledTaskAction `
    -Execute "powershell.exe" `
    -Argument ("-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"{0}`"" -f $startScript)

$trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$settings = New-ScheduledTaskSettingsSet `
    -ExecutionTimeLimit ([TimeSpan]::Zero) `
    -MultipleInstances IgnoreNew `
    -StartWhenAvailable

Register-ScheduledTask `
    -TaskName $taskName `
    -Action $action `
    -Trigger $trigger `
    -Settings $settings `
    -Description "Silent startup for La Casa del Contenido 3D Agent HQ (127.0.0.1:8787), daily scheduler, and Telegram bot." `
    -Force | Out-Null

Write-Output "Registered Windows auto-start task '$taskName'. Your HQ will start silently at Windows logon."
Write-Output "To remove it anytime, run: .\studio\scripts\unregister-autostart.ps1"
