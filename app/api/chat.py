import uuid
from pathlib import Path

from fastapi import APIRouter, HTTPException, UploadFile, File

from app.config import KNOWLEDGE_DIR
from app.core import vector_store as vs
from app.core.loader import load_documents, load_file, split_documents
from app.core.agent_chain import agent_ask, reset_agent
from app.core.rag_chain import ask, reset_chain
from app.models.schema import (
    ChatRequest,
    ChatResponse,
    IndexRequest,
    IndexResponse,
    SourceDocument,
    UploadResponse,
)
from app.utils.logger import get_logger

router = APIRouter(prefix="/chat", tags=["Chat"])
logger = get_logger(__name__)


@router.post("/ask", response_model=ChatResponse, summary="RAG 问答")
async def chat_ask(req: ChatRequest):
    if not vs.is_index_ready():
        raise HTTPException(status_code=400, detail="索引未建立，请先调用 POST /api/v1/chat/index")

    session_id = req.session_id or str(uuid.uuid4())
    try:
        result = ask(req.question, session_id=session_id)
    except Exception as e:
        logger.error(f"RAG 问答异常: {e}")
        raise HTTPException(status_code=500, detail="服务内部错误")

    sources = [
        SourceDocument(
            content=doc.page_content,
            source=doc.metadata.get("source"),
            page=doc.metadata.get("page"),
        )
        for doc in result.get("source_documents", [])
    ]

    return ChatResponse(answer=result["answer"], sources=sources, session_id=session_id)


@router.post("/index", response_model=IndexResponse, summary="构建/重建向量索引")
async def build_index(req: IndexRequest = IndexRequest()):
    docs_dir = Path(req.docs_dir) if req.docs_dir else KNOWLEDGE_DIR
    try:
        docs = load_documents(docs_dir)
        if not docs:
            raise HTTPException(
                status_code=400,
                detail=f"未在 {docs_dir} 找到任何文档，支持 .pdf/.txt/.md 格式",
            )
        chunks = split_documents(docs)
        vs.load_or_create(chunks)
        # 索引更新后重置两个单例，确保下次查询使用最新向量库
        reset_agent()
        reset_chain()
        return IndexResponse(status="ok", indexed_count=len(chunks))
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"索引构建异常: {e}")
        raise HTTPException(status_code=500, detail=str(e))


ALLOWED_SUFFIXES = {".pdf", ".txt", ".md"}


@router.post("/upload", response_model=UploadResponse, summary="上传文件并增量建索引")
async def upload_and_index(files: list[UploadFile] = File(...)):
    """上传文件（支持 .pdf/.txt/.md），立即解析并增量追加到现有向量索引。"""
    saved_paths: list[Path] = []
    filenames: list[str] = []

    for file in files:
        suffix = Path(file.filename or "").suffix.lower()
        if suffix not in ALLOWED_SUFFIXES:
            raise HTTPException(
                status_code=400,
                detail=f"文件 {file.filename} 类型不支持，仅接受 .pdf / .txt / .md",
            )
        dest = KNOWLEDGE_DIR / file.filename
        dest.write_bytes(await file.read())
        saved_paths.append(dest)
        filenames.append(file.filename)
        logger.info(f"文件已保存: {dest}")

    try:
        all_chunks = []
        for path in saved_paths:
            docs = load_file(path)
            all_chunks.extend(split_documents(docs))

        if not all_chunks:
            raise HTTPException(status_code=400, detail="文件解析后未得到任何内容")

        vs.add_documents(all_chunks)
        # 增量索引后同样重置单例
        reset_agent()
        reset_chain()
        return UploadResponse(status="ok", filenames=filenames, indexed_count=len(all_chunks))
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"文件索引异常: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# ─────────────────────────────────────────────────────────────
# Agent 端点（ReAct 模式）
# ─────────────────────────────────────────────────────────────

@router.post("/agent/ask", response_model=ChatResponse, summary="Agent 智能问答")
async def agent_chat_ask(req: ChatRequest):
    """
    使用 ReAct Agent 回答问题。

    与 /ask（RAG）的区别：Agent 可自主决定调用知识库、网络搜索或计算器，
    并可多轮调用工具直到得出最终答案，无需提前建立索引也可使用（退化为仅网络搜索）。
    """
    session_id = req.session_id or str(uuid.uuid4())
    # try:
    result = agent_ask(req.question, session_id=session_id)
    # except Exception as e:
    #     logger.error(f"Agent 问答异常: {e}")
    #     raise HTTPException(status_code=500, detail="Agent 执行失败")

    return ChatResponse(answer=result["answer"], sources=[], session_id=session_id)


@router.post("/agent/reset", summary="重置 Agent（重建索引后调用）")
async def reset_agent_endpoint():
    """
    重置 Agent 单例，使其在下次调用时重新加载最新的知识库索引。
    通常在执行 POST /index 之后调用。
    """
    reset_agent()
    return {"message": "Agent 已重置，下次调用将重新加载知识库"}

