<#
# 配置包打包（在 MatrixWorkNumSysServer/deploy 目录运行，可随后端工程一起 push）。
# 产出 matrix-server-bundle.tar.gz：服务器离线部署所需的编排、环境变量、安装脚本
# 和后端归档（历史 PDF/签名）。镜像与前端页面均不在此打包：
#   - 两个镜像由各自工程的 build-image.ps1 生成；
#   - 前端页面已打进 web 镜像，页面走前端容器（公网 9529），无需后端托管 dist。
# 本脚本只依赖后端工程自身，与前端工程目录完全解耦。
#
# 用法：
#   .\pack-config.ps1
#>
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

function Invoke-Native {
    param([string]$File, [string[]]$Arguments)
    & $File @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "命令失败（退出码 $LASTEXITCODE）: $File $($Arguments -join ' ')"
    }
}

$deployDir = $PSScriptRoot
$serverDir = Split-Path -Parent $deployDir
$archivesDir = Join-Path $serverDir "archives"

if (-not (Test-Path $archivesDir)) {
    throw "缺少后端归档目录：$archivesDir"
}

Write-Host "==> 生成服务器环境变量"
$envLines = @(
    "# MySQL in server; check bind-address if connection fails",
    "MYSQL_HOST=host.docker.internal",
    "MYSQL_PORT=3306",
    "MYSQL_USER=matrix",
    "MYSQL_DATABASE=matrixworknum",
    "MYSQL_PASSWORD=",
    "API_PORT=9528",
    "WEB_PORT=9529",
    "# Mail notification (SMTP); leave MAIL_HOST empty to disable",
    "MAIL_HOST=",
    "MAIL_PORT=465",
    "MAIL_USER=",
    "MAIL_PASSWORD=",
    "MAIL_USE_SSL=true",
    "MAIL_USE_STARTTLS=false",
    "MAIL_FROM="
)
# LF 且不带 BOM，避免 Linux 上 docker compose 读到 CRLF
$envContent = ($envLines -join "`n") + "`n"

# 组装到临时目录，保证包内路径结构与服务器脚本约定一致
$staging = Join-Path ([System.IO.Path]::GetTempPath()) ("matrix-bundle-" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Force -Path $staging | Out-Null
try {
    Write-Host "==> 组装部署文件"
    Copy-Item (Join-Path $deployDir "docker-compose.server.yml") $staging -Force
    Copy-Item (Join-Path $deployDir "install.sh") $staging -Force
    [System.IO.File]::WriteAllText(
        (Join-Path $staging ".env.server"),
        $envContent,
        (New-Object System.Text.UTF8Encoding -ArgumentList $false)
    )

    New-Item -ItemType Directory -Force -Path (Join-Path $staging "MatrixWorkNumSysServer") | Out-Null
    Copy-Item $archivesDir (Join-Path $staging "MatrixWorkNumSysServer/archives") -Recurse -Force

    Write-Host "==> 打包"
    $bundle = Join-Path $deployDir "matrix-server-bundle.tar.gz"
    if (Test-Path $bundle) { Remove-Item $bundle -Force }
    Invoke-Native "tar" @("czf", $bundle, "-C", $staging, ".")

    Write-Host "完成：$bundle"
    Write-Host "请把 matrix-api.tar、matrix-web.tar 与该文件拷到服务器同一目录后执行 sh install.sh"
} finally {
    if (Test-Path $staging) { Remove-Item -Recurse -Force $staging }
}
