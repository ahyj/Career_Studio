<#
本机一键启停：由根目录启动.cmd/停止.cmd 调用，也可传 -Action start|stop。
依赖已初始化的 backend/.venv、frontend/node_modules 和 PATH 中的 Node。
沿用应用的 .env；不安装依赖、不迁移数据库、不启动 PostgreSQL 或 Dify。
日志与进程记录写入 .local-run；关闭编辑器后进程继续运行。
#>
param(
    [ValidateSet('start', 'stop')][string]$Action = 'start',
    [switch]$NoBrowser
)

$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$runtime = Join-Path $root '.local-run'
$stateFile = Join-Path $runtime 'processes.json'
$records = @()
$lock = $null

function Get-TrackedProcess($record) {
    # PID 会被系统复用；创建时间一致才允许认为是本脚本启动的进程。
    $process = Get-Process -Id $record.pid -ErrorAction SilentlyContinue
    if ($process -and $process.StartTime.ToUniversalTime().Ticks.ToString() -eq $record.started) {
        return $process
    }
}

function Stop-TrackedProcesses {
    # 仅停止记录匹配的进程，不按端口或进程名称批量终止其他服务。
    foreach ($record in $script:records) {
        $process = Get-TrackedProcess $record
        if ($process) {
            # Windows 虚拟环境的 python.exe 会转发到子进程；必须一并停止其进程树。
            & taskkill.exe /PID $process.Id /T /F | Out-Null
            if ($LASTEXITCODE -ne 0 -and (Get-TrackedProcess $record)) {
                throw "无法停止 $($record.name)，请重试。"
            }
            $process.WaitForExit()
        }
    }
    if (Test-Path -LiteralPath $stateFile) {
        Remove-Item -LiteralPath $stateFile
    }
}

function Start-ServiceProcess($name, $executable, $arguments, $directory) {
    # 直接启动 Python/Node，不经 uv/pnpm 包装；停止时包含 Python 转发器的子进程。
    $process = Start-Process -FilePath $executable -ArgumentList $arguments `
        -WorkingDirectory $directory -WindowStyle Hidden -PassThru `
        -RedirectStandardOutput (Join-Path $runtime "$name.out.log") `
        -RedirectStandardError (Join-Path $runtime "$name.err.log")
    $script:records += [pscustomobject]@{
        name = $name
        pid = $process.Id
        started = $process.StartTime.ToUniversalTime().Ticks.ToString()
    }
    # 每启动一个进程就保存记录，避免后续启动失败时留下无法停止的后台进程。
    ConvertTo-Json -InputObject @($script:records) | Set-Content -LiteralPath $stateFile -Encoding UTF8
}

function Test-ServicesReady {
    # HTTP 可用且三个进程仍存活，才允许报告启动成功；不访问业务接口或外部服务。
    foreach ($record in $script:records) {
        if (-not (Get-TrackedProcess $record)) { throw "$($record.name) 已退出，请查看 $runtime 下的日志。" }
    }
    foreach ($url in @('http://127.0.0.1:8000/health', 'http://127.0.0.1:5173')) {
        try {
            $response = Invoke-WebRequest -Uri $url -UseBasicParsing -TimeoutSec 1
            if ($response.StatusCode -ne 200) { return $false }
        } catch { return $false }
    }
    foreach ($record in $script:records) {
        if (-not (Get-TrackedProcess $record)) { throw "$($record.name) 已退出，请查看 $runtime 下的日志。" }
    }
    return $true
}

try {
    New-Item -ItemType Directory -Path $runtime -Force | Out-Null
    # 文件独占锁防止双击多次时并发启动；文件可以保留，退出会自动释放句柄。
    $lock = [System.IO.File]::Open((Join-Path $runtime 'operation.lock'), 'OpenOrCreate', 'ReadWrite', 'None')
    if (Test-Path -LiteralPath $stateFile) {
        $records = Get-Content -LiteralPath $stateFile -Raw | ConvertFrom-Json
    }
    if ($Action -eq 'stop') {
        Stop-TrackedProcesses
        Write-Host 'Career Studio 已停止（仅处理本脚本启动的进程）。'
        exit 0
    }

    if ($records.Count -gt 0) {
        if (Test-ServicesReady) {
            Write-Host 'Career Studio 已在运行：http://127.0.0.1:5173'
            if (-not $NoBrowser) { Start-Process 'http://127.0.0.1:5173' }
            exit 0
        }
        throw '上次服务未完整运行，请先双击停止.cmd，再重新启动。'
    }

    $python = Join-Path $root 'backend/.venv/Scripts/python.exe'
    $vite = Join-Path $root 'frontend/node_modules/vite/bin/vite.js'
    if (-not (Test-Path -LiteralPath $python)) { throw '缺少后端虚拟环境，请先按 README 完成依赖初始化。' }
    if (-not (Test-Path -LiteralPath $vite)) { throw '缺少前端依赖，请先按 README 完成依赖初始化。' }
    $node = (Get-Command node.exe -ErrorAction Stop).Source
    foreach ($port in @(8000, 5173)) {
        $listener = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback, $port)
        try { $listener.Start() }
        catch { throw "端口 $port 已被占用；请先停止已有服务，脚本不会终止它。" }
        finally { $listener.Stop() }
    }

    try {
        Start-ServiceProcess 'api' $python '-m uvicorn app.main:app --host 127.0.0.1 --port 8000' (Join-Path $root 'backend')
        Start-ServiceProcess 'worker' $python '-m app.tasks.worker' (Join-Path $root 'backend')
        # shortcut: 沿用 Vite 开发服务器供本机使用；需要生产部署时改用正式静态资源服务。
        Start-ServiceProcess 'web' $node ('"{0}" --host 127.0.0.1 --port 5173 --strictPort' -f $vite) (Join-Path $root 'frontend')
        $timer = [System.Diagnostics.Stopwatch]::StartNew()
        while (-not (Test-ServicesReady)) {
            if ($timer.Elapsed.TotalSeconds -gt 30) { throw "启动超时，请查看 $runtime 下的日志。" }
            Start-Sleep -Milliseconds 300
        }
    } catch {
        Stop-TrackedProcesses
        throw
    }
    Write-Host "Career Studio 已启动：http://127.0.0.1:5173；日志：$runtime"
    if (-not $NoBrowser) { Start-Process 'http://127.0.0.1:5173' }
} catch {
    Write-Host "启停失败：$($_.Exception.Message)" -ForegroundColor Red
    exit 1
} finally {
    if ($lock) { $lock.Dispose() }
}
