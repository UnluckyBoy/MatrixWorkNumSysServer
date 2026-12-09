# 后端镜像：FastAPI + MySQL 客户端，默认 9528 端口
# 构建：docker build -t matrix-work-num-sys-api .
# 运行：docker run -d -p 9528:9528 -e MYSQL_HOST=host.docker.internal matrix-work-num-sys-api

FROM python:3.12-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOST=0.0.0.0 \
    PORT=9528 \
    TZ=Asia/Shanghai

# 编号按日期生成，容器必须使用北京时间，否则 0:00-8:00 会算成前一天
RUN apt-get update \
    && apt-get install -y --no-install-recommends tzdata \
    && rm -rf /var/lib/apt/lists/*

# 依赖单独一层，代码变更时可复用安装缓存
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# 归档目录通过 volume 持久化；这里先建好，避免权限或路径问题
RUN mkdir -p /app/archives/signatures

HEALTHCHECK --interval=30s --timeout=3s --start-period=10s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:9528/api/health', timeout=2)" || exit 1

EXPOSE 9528

CMD ["python", "main.py"]
