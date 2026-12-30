$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$web = Join-Path $root 'web'

if (-not (Test-Path (Join-Path $web 'node_modules'))) {
    Write-Host '首次启动：安装前端依赖（npmmirror 镜像）...'
    Push-Location $web
    try { npm install --registry=https://registry.npmmirror.com } finally { Pop-Location }
}

Write-Host '启动 Web 控制台：http://localhost:5188  （/api 代理到 18080，/api/ai 代理到 8010）'
Push-Location $web
try {
    npm run dev
} finally {
    Pop-Location
}
