FROM python:3.12-slim

ARG UV_DEFAULT_INDEX=https://pypi.tuna.tsinghua.edu.cn/simple
ENV UV_DEFAULT_INDEX=${UV_DEFAULT_INDEX} \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TZ=Asia/Shanghai \
    PATH="/app/.venv/bin:$PATH"

WORKDIR /app

# 安装 uv
RUN pip install --no-cache-dir -i ${UV_DEFAULT_INDEX} uv

# 先拷贝依赖声明与锁文件，命中 Docker 分层缓存
COPY pyproject.toml uv.lock ./
RUN UV_CONCURRENT_DOWNLOADS=2 UV_CONCURRENT_INSTALLS=2 UV_NO_CACHE=1 uv sync --frozen --no-dev --no-install-project

# 拷贝应用代码与 Alembic 迁移配置
COPY app ./app
COPY alembic.ini ./
COPY alembic ./alembic

EXPOSE 8000

# --proxy-headers 确保在外部 Nginx 反代后正确识别客户端 IP 与 HTTPS 协议
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers ${UVICORN_WORKERS:-2} --proxy-headers --forwarded-allow-ips='*'"]
