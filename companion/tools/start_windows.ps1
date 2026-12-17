# Starts the Volleyball Tracer helper app on Windows (run by start_helper_windows.bat).
# First run sets everything up. A newer volleyball-tracer-prototype zip in
# Downloads is installed first. On a PC with an NVIDIA card the AI model runs
# on the GPU (CUDA build of PyTorch).

# (Not 'Stop': Windows PowerShell 5.1 turns any stderr line of pip or python into an error.)
$ErrorActionPreference = 'Continue'
$companion = Split-Path $PSScriptRoot -Parent
$root = Split-Path $companion -Parent
Set-Location $companion
if ($args.Count -eq 0) { $argv = @('--model', 'volleyball') } else { $argv = @($args) }

function Fail($msg) {
    Write-Host ""
    Write-Host $msg -ForegroundColor Red
    exit 1
}

# ---------------------------------------------------------------- update
$dryRun = $args.Count -eq 1 -and $args[0] -eq '--dry-run'
$zip = Get-ChildItem -File (Join-Path $env:USERPROFILE 'Downloads') -Filter 'volleyball-tracer-prototype*.zip' -ErrorAction SilentlyContinue |
    Sort-Object LastWriteTime -Descending | Select-Object -First 1
$marker = Join-Path $root '.updated'
if ($zip -and (-not (Test-Path $marker) -or $zip.LastWriteTime -gt (Get-Item $marker).LastWriteTime)) {
    if ($dryRun) {
        Write-Host "Would install $($zip.Name), keeping companion\.venv and companion\models."
        exit 0
    }
    Write-Host "Installing update from $($zip.Name)..."
    $tmp = Join-Path $env:TEMP ('vbt-' + [guid]::NewGuid())
    try {
        Expand-Archive -LiteralPath $zip.FullName -DestinationPath $tmp -Force -ErrorAction Stop
        $src = Join-Path $tmp 'volleyball-tracer'
        if (Test-Path -LiteralPath (Join-Path $src 'companion\tools\start_windows.ps1') -PathType Leaf) {
            robocopy $src $root /E /NFL /NDL /NJH /NJS /NP /XD .venv models .git /XF .updated | Out-Null
            if ($LASTEXITCODE -ge 8) { throw "copy failed ($LASTEXITCODE)" }
            Set-Content -LiteralPath $marker -Value (Get-Date -Format o) -ErrorAction Stop
            if ($zip.LastWriteTime -gt (Get-Item -LiteralPath $marker).LastWriteTime) {
                (Get-Item -LiteralPath $marker).LastWriteTime = $zip.LastWriteTime
            }
            Remove-Item -LiteralPath $tmp -Recurse -Force
            Write-Host "Updated. The tracer in Chrome reloads itself (if it says it's out of date, click reload on it in chrome://extensions)."
            & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot 'start_windows.ps1') @argv
            exit $LASTEXITCODE
        }
        Write-Host "That zip didn't look right; starting the version you have."
    } catch {
        Write-Host "Couldn't install the update ($_); starting the version you have."
    }
    if (Test-Path -LiteralPath $tmp) { Remove-Item -LiteralPath $tmp -Recurse -Force -ErrorAction SilentlyContinue }
}

if ($dryRun) {
    if ($zip) { Write-Host "No update. $($zip.Name) is not newer than .updated." }
    else { Write-Host "No matching zip in Downloads." }
    exit 0
}

# ----------------------------------------------------------------- Python
$py = Join-Path $companion '.venv\Scripts\python.exe'
if (-not (Test-Path (Join-Path $companion '.venv\.installed'))) {
    Write-Host "Setting up for the first time, this takes a few minutes..."
    if (Test-Path '.venv') { Remove-Item '.venv' -Recurse -Force }
    $made = $false
    foreach ($cmd in @('py -3.12', 'py -3.13', 'py -3', 'python')) {
        $parts = $cmd -split ' '
        if (-not (Get-Command $parts[0] -ErrorAction SilentlyContinue)) { continue }
        $rest = @($parts | Select-Object -Skip 1) + @('-m', 'venv', '.venv')
        & $parts[0] @rest 2>$null
        if ($LASTEXITCODE -eq 0 -and (Test-Path $py)) { $made = $true; break }
    }
    if (-not $made) { Fail "Couldn't find Python. Install Python 3.12 from python.org (tick 'Add python.exe to PATH') and run this again." }
    & $py -m pip install --upgrade pip
    & $py -m pip install -r requirements.txt
    if ($LASTEXITCODE -ne 0) { Fail "Install failed. Send a screenshot of this window." }
    Copy-Item requirements.txt '.venv\.requirements'
    Set-Content '.venv\.installed' 'ok'
}
$reqOld = if (Test-Path '.venv\.requirements') { Get-Content '.venv\.requirements' -Raw } else { '' }
if ((Get-Content requirements.txt -Raw) -ne $reqOld) {
    Write-Host "Installing new requirements..."
    & $py -m pip install -r requirements.txt
    if ($LASTEXITCODE -ne 0) { Fail "Install failed. Send a screenshot of this window." }
    Copy-Item requirements.txt '.venv\.requirements' -Force
}

# ---------------------------------------------------- AI model (+ GPU)
if ($argv -contains '--model') {
    $hasNvidia = [bool](Get-Command nvidia-smi -ErrorAction SilentlyContinue)
    if ($hasNvidia) {
        & $py -c "import torch, sys; sys.exit(0 if torch.cuda.is_available() else 1)" 2>$null
        if ($LASTEXITCODE -ne 0) {
            Write-Host "Installing the GPU version of PyTorch for your NVIDIA card (one time, a few minutes)..."
            & $py -m pip uninstall -y torch torchvision 2>$null | Out-Null
            $ok = $false
            foreach ($cu in @('cu128', 'cu130', 'cu126')) {
                & $py -m pip install torch torchvision --index-url "https://download.pytorch.org/whl/$cu"
                if ($LASTEXITCODE -ne 0) { continue }
                & $py -c "import torch, sys; sys.exit(0 if torch.cuda.is_available() else 1)" 2>$null
                if ($LASTEXITCODE -eq 0) { $ok = $true; break }
                & $py -m pip uninstall -y torch torchvision 2>$null | Out-Null
            }
            if (-not $ok) { Write-Host "Couldn't get the GPU working (update the NVIDIA driver?). Using the CPU for now." }
        }
    }
    & $py -c "import ultralytics" 2>$null
    if ($LASTEXITCODE -ne 0) {
        Write-Host "Installing the AI add-on (one time, a few minutes)..."
        & $py -m pip install ultralytics
        if ($LASTEXITCODE -ne 0) { Fail "Install failed. Send a screenshot of this window." }
    }
}

Write-Host "Starting helper app. Keep this window open while watching."
& $py -m vbtracer.server @argv
