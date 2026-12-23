$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    Write-Error "未检测到 docker 命令。请先安装并启动 Docker Desktop（https://www.docker.com/products/docker-desktop/）。"
    exit 1
}

$prevPref = $ErrorActionPreference
$ErrorActionPreference = "Continue"
docker info *> $null
$dockerOk = ($LASTEXITCODE -eq 0)
$ErrorActionPreference = $prevPref
if (-not $dockerOk) {
    Write-Error "Docker 守护进程未运行，请先启动 Docker Desktop 并等待状态就绪。"
    exit 1
}

if (-not (Test-Path ".env")) {
    Copy-Item ".env.example" ".env"
    Write-Host "[INFO] 已从 .env.example 生成 .env"
}

Write-Host "[INFO] 启动 OpenEMR + MariaDB 容器..."
docker compose up -d
if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
}

$Python = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $Python)) {
    $Python = "python"
}
if (-not $env:PLAYWRIGHT_BROWSERS_PATH -and (Test-Path (Join-Path $Root ".browsers"))) {
    $env:PLAYWRIGHT_BROWSERS_PATH = Join-Path $Root ".browsers"
}

Write-Host "[INFO] 等待服务初始化并自动配置 OpenEMR REST API 与 OAuth2..."
& $Python (Join-Path $Root "scripts\init_openemr_api.py")
if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
}

Write-Host "[INFO] 执行 Phase 1 三端连通性验证..."
& $Python (Join-Path $Root "scripts\verify_phase1.py")
exit $LASTEXITCODE
