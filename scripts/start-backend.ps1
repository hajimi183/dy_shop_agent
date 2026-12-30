$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$backend = Join-Path $root 'backend'
$jar = Join-Path $backend 'aishop-app\target\aishop-app-1.0.0.jar'

if (-not (Test-Path $jar)) {
    Write-Host '未找到后端 jar，先执行 Maven 打包（跳过测试）...'
    Push-Location $backend
    try { mvn -q -DskipTests package } finally { Pop-Location }
}

Write-Host '启动 Java 业务中台：http://127.0.0.1:18080  （H2 文件库 ./data/aishop）'
Push-Location $backend
try {
    java "-Dfile.encoding=UTF-8" -jar 'aishop-app/target/aishop-app-1.0.0.jar'
} finally {
    Pop-Location
}
