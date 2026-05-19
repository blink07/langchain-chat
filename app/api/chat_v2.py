"""Chat API — class-based views with conversation persistence."""
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import KNOWLEDGE_DIR, TOP_K
from app.core import vector_store as vs
from app.core.auth import get_current_user
from app.core.loader import load_documents, load_file, split_documents
from app.core.agent_chain import agent_ask, agent_ask_stream, reset_agent
from app.core.rag_chain import ask, reset_chain
from app.models.database import get_db, AsyncSessionLocal
from app.models.orm import Conversation, Message, User
from app.models.schema import IndexRequest, IndexResponse, SourceDocument, UploadResponse
from app.utils.logger import get_logger

router = APIRouter(prefix="/chat", tags=["Chat"])
logger = get_logger(__name__)


# ─── Schemas ───

class ChatRequest(BaseModel):
    question: str = Field(..., min_length=1)
    conversation_id: str = Field(..., description="会话ID")


class ChatResponse(BaseModel):
    answer: str
    sources: list[SourceDocument] = []
    conversation_id: str
    message_id: str


# ─── Class-based views ───

class ChatView:
    """发送消息（带会话持久化）。"""

    @staticmethod
    @router.post("/send", response_model=ChatResponse)
    async def send_message(
        req: ChatRequest,
        user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ):
        """发送消息到指定会话，返回 AI 回答并持久化到数据库。"""
        # 验证会话归属
        conv = await _get_user_conversation(db, user.id, req.conversation_id)

        # 保存用户消息
        user_msg = Message(
            conversation_id=conv.id,
            role="user",
            content=req.question,
        )
        db.add(user_msg)
        await db.flush()  # 确保 user_msg 写入，获取 id

        # session_id = conversation_id，LangGraph 通过 thread_id 自动维护上下文
        session_id = str(conv.id)

        # 调用 Agent
        try:
            result = agent_ask(req.question, session_id=session_id)
        except Exception as e:
            logger.error(f"Agent 问答异常: {e}")
            raise HTTPException(status_code=500, detail="AI 服务异常")

        answer = result["answer"]

        # 保存 AI 回复
        ai_msg = Message(
            conversation_id=conv.id,
            role="assistant",
            content=answer,
        )
        db.add(ai_msg)

        # 更新会话时间 & 自动生成标题（首次消息时）
        conv.updated_at = datetime.now(timezone.utc)
        if conv.title == "新对话":
            conv.title = req.question[:50]

        await db.commit()
        await db.refresh(ai_msg)

        sources = [
            SourceDocument(
                content=doc.page_content,
                source=doc.metadata.get("source"),
                page=doc.metadata.get("page"),
            )
            for doc in result.get("source_documents", [])
        ]

        return ChatResponse(
            answer=answer,
            sources=sources,
            conversation_id=str(conv.id),
            message_id=str(ai_msg.id),
        )


class ChatStreamView:
    """发送消息（SSE 流式输出）。"""

    @staticmethod
    @router.post("/send/stream")
    async def send_message_stream(
        req: ChatRequest,
        user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ):
        """发送消息并以 SSE 流式返回 AI 回答，逐 token 推送。"""
        # 验证会话归属（在 dependency scope 内完成）
        conv = await _get_user_conversation(db, user.id, req.conversation_id)
        conv_id = conv.id
        conv_title = conv.title
        question = req.question
        session_id = str(conv_id)

        async def event_generator():
            full_answer = ""
            try:
                async for token in agent_ask_stream(question, session_id=session_id):
                    full_answer += token
                    yield f"data: {json.dumps({'token': token}, ensure_ascii=False)}\n\n"

                # 流结束后，在同一个事务中保存用户消息 + AI 回复
                async with AsyncSessionLocal() as session:
                    user_msg = Message(
                        conversation_id=conv_id,
                        role="user",
                        content=question,
                    )
                    ai_msg = Message(
                        conversation_id=conv_id,
                        role="assistant",
                        content=full_answer,
                    )
                    session.add(user_msg)
                    session.add(ai_msg)
                    # 更新会话时间和标题
                    from sqlalchemy import update
                    values = {"updated_at": datetime.now(timezone.utc)}
                    if conv_title == "新对话":
                        values["title"] = question[:50]
                    stmt = update(Conversation).where(Conversation.id == conv_id).values(**values)
                    await session.execute(stmt)
                    await session.commit()
                    await session.refresh(ai_msg)
                    yield f"data: {json.dumps({'done': True, 'message_id': str(ai_msg.id)}, ensure_ascii=False)}\n\n"
            except Exception as e:
                logger.error(f"流式问答异常: {type(e).__name__}: {e}", exc_info=True)
                yield f"data: {json.dumps({'error': str(e) or type(e).__name__}, ensure_ascii=False)}\n\n"

        return StreamingResponse(
            event_generator(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )


class IndexView:
    """索引管理。"""

    @staticmethod
    @router.post("/index", response_model=IndexResponse)
    async def build_index(
        req: IndexRequest = IndexRequest(),
        user: User = Depends(get_current_user),
    ):
        """构建/重建向量索引。"""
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
            reset_agent()
            reset_chain()
            return IndexResponse(status="ok", indexed_count=len(chunks))
        except HTTPException:
            raise
        except Exception as e:
            logger.error(f"索引构建异常: {e}")
            raise HTTPException(status_code=500, detail=str(e))


ALLOWED_SUFFIXES = {".pdf", ".txt", ".md"}


class UploadView:
    """文件上传增量索引。"""

    @staticmethod
    @router.post("/upload", response_model=UploadResponse)
    async def upload_and_index(
        files: list[UploadFile] = File(...),
        user: User = Depends(get_current_user),
    ):
        """上传文件并增量追加到向量索引。"""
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
            reset_agent()
            reset_chain()
            return UploadResponse(status="ok", filenames=filenames, indexed_count=len(all_chunks))
        except HTTPException:
            raise
        except Exception as e:
            logger.error(f"文件索引异常: {e}")
            raise HTTPException(status_code=500, detail=str(e))


# ─── Helpers ───

async def _get_user_conversation(db: AsyncSession, user_id, conversation_id: str) -> Conversation:
    try:
        cid = uuid.UUID(conversation_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="无效的会话ID")

    result = await db.execute(
        select(Conversation).where(Conversation.id == cid, Conversation.user_id == user_id)
    )
    conv = result.scalar_one_or_none()
    if conv is None:
        raise HTTPException(status_code=404, detail="会话不存在")
    return conv
