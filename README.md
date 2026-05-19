# LangChain RAG 问答系统

基于 **LangChain + LangGraph + PGVector + 阿里云通义（Qwen）** 构建的生产级文档问答（RAG）系统，支持多轮对话持久化、JWT 鉴权、LangGraph ReAct Agent、流式输出，并配备 Vue 3 前端界面。

---

## 目录

- [项目架构](#项目架构)
- [技术栈](#技术栈)
- [目录结构](#目录结构)
- [快速开始](#快速开始)
- [环境变量配置](#环境变量配置)
- [API 接口文档](#api-接口文档)
- [前端说明](#前端说明)
- [Demo 脚本说明](#demo-脚本说明)
- [工作流程](#工作流程)
- [Docker 部署](#docker-部署)

---

## 项目架构

```
┌──────────────────┐        HTTP / SSE       ┌────────────────────────────────┐
│   Vue 3 前端      │  ◄───── Proxy ────────►  │  FastAPI 后端 v3 (port 8000)   │
│   (port 3000)    │                           │                                │
│  ┌────────────┐  │                           │  ┌──────────────────────────┐  │
│  │ LoginView  │  │                           │  │  Auth API                │  │
│  │ ChatView   │  │                           │  │  /api/v1/auth/register   │  │
│  │ MainLayout │  │                           │  │  /api/v1/auth/login      │  │
│  └────────────┘  │                           │  └────────────┬─────────────┘  │
└──────────────────┘                           │               │ JWT            │
                                               │  ┌────────────▼─────────────┐  │
                                               │  │  Conversations API       │  │
                                               │  │  /api/v1/conversations   │  │
                                               │  └────────────┬─────────────┘  │
                                               │               │                │
                                               │  ┌────────────▼─────────────┐  │
                                               │  │  Chat API                │  │
                                               │  │  /api/v1/chat/send       │  │
                                               │  │  /api/v1/chat/stream     │  │
                                               │  │  /api/v1/chat/index      │  │
                                               │  └────────────┬─────────────┘  │
                                               └───────────────┼────────────────┘
                                                               │
                              ┌────────────────────────────────▼───────────────────────────┐
                              │               LangGraph ReAct Agent                        │
                              │                                                            │
                              │  ┌─────────────────┐    ┌──────────────────────────────┐  │
                              │  │  Qwen LLM        │    │  Tools                       │  │
                              │  │  (qwen-plus)     │◄──►│  ① RAG Retriever             │  │
                              │  └─────────────────┘    │  ② DuckDuckGo Web Search     │  │
                              │                          │  ③ Math Calculator           │  │
                              │                          └──────────────────────────────┘  │
                              │                                                            │
                              │  Checkpointer: AsyncPostgresSaver (对话历史持久化)           │
                              └───────────────────────────────┬────────────────────────────┘
                                                              │
                              ┌───────────────────────────────▼────────────────────────────┐
                              │               PostgreSQL                                   │
                              │                                                            │
                              │  ┌─────────────────────┐  ┌────────────────────────────┐  │
                              │  │  pgvector 向量表      │  │  业务表                    │  │
                              │  │  (langchain_docs)    │  │  users / conversations /   │  │
                              │  │  text-embedding-v4   │  │  messages                  │  │
                              │  └─────────────────────┘  └────────────────────────────┘  │
                              └────────────────────────────────────────────────────────────┘
```

---

## 技术栈

### 后端
| 组件 | 技术 | 版本/说明 |
|------|------|----------|
| Web 框架 | FastAPI + Uvicorn | 异步高性能 API 服务 (v3.0.0) |
| LLM | 阿里云通义 qwen-plus | OpenAI 兼容接口，支持流式输出 |
| Embedding | text-embedding-v4 | 阿里云，1024 维，兼容 OpenAI SDK |
| 向量数据库 | PostgreSQL + pgvector | PGVectorStore，持久化向量检索 |
| Agent 框架 | LangGraph ReAct Agent | 多工具自主决策，含 MemorySaver / AsyncPostgresSaver |
| RAG 链 | LangChain LCEL | 问题改写 + 检索增强问答（备用链） |
| 对话历史 | AsyncPostgresSaver | LangGraph checkpointer，持久化到 PostgreSQL |
| 业务持久化 | SQLAlchemy (async) + psycopg3 | 用户 / 会话 / 消息 ORM |
| 鉴权 | JWT (python-jose) | Bearer Token，注册 / 登录 / 路由保护 |
| 文档加载 | PyPDF / TextLoader / Markdown | 多格式文档解析与切分 |
| 工具 | DuckDuckGo Search / 数学计算器 / RAG Retriever | Agent 可用工具 |

### 前端
| 组件 | 技术 | 说明 |
|------|------|------|
| 框架 | Vue 3 + TypeScript | Composition API + Pinia 状态管理 |
| UI 库 | Element Plus | 组件库 |
| HTTP | Axios | API 请求封装 |
| Markdown | marked | AI 回答 Markdown 渲染 |
| 路由 | Vue Router 4 | 登录守卫 + 多页面 |
| 构建工具 | Vite 6 | 开发热重载 & 生产打包 |

---

## 目录结构

```
langchain-demo/
├── run_server.py              # 后端启动入口（Windows SelectorEventLoop 兼容）
│
├── app/                       # ===== FastAPI 后端应用 =====
│   ├── main.py                # FastAPI 入口，lifespan 管理（DB初始化、PGVector连接）
│   ├── config.py              # 全局配置（环境变量 + 默认值）
│   ├── .env                   # 本地环境变量（不提交 git）
│   │
│   ├── api/
│   │   ├── auth.py            # POST /api/v1/auth/register|login（JWT）
│   │   ├── chat_v2.py         # POST /api/v1/chat/send|stream|index（主聊天 API）
│   │   └── conversations.py   # CRUD /api/v1/conversations（会话管理）
│   │
│   ├── core/
│   │   ├── agent_chain.py     # LangGraph ReAct Agent（工具定义、checkpointer 管理）
│   │   ├── rag_chain.py       # LangChain LCEL RAG 链（备用，含问题改写）
│   │   ├── embedding.py       # Embedding 模型单例（text-embedding-v4）
│   │   ├── loader.py          # 文档加载 & RecursiveCharacterTextSplitter
│   │   ├── vector_store.py    # PGVectorStore 管理（建表、写入、检索）
│   │   └── auth.py            # JWT 生成与验证，get_current_user 依赖
│   │
│   ├── models/
│   │   ├── database.py        # SQLAlchemy async engine + session + init_db
│   │   ├── orm.py             # ORM: User / Conversation / Message
│   │   └── schema.py          # Pydantic 请求/响应模型
│   │
│   └── utils/
│       └── logger.py          # 统一 JSON 日志格式
│
├── knowledge/                 # 知识库文档目录（放入 .pdf / .txt / .md）
├── vector_db/                 # FAISS 备用索引目录（PGVector 模式可忽略）
│
└── web/                       # ===== Vue 3 前端 =====
    ├── package.json
    ├── vite.config.ts         # Vite 配置（/api 代理到后端 8000）
    ├── index.html
    └── src/
        ├── main.ts            # 应用入口，注册 Pinia / Router / ElementPlus
        ├── App.vue            # 根组件
        ├── api/
        │   ├── http.ts        # Axios 实例（自动注入 Bearer Token）
        │   ├── chat.ts        # 聊天、索引、SSE 流式 API
        │   └── index.ts
        ├── stores/
        │   └── auth.ts        # Pinia：JWT 状态管理
        ├── router/
        │   └── index.ts       # 路由守卫（未登录跳转 /login）
        ├── types/
        │   └── chat.ts        # TypeScript 类型定义
        ├── styles/
        │   └── main.css       # 全局样式
        └── views/
            ├── LoginView.vue  # 登录 / 注册页
            ├── ChatView.vue   # 主聊天页面（会话列表 + 对话区 + Markdown 渲染）
            └── MainLayout.vue # 整体布局容器
```
│   │   ├── __init__.py
│   │   ├── embedding.py       # Embedding 模型单例
│   │   ├── loader.py          # 文档加载 & 文本切分
│   │   ├── rag_chain.py       # ConversationalRetrievalChain 构建
│   │   └── vector_store.py    # FAISS 索引管理 (加载/创建/检索)
│   │
│   ├── models/
│   │   ├── __init__.py
│   │   └── schema.py          # Pydantic 请求/响应模型
│   │
│   └── utils/
│       ├── __init__.py
│       └── logger.py          # 统一日志格式
│
├── knowledge/                 # 知识库文档目录 (放入 .pdf/.txt/.md)
├── vector_db/                 # FAISS 索引持久化目录
│
└── web/                       # ===== Vue 3 前端 =====
    ├── package.json
    ├── vite.config.ts         # Vite 配置 (代理 /api → 后端)
    ├── index.html
    └── src/
        ├── main.ts            # 应用入口
        ├── App.vue            # 根组件
        ├── api/
        │   └── chat.ts        # API 调用封装
        ├── types/
        │   └── chat.ts        # TypeScript 类型定义
        ├── styles/
        │   └── main.css       # 全局样式
        └── views/
            └── ChatView.vue   # 主聊天页面
```

---

## 快速开始

### 前置条件

- Python 3.11+
- Node.js 18+
- PostgreSQL 15+（需启用 pgvector 扩展）
- 阿里云通义 API Key（或兼容 OpenAI 接口的其他服务）

### 1. 配置环境变量

```bash
cp app/.env.example app/.env   # 如无模板，直接编辑 app/.env
```

编辑 `app/.env`，填入以下关键配置：

```dotenv
# LLM（阿里云通义）
OPENAI_API_KEY=sk-your-dashscope-key
LLM_MODEL=qwen-plus
LLM_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1

# Embedding
EMBEDDING_MODEL=text-embedding-v4
EMBEDDING_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
EMBEDDING_DIMENSIONS=1024

# PostgreSQL（含 pgvector）
PG_CONNECTION=postgresql+psycopg://postgres:password@localhost:5432/langchain_rag
PG_COLLECTION_NAME=langchain_docs

# JWT
JWT_SECRET_KEY=change-me-in-production
```

### 2. 初始化数据库

```sql
-- 在 PostgreSQL 中执行
CREATE DATABASE langchain_rag;
\c langchain_rag
CREATE EXTENSION IF NOT EXISTS vector;
```

### 3. 后端启动

```bash
# 进入项目根目录
cd langchain-demo

# 创建虚拟环境（推荐）
uv venv xxx
.venv\Scripts\activate      # Windows
# source .venv/bin/activate  # Linux/macOS

# 安装依赖
pip install -r requirements.txt

# 启动后端（端口 8000，热重载）
python run_server.py
```

> 首次启动时 FastAPI lifespan 会自动创建所有数据库表及向量表，无需手动执行 migration。

### 4. 前端启动

```bash
cd web
npm install
npm run dev     # 开发服务器，端口 3000，/api 自动代理到后端
```

### 5. 使用流程

1. 访问 **http://localhost:3000**，注册账号并登录
2. 将文档（`.pdf` / `.txt` / `.md`）放入 `knowledge/` 目录
3. 调用 `POST /api/v1/chat/index` 或在前端触发**构建索引**
4. 新建对话，开始向 Agent 提问——Agent 将自动决策使用 RAG 检索、联网搜索或计算器

---

## 环境变量配置

所有配置项均可通过 `app/.env` 或系统环境变量覆盖：

| 环境变量 | 默认值 | 说明 |
|----------|--------|------|
| `OPENAI_API_KEY` | — | 阿里云 DashScope / DeepSeek API Key（必填） |
| `LLM_MODEL` | `deepseek-chat` | LLM 模型名称 |
| `LLM_BASE_URL` | `https://api.deepseek.com/v1` | LLM API Base URL |
| `LLM_TEMPERATURE` | `0.7` | 生成温度 |
| `EMBEDDING_MODEL` | `deepseek-embedding` | Embedding 模型名称 |
| `EMBEDDING_BASE_URL` | `https://api.deepseek.com/v1` | Embedding API Base URL |
| `EMBEDDING_DIMENSIONS` | `1024` | 向量维度（需与模型一致） |
| `PG_CONNECTION` | — | PostgreSQL 连接串（必填） |
| `PG_COLLECTION_NAME` | `langchain_docs` | pgvector 向量表名 |
| `KNOWLEDGE_DIR` | `./knowledge` | 知识库文档目录 |
| `VECTOR_DB_DIR` | `./vector_db` | FAISS 备用索引目录 |
| `CHUNK_SIZE` | `500` | 文档切分块大小（字符数） |
| `CHUNK_OVERLAP` | `50` | 切分重叠字符数 |
| `TOP_K` | `4` | RAG 检索返回文档数 |
| `JWT_SECRET_KEY` | `change-me-in-production` | JWT 签名密钥（生产环境必须修改） |
| `JWT_ALGORITHM` | `HS256` | JWT 算法 |
| `JWT_EXPIRE_MINUTES` | `1440` | Token 有效期（分钟） |

---

## API 接口文档

服务启动后可访问 Swagger UI：**http://localhost:8000/docs**

### Auth

| 方法 | 路径 | 说明 |
|------|------|------|
| `POST` | `/api/v1/auth/register` | 注册账号，返回 JWT Token |
| `POST` | `/api/v1/auth/login` | 登录，返回 JWT Token |

**注册/登录请求体：**
```json
{ "username": "alice", "password": "secret123" }
```

**响应：**
```json
{ "access_token": "eyJ...", "token_type": "bearer", "username": "alice" }
```

---

### Conversations（需 Bearer Token）

| 方法 | 路径 | 说明 |
|------|------|------|
| `POST` | `/api/v1/conversations` | 新建会话 |
| `GET` | `/api/v1/conversations` | 获取当前用户所有会话列表 |
| `GET` | `/api/v1/conversations/{id}/messages` | 获取会话消息历史 |
| `DELETE` | `/api/v1/conversations/{id}` | 删除会话（及所有消息） |

---

### Chat（需 Bearer Token）

| 方法 | 路径 | 说明 |
|------|------|------|
| `POST` | `/api/v1/chat/send` | 发送消息，同步返回 AI 回答 |
| `POST` | `/api/v1/chat/stream` | 发送消息，SSE 流式返回 AI 回答 |
| `POST` | `/api/v1/chat/index` | 构建/重建向量索引 |
| `POST` | `/api/v1/chat/upload` | 上传文档并写入向量库 |

**发送消息请求体：**
```json
{
  "question": "LangGraph 是什么？",
  "conversation_id": "uuid-xxx"
}
```

**同步响应：**
```json
{
  "answer": "LangGraph 是 LangChain 的图式 Agent 框架...",
  "sources": [],
  "conversation_id": "uuid-xxx",
  "message_id": "uuid-yyy"
}
```

---

### 系统

| 方法 | 路径 | 说明 |
|------|------|------|
| `GET` | `/health` | 健康检查，返回 `{"status": "ok"}` |

---

## 前端说明

前端为完整的单页聊天应用，核心功能：

- **认证流程** — 登录 / 注册，Token 自动注入所有 API 请求
- **会话管理** — 左侧边栏列出所有会话，支持新建 / 切换 / 删除
- **消息持久化** — 切换会话时自动加载历史消息
- **多轮对话** — 通过 `conversation_id` 绑定，Agent 通过 LangGraph checkpointer 自动维护上下文
- **流式输出** — 支持 SSE 模式，逐 token 渲染 AI 回答
- **Markdown 渲染** — 代码块、列表、表格等格式化展示
- **知识库索引** — 可触发文档向量化入库

Vite 开发模式下 `/api` 和 `/health` 请求自动代理到 `http://localhost:8000`。

---

---

## 工作流程

### Agent 问答流程（主流程）

```
用户发送消息（POST /api/v1/chat/send 或 /stream）
    │
    ▼
JWT 鉴权 → 验证 conversation_id 归属
    │
    ▼
LangGraph ReAct Agent（thread_id = conversation_id）
    │
    ├── LLM 决策：选择调用哪个工具
    │   ├── RAG Retriever → PGVector 向量检索 → 返回相关文档
    │   ├── DuckDuckGo Search → 联网搜索实时信息
    │   └── Math Calculator → 安全数学表达式求值
    │
    ├── 工具执行结果回传 LLM
    │
    └── LLM 生成最终回答
            │
            ▼
    AsyncPostgresSaver 持久化对话轮次（LangGraph checkpointer）
            │
            ▼
    Message ORM 持久化消息到业务表
            │
            ▼
    返回 answer + message_id
```

### 索引构建流程

```
POST /api/v1/chat/index
    │
    ├── 1. DirectoryLoader 扫描 knowledge/ 目录
    │      支持: .pdf（PyPDF）、.txt（TextLoader）、.md（Markdown）
    │
    ├── 2. RecursiveCharacterTextSplitter 切分文档
    │      chunk_size=500, overlap=50
    │
    ├── 3. text-embedding-v4 向量化所有文档块（1024 维）
    │
    └── 4. PGVectorStore 批量写入 PostgreSQL（langchain_docs 表）
```

---

## 注意事项

1. **数据库** — 必须预先创建数据库并启用 `pgvector` 扩展，FastAPI 启动时自动建表
2. **首次使用** — 需要先构建索引，否则 RAG Retriever 工具返回空结果
3. **JWT 密钥** — 生产环境务必修改 `JWT_SECRET_KEY`，使用随机长字符串
4. **API Key 安全** — 勿将真实 API Key 提交到版本库，使用 `.env` 文件（已加入 `.gitignore`）
5. **Windows 兼容** — `run_server.py` 已自动设置 `WindowsSelectorEventLoopPolicy`，psycopg3 异步模式在 Windows 下正常运行
6. **Docker 部署** — 参见 [DOCKER_DEPLOY.md](DOCKER_DEPLOY.md)
