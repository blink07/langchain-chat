"""Auth API — register & login (class-based views)."""
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import create_access_token, hash_password, verify_password
from app.models.database import get_db
from app.models.orm import User

router = APIRouter(prefix="/auth", tags=["Auth"])


class RegisterRequest(BaseModel):
    username: str = Field(..., min_length=2, max_length=64)
    password: str = Field(..., min_length=6, max_length=128)


class LoginRequest(BaseModel):
    username: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    username: str


class AuthView:
    """Class-based view for authentication endpoints."""

    @staticmethod
    @router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
    async def register(req: RegisterRequest, db: AsyncSession = Depends(get_db)):
        # Check if username exists
        result = await db.execute(select(User).where(User.username == req.username))
        if result.scalar_one_or_none():
            raise HTTPException(status_code=400, detail="用户名已存在")

        user = User(username=req.username, hashed_password=hash_password(req.password))
        db.add(user)
        await db.commit()
        await db.refresh(user)

        token = create_access_token(user.id, user.username)
        return TokenResponse(access_token=token, username=user.username)

    @staticmethod
    @router.post("/login", response_model=TokenResponse)
    async def login(req: LoginRequest, db: AsyncSession = Depends(get_db)):
        result = await db.execute(select(User).where(User.username == req.username))
        user = result.scalar_one_or_none()
        if not user or not verify_password(req.password, user.hashed_password):
            raise HTTPException(status_code=401, detail="用户名或密码错误")

        token = create_access_token(user.id, user.username)
        return TokenResponse(access_token=token, username=user.username)
