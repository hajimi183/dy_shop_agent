# 一键启动三端：Java 业务中台(18080) + Python AI 层(8010) + Vue3 控制台(5188)
$root = Split-Path -Parent $PSScriptRoot
$scripts = Join-Path $root 'scripts'

Start-Process powershell -ArgumentList @('-NoExit', '-ExecutionPolicy', 'Bypass', '-File', (Join-Path $scripts 'start-backend.ps1'))
Start-Sleep -Seconds 2
Start-Process powershell -ArgumentList @('-NoExit', '-ExecutionPolicy', 'Bypass', '-File', (Join-Path $scripts 'start-ai.ps1'))
Start-Sleep -Seconds 2
Start-Process powershell -ArgumentList @('-NoExit', '-ExecutionPolicy', 'Bypass', '-File', (Join-Path $scripts 'start-web.ps1'))

Write-Host ''
Write-Host '已在新窗口启动三端服务：'
Write-Host '  Web 控制台   http://localhost:5188'
Write-Host '  Java 业务中台 http://127.0.0.1:18080'
Write-Host '  Python AI 层  http://127.0.0.1:8010'
Write-Host ''
Write-Host '后端首次启动需要建表与初始化演示数据（约 15~30 秒），请稍候再打开页面。'
