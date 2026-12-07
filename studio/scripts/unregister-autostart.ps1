# Removes silent Windows auto-start task AND stops running HQ processes cleanly.
$taskName = "LaCasaDelContenidoHQ"
$stopScript = Join-Path $PSScriptRoot "stop-hq.ps1"

if (Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue) {
    Stop-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
    Unregister-ScheduledTask -TaskName $taskName -Confirm:$false
    Write-Output "Removed scheduled task '$taskName'."
} else {
    Write-Output "Scheduled task '$taskName' was not registered."
}

& $stopScript
