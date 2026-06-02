# ==========================================
# Worker Node Dockerfile
# 基于 Python 3.11 + Playwright + Xvfb
# 用于在无头环境中执行 RPA 自动化任务
# ==========================================
FROM python:3.11-slim-bookworm

# ==========================================
# 环境变量
# ==========================================
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright \
    DISPLAY=:99

# ==========================================
# 系统依赖
# ==========================================
RUN apt-get update && apt-get install -y --no-install-recommends \
    # Xvfb 用于无头浏览器
    xvfb \
    # 字体渲染
    fonts-liberation \
    # 浏览器依赖
    libnss3 \
    libnspr4 \
    libatk1.0-0 \
    libatk-bridge2.0-0 \
    libcups2 \
    libdrm2 \
    libdbus-1-3 \
    libxkbcommon0 \
    libxcomposite1 \
    libxdamage1 \
    libxfixes3 \
    libxrandr2 \
    libgbm1 \
    libpango-1.0-0 \
    libcairo2 \
    libasound2 \
    libatspi2.0-0 \
    # 网络工具
    curl \
    wget \
    # 清理缓存
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*

# ==========================================
# Python 依赖
# ==========================================
WORKDIR /app

# 预安装 Playwright 系统依赖 (避免每次运行时下载)
RUN pip install --no-cache-dir playwright==1.42.0 && \
    playwright install --with-deps chromium && \
    playwright install-deps chromium || true

# 复制依赖文件
COPY requirements-worker.txt /app/

# 安装 Worker 专用依赖
RUN pip install --no-cache-dir -r /app/requirements-worker.txt

# ==========================================
# 应用代码
# ==========================================
COPY worker/ /app/worker/

# 设置工作目录
WORKDIR /app

# ==========================================
# 健康检查
# ==========================================
HEALTHCHECK --interval=30s --timeout=10s --start-period=60s --retries=3 \
    CMD python -c "import sys; sys.exit(0)"

# ==========================================
# 容器行为
# ==========================================
# 注意：此镜像由 Master Node 通过 Docker SDK 动态拉起
# 运行时必须设置 auto_remove=True，由外部控制生命周期
ENTRYPOINT ["python", "-m", "worker.main"]
CMD ["--help"]
