$ErrorActionPreference = 'Continue'

Write-Host "============================================"
Write-Host "  VNRPS Integrated Launcher"
Write-Host "============================================"
Write-Host ""

# 개인 환경 경로 로드 (gitignore 처리 — 리포에 커밋되지 않음)
$pathsFile = Join-Path $PSScriptRoot 'paths.local.ps1'
if (-not (Test-Path $pathsFile)) {
    Write-Host "ERROR: paths.local.ps1 not found." -ForegroundColor Red
    Write-Host "  paths.local.ps1.example 을 paths.local.ps1 로 복사한 뒤 본인 환경에 맞게 채워주세요." -ForegroundColor Red
    exit 1
}
. $pathsFile

$script:procs = @()

function Track($name, $proc) {
    if ($proc) {
        $script:procs += [PSCustomObject]@{ Name = $name; ProcId = $proc.Id }
    }
}

# 1. ComfyUI
Write-Host "[1/5] Starting ComfyUI..."
Track 'ComfyUI' (Start-Process -PassThru `
    -WorkingDirectory $Paths.ComfyUIDir `
    -FilePath (Join-Path $Paths.ComfyUIDir $Paths.ComfyUIBat))

# 2. GPT-SoVITS
Write-Host "[2/5] Starting GPT-SoVITS (api_v2.py @ 9880)..."
Track 'GPT-SoVITS' (Start-Process -PassThru `
    -WorkingDirectory $Paths.GPTSoVITSDir `
    -FilePath (Join-Path $Paths.GPTSoVITSDir $Paths.GPTSoVITSPython) `
    -ArgumentList 'api_v2.py','-a','127.0.0.1','-p','9880')

# 3. Ollama (untracked - already a background tray app)
Write-Host "[3/5] Checking Ollama..."
$ollama = Get-Process -Name 'ollama app' -ErrorAction SilentlyContinue
if (-not $ollama) {
    Start-Process -FilePath $Paths.OllamaExe | Out-Null
    Write-Host "      -> Ollama launched (untracked, will stay in tray)"
} else {
    Write-Host "      -> Ollama already running, skip"
}

# 4. Backend (프로젝트 루트 기준 상대경로 — 클론 위치와 무관하게 동작)
Write-Host "[4/5] Starting VNRPS Backend (uvicorn @ 8000)..."
$backendCmd = '. .\.venv\Scripts\Activate.ps1; uvicorn vnrps.main:app --host 127.0.0.1 --port 8000 --reload'
Track 'Backend' (Start-Process -PassThru `
    -WorkingDirectory (Join-Path $PSScriptRoot 'backend') `
    -FilePath 'powershell.exe' `
    -ArgumentList '-NoExit','-ExecutionPolicy','Bypass','-Command',$backendCmd)

# 5. Frontend
Write-Host "[5/5] Starting VNRPS Frontend (vite @ 5173)..."
Track 'Frontend' (Start-Process -PassThru `
    -WorkingDirectory (Join-Path $PSScriptRoot 'frontend') `
    -FilePath 'cmd.exe' `
    -ArgumentList '/k','npm run dev')

Write-Host ""
Write-Host "Tracked PIDs (Ollama excluded):"
$script:procs | ForEach-Object { Write-Host ("  - {0,-12} PID={1}" -f $_.Name, $_.ProcId) }

# Wait for frontend port 5173 LISTEN.
# netstat is the most reliable check across IPv4/IPv6 and dual-stack binding modes.
Write-Host ""
Write-Host "Waiting for frontend port 5173 to be in LISTENING state..."
$ready = $false
for ($i = 1; $i -le 120; $i++) {
    $listening = (netstat -an | Select-String -Pattern ':5173\s.*LISTENING' -Quiet)
    if ($listening) {
        $ready = $true
        Write-Host "  -> Port 5173 is LISTENING (after $i second(s))"
        break
    }
    Start-Sleep -Seconds 1
}

if ($ready) {
    Write-Host ""
    Write-Host "Frontend port up. Waiting 3 seconds for backend to settle..."
    Start-Sleep -Seconds 3
    Write-Host "============================================"
    Write-Host "  All services up. Opening browser..."
    Write-Host "============================================"
    Start-Process 'http://127.0.0.1:5173'
} else {
    Write-Host ""
    Write-Host "Timeout: port 5173 did not enter LISTENING state in 120 seconds."
    Write-Host "Check the frontend (cmd) window for errors."
}

Write-Host ""
Write-Host "============================================"
Write-Host "  VNRPS is running."
Write-Host "  Press ENTER here to STOP ALL VNRPS services and close."
Write-Host "  (Ollama is NOT stopped - it stays in the tray.)"
Write-Host "============================================"
[void](Read-Host)

Write-Host ""
Write-Host "Stopping VNRPS services..."
foreach ($entry in $script:procs) {
    # /T kills the entire process tree (cmd/powershell wrapper + node/python child)
    & taskkill.exe /PID $entry.ProcId /T /F 2>&1 | Out-Null
    if ($LASTEXITCODE -eq 0) {
        Write-Host ("  - {0,-12} (PID={1}) stopped" -f $entry.Name, $entry.ProcId)
    } else {
        Write-Host ("  - {0,-12} (PID={1}) already gone or stop failed" -f $entry.Name, $entry.ProcId)
    }
}

Write-Host ""
Write-Host "Done. Closing in 2 seconds..."
Start-Sleep -Seconds 2
