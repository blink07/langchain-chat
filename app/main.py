from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.auth import router as auth_router
from app.api.chat_v2 import router as chat_router
from app.api.conversations import router as conv_router
from app.core import vector_store as vs
from app.core.agent_chain import init_checkpointer, close_checkpointer
from app.models.database import init_db
from app.utils.logger import get_logger

logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # 1. 初始化数据库表
    await init_db()
    logger.info("数据库表初始化完成")
    # 2. 初始化 AsyncPostgresSaver（对话历史持久化）
    await init_checkpointer()
    # 3. 连接 PGVector 向量库
    try:
        vs.load_or_create()
        logger.info("PGVector 连接成功")
    except Exception as e:
        logger.warning(f"PGVector 连接失败，请检查数据库配置: {e}")
    yield
    # 关闭时释放 AsyncPostgresSaver 连接
    await close_checkpointer()


app = FastAPI(
    title="RAG 问答服务",
    description="基于 LangChain + PGVector + 阿里云通义 的文档问答 API",
    version="3.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router, prefix="/api/v1")
app.include_router(conv_router, prefix="/api/v1")
app.include_router(chat_router, prefix="/api/v1")


@app.get("/health")
async def health():
    return {"status": "ok"}