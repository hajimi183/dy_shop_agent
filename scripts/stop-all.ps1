# 停止占用 18080 / 8010 / 5188 端口的服务进程
foreach ($port in @(18080, 8010, 5188)) {
    $conns = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
    if ($conns) {
        $pids = $conns | Select-Object -ExpandProperty OwningProcess -Unique
        foreach ($processId in $pids) {
            try {
                Stop-Process -Id $processId -Force -ErrorAction Stop
                Write-Host "已停止端口 $port 的进程 $processId"
            } catch {
                Write-Host "停止端口 $port 的进程 $processId 失败：$($_.Exception.Message)"
            }
        }
    } else {
        Write-Host "端口 $port 没有监听进程"
    }
}
