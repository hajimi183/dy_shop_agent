$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$ai = Join-Path $root 'ai-service'
$venvPython = Join-Path $ai '.venv\Scripts\python.exe'

if (-not (Test-Path $venvPython)) {
    Write-Host '首次启动：创建 Python 虚拟环境并安装依赖（清华镜像）...'
    Push-Location $ai
    try {
        python -m venv .venv
        & $venvPython -m pip install -i https://pypi.tuna.tsinghua.edu.cn/simple --upgrade pip -q
        & $venvPython -m pip install -i https://pypi.tuna.tsinghua.edu.cn/simple -r requirements.txt
    } finally {
        Pop-Location
    }
}

Write-Host '启动 AI 层（FastAPI + LangGraph）：http://127.0.0.1:8010'
Push-Location $ai
try {
    $env:PYTHONIOENCODING = 'utf-8'
    & $venvPython -m uvicorn app.main:app --host 127.0.0.1 --port 8010
} finally {
    Pop-Location
}
