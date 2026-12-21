param(
    [Parameter(Mandatory=$true)][string]$VpsHost,
    [string]$VpsUser = "ubuntu",
    [int]$Port = 8080,
    [string]$RemoteDir = "/opt/investgenius",
    [switch]$SkipFrontendBuild
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

if (-not $SkipFrontendBuild -or -not (Test-Path "frontend\dist\index.html")) {
    Write-Host "[1/4] Building frontend/dist locally..." -ForegroundColor Cyan
    Push-Location frontend
    npm run build
    Pop-Location
} else {
    Write-Host "[1/4] Using existing frontend/dist build (-SkipFrontendBuild)." -ForegroundColor Cyan
}

if (-not (Test-Path ".env.vps")) {
    throw ".env.vps not found. Create .env.vps with OPENROUTER_API_KEY, AUTH_USERNAME, AUTH_PASSWORD first."
}

$Archive = Join-Path $env:TEMP "investgenius_deploy.tar.gz"
if (Test-Path $Archive) { Remove-Item $Archive -Force }

Write-Host "[2/4] Packaging project (code + frontend/dist + .env.vps + private_portfolio.json)..." -ForegroundColor Cyan
tar -czf $Archive `
    --exclude=".git" `
    --exclude=".venv" `
    --exclude="__pycache__" `
    --exclude=".pytest_cache" `
    --exclude="frontend/node_modules" `
    --exclude="api key.txt" `
    --exclude="*.db" `
    --exclude=".env" `
    backend mcp_servers frontend/dist .env.vps pyproject.toml run.py

Write-Host "[3/4] Uploading bundle to ${VpsUser}@${VpsHost}:${RemoteDir} ..." -ForegroundColor Cyan
ssh "${VpsUser}@${VpsHost}" "sudo mkdir -p ${RemoteDir} && sudo chown -R ${VpsUser}:${VpsUser} ${RemoteDir}"
scp $Archive "${VpsUser}@${VpsHost}:${RemoteDir}/deploy.tar.gz"

Write-Host "[4/4] Installing dependencies & configuring systemd service on VPS..." -ForegroundColor Cyan
$RemoteScript = @"
set -euo pipefail
cd ${RemoteDir}
tar -xzf deploy.tar.gz
rm -f deploy.tar.gz
mv -f .env.vps .env
chmod 600 .env
mkdir -p backend/data

# Ensure 2GB swap on low-memory 2C2G VPS
if ! swapon --show | grep -q '/swapfile'; then
  sudo fallocate -l 2G /swapfile && sudo chmod 600 /swapfile && sudo mkswap /swapfile && sudo swapon /swapfile || true
  grep -q '/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab >/dev/null || true
fi

# Ensure Python3 venv
if ! command -v python3 >/dev/null 2>&1 || ! python3 -m venv --help >/dev/null 2>&1; then
  sudo apt-get update -y
  sudo apt-get install -y python3 python3-venv python3-pip
fi

if [ ! -x .venv/bin/python ]; then
  python3 -m venv .venv
fi
.venv/bin/pip install --upgrade pip -q
.venv/bin/pip install -r backend/requirements.txt -q
if ! PYTHONPATH=${RemoteDir}:${RemoteDir}/backend .venv/bin/alembic -c backend/alembic.ini upgrade head; then
  echo "[migrate] Existing pre-Alembic database detected; stamping 0001_initial_schema and upgrading..."
  PYTHONPATH=${RemoteDir}:${RemoteDir}/backend .venv/bin/alembic -c backend/alembic.ini stamp 0001_initial_schema
  PYTHONPATH=${RemoteDir}:${RemoteDir}/backend .venv/bin/alembic -c backend/alembic.ini upgrade head
fi

sudo tee /etc/systemd/system/investgenius.service >/dev/null <<EOF
[Unit]
Description=InvestGenius AI Research Terminal
After=network.target

[Service]
Type=simple
User=${VpsUser}
WorkingDirectory=${RemoteDir}
Environment=PYTHONPATH=${RemoteDir}:${RemoteDir}/backend
ExecStart=${RemoteDir}/.venv/bin/python -m uvicorn app.main:app --host 0.0.0.0 --port ${Port}
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable investgenius
sudo systemctl restart investgenius
sleep 2
sudo systemctl status investgenius --no-pager -l
echo "=== Deployed! Open http://${VpsHost}:${Port} ==="
"@

$RemoteScriptUnix = $RemoteScript -replace "`r`n", "`n"
ssh "${VpsUser}@${VpsHost}" $RemoteScriptUnix
Remove-Item $Archive -Force -ErrorAction SilentlyContinue
