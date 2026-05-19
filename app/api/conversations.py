"""Conversations API — CRUD for conversations and messages (class-based views)."""
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.auth import get_current_user
from app.models.database import get_db
from app.models.orm import Conversation, Message, User

router = APIRouter(prefix="/conversations", tags=["Conversations"])


# ─── Schemas ───

class ConversationOut(BaseModel):
    id: str
    title: str
    created_at: datetime
    updated_at: datetime
    message_count: int = 0

    class Config:
        from_attributes = True


class ConversationCreateRequest(BaseModel):
    title: str = Field(default="新对话", max_length=200)


class MessageOut(BaseModel):
    id: str
    role: str
    content: str
    created_at: datetime

    class Config:
        from_attributes = True


class MessagesResponse(BaseModel):
    conversation_id: str
    title: str
    messages: list[MessageOut]


# ─── Class-based views ───

class ConversationView:
    """CRUD operations for conversations."""

    @staticmethod
    @router.get("", response_model=list[ConversationOut])
    async def list_conversations(
        user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ):
        """列出当前用户的所有会话（按更新时间倒序）。"""
        stmt = (
            select(
                Conversation,
                func.count(Message.id).label("message_count"),
            )
            .outerjoin(Message)
            .where(Conversation.user_id == user.id)
            .group_by(Conversation.id)
            .order_by(Conversation.updated_at.desc())
        )
        rows = (await db.execute(stmt)).all()
        return [
            ConversationOut(
                id=str(conv.id),
                title=conv.title,
                created_at=conv.created_at,
                updated_at=conv.updated_at,
                message_count=count,
            )
            for conv, count in rows
        ]

    @staticmethod
    @router.post("", response_model=ConversationOut, status_code=201)
    async def create_conversation(
        req: ConversationCreateRequest = ConversationCreateRequest(),
        user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ):
        """新建一个会话。"""
        conv = Conversation(user_id=user.id, title=req.title)
        db.add(conv)
        await db.commit()
        await db.refresh(conv)
        return ConversationOut(
            id=str(conv.id),
            title=conv.title,
            created_at=conv.created_at,
            updated_at=conv.updated_at,
            message_count=0,
        )

    @staticmethod
    @router.get("/{conversation_id}", response_model=MessagesResponse)
    async def get_messages(
        conversation_id: str,
        user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ):
        """获取某个会话的所有消息。"""
        conv = await _get_user_conversation(db, user.id, conversation_id)
        stmt = (
            select(Message)
            .where(Message.conversation_id == conv.id)
            .order_by(Message.created_at)
        )
        msgs = (await db.execute(stmt)).scalars().all()
        return MessagesResponse(
            conversation_id=str(conv.id),
            title=conv.title,
            messages=[
                MessageOut(id=str(m.id), role=m.role, content=m.content, created_at=m.created_at)
                for m in msgs
            ],
        )

    @staticmethod
    @router.delete("/{conversation_id}", status_code=204)
    async def delete_conversation(
        conversation_id: str,
        user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ):
        """删除一个会话及其所有消息。"""
        conv = await _get_user_conversation(db, user.id, conversation_id)
        await db.delete(conv)
        await db.commit()


# ─── Helpers ───

async def _get_user_conversation(db: AsyncSession, user_id: uuid.UUID, conversation_id: str) -> Conversation:
    """Fetch a conversation belonging to user, or 404."""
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
