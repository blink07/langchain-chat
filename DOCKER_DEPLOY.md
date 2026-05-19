# Docker 部署指南

本文档描述如何使用 Docker Compose 将 LangChain RAG 问答系统（后端 + 前端 + PostgreSQL）完整编排并部署到生产环境。

---

## 目录

- [前置条件](#前置条件)
- [目录结构](#目录结构)
- [配置文件准备](#配置文件准备)
- [一键启动](#一键启动)
- [服务说明](#服务说明)
- [常用命令](#常用命令)
- [数据持久化](#数据持久化)
- [生产环境建议](#生产环境建议)
- [故障排查](#故障排查)

---

## 前置条件

- Docker 20.10+
- Docker Compose v2.0+（`docker compose` 命令）
- 阿里云通义 API Key（或其他 OpenAI 兼容接口的 Key）

---

## 目录结构

部署前确保项目结构如下：

```
langchain-demo/
├── docker-compose.yml        # 编排文件（见下文创建）
├── Dockerfile                # 后端镜像（见下文创建）
├── web/
│   └── Dockerfile            # 前端镜像（见下文创建）
├── app/
│   └── .env                  # 环境变量（不提交 git）
├── knowledge/                # 挂载到容器，放置知识库文档
├── vector_db/                # 挂载到容器，FAISS 备用索引
└── nginx/
    └── default.conf          # Nginx 反向代理配置（见下文）
```

---

## 配置文件准备

### 1. 后端 Dockerfile

创建 `Dockerfile`（项目根目录）：

```dockerfile
FROM python:3.11-slim

WORKDIR /app

# 安装系统依赖（psycopg3 需要 libpq）
RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq-dev gcc \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# 非 root 用户运行
RUN useradd -m appuser && chown -R appuser:appuser /app
USER appuser

EXPOSE 8000

CMD ["python", "run_server.py"]
```

### 2. 前端 Dockerfile

创建 `web/Dockerfile`：

```dockerfile
# ── Stage 1: 构建 ──
FROM node:20-alpine AS builder

WORKDIR /app
COPY package*.json ./
RUN npm ci

COPY . .
RUN npm run build

# ── Stage 2: Nginx 静态服务 ──
FROM nginx:alpine

COPY --from=builder /app/dist /usr/share/nginx/html
COPY nginx.conf /etc/nginx/conf.d/default.conf

EXPOSE 80
```

### 3. 前端 Nginx 配置

创建 `web/nginx.conf`：

```nginx
server {
    listen 80;
    server_name _;

    root /usr/share/nginx/html;
    index index.html;

    # Vue Router History 模式支持
    location / {
        try_files $uri $uri/ /index.html;
    }

    # 反向代理到后端 API
    location /api/ {
        proxy_pass http://backend:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        # SSE 流式支持
        proxy_buffering off;
        proxy_cache off;
        proxy_read_timeout 300s;
    }

    location /health {
        proxy_pass http://backend:8000;
        proxy_set_header Host $host;
    }
}
```

### 4. 环境变量文件

创建 `.env`（**项目根目录**，供 docker-compose.yml 读取）：

```dotenv
# ─── LLM ───
OPENAI_API_KEY=sk-your-dashscope-api-key
LLM_MODEL=qwen-plus
LLM_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
LLM_TEMPERATURE=0.7

# ─── Embedding ───
EMBEDDING_MODEL=text-embedding-v4
EMBEDDING_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
EMBEDDING_DIMENSIONS=1024

# ─── PostgreSQL ───
POSTGRES_USER=postgres
POSTGRES_PASSWORD=your-strong-password
POSTGRES_DB=langchain_rag
PG_CONNECTION=postgresql+psycopg://postgres:your-strong-password@db:5432/langchain_rag
PG_COLLECTION_NAME=langchain_docs

# ─── JWT ───
JWT_SECRET_KEY=your-super-secret-key-at-least-32-chars
JWT_ALGORITHM=HS256
JWT_EXPIRE_MINUTES=1440

# ─── RAG ───
CHUNK_SIZE=500
CHUNK_OVERLAP=50
TOP_K=4
```

> **安全提示：** 将 `.env` 加入 `.gitignore`，不要提交真实密钥到代码仓库。

---

## docker-compose.yml

在项目根目录创建 `docker-compose.yml`：

```yaml
version: "3.9"

services:

  # ── PostgreSQL + pgvector ──────────────────────────────────────
  db:
    image: pgvector/pgvector:pg16
    container_name: langchain_db
    restart: unless-stopped
    environment:
      POSTGRES_USER: ${POSTGRES_USER}
      POSTGRES_PASSWORD: ${POSTGRES_PASSWORD}
      POSTGRES_DB: ${POSTGRES_DB}
    volumes:
      - pgdata:/var/lib/postgresql/data
      - ./scripts/init_db.sql:/docker-entrypoint-initdb.d/init.sql:ro
    ports:
      - "5432:5432"          # 仅开发调试时暴露，生产可移除
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U ${POSTGRES_USER} -d ${POSTGRES_DB}"]
      interval: 10s
      timeout: 5s
      retries: 5

  # ── FastAPI 后端 ──────────────────────────────────────────────
  backend:
    build:
      context: .
      dockerfile: Dockerfile
    container_name: langchain_backend
    restart: unless-stopped
    env_file:
      - .env
    environment:
      # 覆盖 .env 中的数据库地址，使用容器内部 DNS
      PG_CONNECTION: postgresql+psycopg://${POSTGRES_USER}:${POSTGRES_PASSWORD}@db:5432/${POSTGRES_DB}
    volumes:
      - ./knowledge:/app/knowledge      # 知识库文档（可在宿主机直接放文件）
      - ./vector_db:/app/vector_db      # FAISS 备用索引持久化
    ports:
      - "8000:8000"                     # 仅开发调试时暴露，生产通过 Nginx 访问
    depends_on:
      db:
        condition: service_healthy
    healthcheck:
      test: ["CMD-SHELL", "curl -f http://localhost:8000/health || exit 1"]
      interval: 30s
      timeout: 10s
      retries: 3
      start_period: 30s

  # ── Vue 3 前端（Nginx）──────────────────────────────────────────
  frontend:
    build:
      context: ./web
      dockerfile: Dockerfile
    container_name: langchain_frontend
    restart: unless-stopped
    ports:
      - "80:80"
    depends_on:
      backend:
        condition: service_healthy

volumes:
  pgdata:
    driver: local

networks:
  default:
    name: langchain_network
```

### init_db.sql（自动初始化 pgvector）

创建 `scripts/init_db.sql`：

```sql
-- 启用 pgvector 扩展（镜像已内置，此处确保自动激活）
CREATE EXTENSION IF NOT EXISTS vector;
```

---

## 一键启动

```bash
# 进入项目根目录
cd langchain-demo

# 构建镜像并启动所有服务（首次较慢）
docker compose up --build -d

# 查看启动日志
docker compose logs -f

# 等待 backend healthy 后，访问前端
# http://localhost
```

首次启动时 FastAPI lifespan 会自动创建所有业务表和向量表，无需手动执行 SQL（`init_db.sql` 仅负责启用 pgvector 扩展）。

---

## 服务说明

| 服务 | 容器名 | 端口 | 说明 |
|------|--------|------|------|
| `db` | `langchain_db` | 5432 | PostgreSQL 16 + pgvector |
| `backend` | `langchain_backend` | 8000 | FastAPI 后端 |
| `frontend` | `langchain_frontend` | 80 | Vue 3 前端（Nginx 反代） |

**访问地址：**

| 地址 | 说明 |
|------|------|
| http://localhost | Vue 3 前端 |
| http://localhost/api/v1/... | 后端 API（通过 Nginx 代理） |
| http://localhost:8000/docs | Swagger UI（开发环境） |
| http://localhost:8000/health | 健康检查 |

---

## 常用命令

```bash
# 启动（后台）
docker compose up -d

# 重新构建某个服务并重启
docker compose up --build backend -d

# 查看所有服务状态
docker compose ps

# 查看某个服务日志
docker compose logs -f backend
docker compose logs -f frontend
docker compose logs -f db

# 进入后端容器
docker compose exec backend bash

# 进入数据库
docker compose exec db psql -U postgres -d langchain_rag

# 停止所有服务（保留数据卷）
docker compose down

# 停止并删除数据卷（会清空数据库！）
docker compose down -v

# 强制重新构建所有镜像
docker compose build --no-cache
```

---

## 数据持久化

| 数据 | 持久化方式 | 位置 |
|------|-----------|------|
| PostgreSQL 数据（用户、会话、向量） | Docker Volume `pgdata` | 容器内 `/var/lib/postgresql/data` |
| 知识库文档 | 宿主机目录挂载 | `./knowledge` → 容器 `/app/knowledge` |
| FAISS 备用索引 | 宿主机目录挂载 | `./vector_db` → 容器 `/app/vector_db` |

**备份数据库：**

```bash
# 备份
docker compose exec db pg_dump -U postgres langchain_rag > backup_$(date +%Y%m%d).sql

# 恢复
docker compose exec -T db psql -U postgres langchain_rag < backup_20260519.sql
```

---

## 生产环境建议

### 1. 使用 HTTPS

在 `frontend` 服务前加一层 Traefik 或 Nginx（宿主机）处理 TLS 终止，不要直接暴露 HTTP 80 端口。

### 2. 不暴露数据库和后端端口

生产环境中移除 `db` 和 `backend` 服务的 `ports` 映射，仅通过 Docker 内部网络通信：

```yaml
# 删除或注释以下内容
# db:
#   ports:
#     - "5432:5432"
# backend:
#   ports:
#     - "8000:8000"
```

### 3. 环境变量安全

使用 Docker Secrets 或云服务的密钥管理（AWS Secrets Manager / 阿里云 KMS）替代 `.env` 文件。

### 4. 资源限制

```yaml
# 在 backend 和 frontend 服务下添加
deploy:
  resources:
    limits:
      cpus: "1.0"
      memory: 1G
    reservations:
      memory: 512M
```

### 5. 日志收集

```yaml
# 在各服务下添加
logging:
  driver: "json-file"
  options:
    max-size: "50m"
    max-file: "3"
```

### 6. 生产 docker-compose.override.yml

```yaml
# docker-compose.override.yml（生产覆盖）
version: "3.9"
services:
  backend:
    command: ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "2"]
  db:
    ports: []    # 不暴露数据库端口
```

---

## 故障排查

### 后端无法连接数据库

```bash
# 检查 db 服务是否 healthy
docker compose ps db

# 查看数据库日志
docker compose logs db

# 手动测试连接（在 backend 容器内）
docker compose exec backend python -c "
import psycopg
conn = psycopg.connect('postgresql://postgres:password@db:5432/langchain_rag')
print('连接成功')
conn.close()
"
```

### pgvector 扩展未启用

```bash
docker compose exec db psql -U postgres -d langchain_rag -c "CREATE EXTENSION IF NOT EXISTS vector;"
```

### 前端 API 请求 502

确认 `web/nginx.conf` 中的 `proxy_pass` 地址为 `http://backend:8000`（使用容器服务名，不是 localhost）。

### 后端镜像构建失败（psycopg 安装失败）

确保 `Dockerfile` 中安装了 `libpq-dev gcc`：

```dockerfile
RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq-dev gcc \
    && rm -rf /var/lib/apt/lists/*
```

### 知识库文档未被索引

```bash
# 检查挂载目录
docker compose exec backend ls -la /app/knowledge

# 手动触发索引构建
curl -X POST http://localhost:8000/api/v1/chat/index \
  -H "Authorization: Bearer <your-token>" \
  -H "Content-Type: application/json" \
  -d '{}'
```
