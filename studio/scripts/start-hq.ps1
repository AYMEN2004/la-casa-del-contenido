# Silent Single-Entrypoint Launcher for La Casa del Contenido HQ (`127.0.0.1:8787`)
# Starts: 3D HQ Server + Live WebSockets + Locked Daily Scheduler + Telegram Bot (if studio/.env configured)
$ErrorActionPreference = "Stop"

$studioDir = Split-Path -Parent $PSScriptRoot
$repoRoot = Split-Path -Parent $studioDir
$serverScript = Join-Path $studioDir "hq-server\server.py"
$logsDir = Join-Path $studioDir "logs"

# Auto-resolve Python venv across any Windows machine (env override -> repo .venv -> studio .venv -> Antigravity venv -> PATH)
$pyCandidates = @(
    @(
        $env:STUDIO_PYTHON,
        (Join-Path $repoRoot ".venv\Scripts\python.exe"),
        (Join-Path $studioDir ".venv\Scripts\python.exe"),
        (Join-Path $env:USERPROFILE ".gemini\antigravity\scratch\studio-automation\.venv\Scripts\python.exe")
    ) | Where-Object { $_ -and (Test-Path -LiteralPath $_) }
)

if ($pyCandidates.Count -gt 0) {
    $py = $pyCandidates[0]
} else {
    $pyCmd = Get-Command python -ErrorAction SilentlyContinue
    if (-not $pyCmd) { throw "Python 3.11+ not found. Create a .venv or set STUDIO_PYTHON." }
    $py = $pyCmd.Source
}

New-Item -ItemType Directory -Force -Path $logsDir | Out-Null
$logFile = Join-Path $logsDir ("hq-{0}.log" -f (Get-Date -Format "yyyy-MM-dd"))

# Port lock guard: never launch a second HQ server / scheduler / bot if 127.0.0.1:8787 is already live!
try {
    $tcp = New-Object System.Net.Sockets.TcpClient
    $async = $tcp.BeginConnect("127.0.0.1", 8787, $null, $null)
    if ($async.AsyncWaitHandle.WaitOne(400, $false) -and $tcp.Connected) {
        $tcp.Close()
        Add-Content -Path $logFile -Value ("[{0}] HQ already listening on 127.0.0.1:8787 — skipping duplicate start." -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"))
        exit 0
    }
    $tcp.Close()
} catch {
    # Port not open — proceed with startup
}

Set-Location $repoRoot
Add-Content -Path $logFile -Value ("[{0}] Starting La Casa del Contenido HQ on http://127.0.0.1:8787 (Python: {1}) ..." -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $py)
# Uvicorn writes normal INFO logs to stderr; PowerShell 5.1 aborts on stderr if ErrorActionPreference=Stop!
$ErrorActionPreference = "Continue"
& $py $serverScript *>> $logFile
