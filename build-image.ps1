<#
后端镜像打包（在 PyCharm 的 Terminal 中运行）。
构建 matrix-work-num-sys-api:latest 并导出为当前目录下的 matrix-api.tar。

用法：
    .\build-image.ps1
服务器是 ARM 架构时：
    .\build-image.ps1 -Platform linux/arm64

前提：已启动 Docker Desktop；configs/fonts 字体文件存在（PDF 需要）。
#>
param(
    [string]$Platform = ""
)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

function Invoke-Native {
    param([string]$File, [string[]]$Arguments)
    & $File @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "命令失败（退出码 $LASTEXITCODE）: $File $($Arguments -join ' ')"
    }
}

Write-Host "==> 构建后端镜像"
if ($Platform) {
    Invoke-Native "docker" @("buildx", "build", "--platform", $Platform, "-t", "matrix-work-num-sys-api:latest", ".", "--load")
} else {
    Invoke-Native "docker" @("build", "-t", "matrix-work-num-sys-api:latest", ".")
}

Write-Host "==> 导出为 matrix-api.tar"
Invoke-Native "docker" @("save", "matrix-work-num-sys-api:latest", "-o", "matrix-api.tar")

Write-Host "完成：$PSScriptRoot\matrix-api.tar"
