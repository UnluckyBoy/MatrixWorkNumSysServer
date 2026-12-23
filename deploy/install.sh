#!/bin/sh
# 服务器端离线安装脚本（在 openEuler 上执行）
# 前置：把 matrix-api.tar、matrix-web.tar、matrix-server-bundle.tar.gz 三个文件
#       拷到服务器同一目录，并在该目录执行：
#         tar xzf matrix-server-bundle.tar.gz
#         sh install.sh
set -eu

echo "==> 准备目录与环境变量"
if [ ! -f .env ]; then
  cp .env.server .env
else
  # 保留已填写的配置（含 SMTP 参数），仅补齐 .env 中缺失的键
  while IFS='=' read -r key value || [ -n "$key" ]; do
    case "$key" in
      ''|\#*) continue ;;
    esac
    if ! grep -q "^${key}=" .env; then
      printf '%s=%s\n' "$key" "$value" >> .env
    fi
  done < .env.server
fi
mkdir -p MatrixWorkNumSysServer/archives/signatures

echo "==> 加载前后端镜像"
docker load -i matrix-api.tar
docker load -i matrix-web.tar

echo "==> 启动容器"
docker compose -f docker-compose.server.yml up -d

echo "部署完成："
echo "  http://<服务器IP>:9529  （页面入口，公网访问这个端口）"
echo "  http://<服务器IP>:9528/api/health  （后端 API，前后端通信在本机 docker 内网完成）"
echo "查看状态：docker compose -f docker-compose.server.yml ps"
