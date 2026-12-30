# 应用镜像：Agent Server + Browser Worker + 市场服务共用
FROM python:3.13.11-slim-bookworm

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    DEBIAN_FRONTEND=noninteractive \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright \
    PATH="/app/.venv/bin:$PATH" \
    TZ=Asia/Shanghai

WORKDIR /app

RUN pip install --no-cache-dir uv

# 先安装 Python 依赖，利用 Docker 构建缓存
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

# 拷贝项目代码并完成可编辑安装
COPY src ./src
COPY langgraph.json ./
RUN uv sync --frozen --no-dev

# slim 镜像缺少 libatomic1，Playwright 的 Node 驱动启动前必须先安装
RUN apt-get update \
    && apt-get install -y --no-install-recommends libatomic1 \
    && rm -rf /var/lib/apt/lists/*

# Playwright 自带 Chromium、系统依赖与中文字体
RUN python -m playwright install --with-deps chromium \
    && apt-get update \
    && apt-get install -y --no-install-recommends fonts-noto-cjk curl tzdata \
    && fc-cache -f \
    && rm -rf /var/lib/apt/lists/*

EXPOSE 2024 8931 8932
