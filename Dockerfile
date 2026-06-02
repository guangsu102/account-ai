# ==========================================
# Master Node Dockerfile
# 基于 Python 3.11 slim 的 FastAPI 运行镜像
# ==========================================
FROM python:3.11-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt /app/
RUN pip install --no-cache-dir -r /app/requirements.txt

COPY master/ /app/master/
COPY alembic.ini /app/
COPY .env.example /app/.env.example

EXPOSE 8000

CMD ["uvicorn", "master.main:app", "--host", "0.0.0.0", "--port", "8000"]
