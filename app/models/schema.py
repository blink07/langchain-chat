from pydantic import BaseModel, Field
from typing import Optional


class ChatRequest(BaseModel):
    question: str = Field(..., description="用户问题", min_length=1)
    session_id: Optional[str] = Field(None, description="会话ID，用于多轮对话")


class SourceDocument(BaseModel):
    content: str = Field(..., description="文档片段内容")
    source: Optional[str] = Field(None, description="来源文件")
    page: Optional[int] = Field(None, description="页码")


class ChatResponse(BaseModel):
    answer: str = Field(..., description="模型回答")
    sources: list[SourceDocument] = Field(default_factory=list, description="参考文档片段")
    session_id: Optional[str] = Field(None, description="会话ID")


class IndexRequest(BaseModel):
    docs_dir: Optional[str] = Field(None, description="文档目录，默认使用配置中的路径")


class IndexResponse(BaseModel):
    status: str
    indexed_count: int = Field(..., description="已索引的文档块数量")


class UploadResponse(BaseModel):
    status: str
    filenames: list[str] = Field(..., description="已上传的文件名列表")
    indexed_count: int = Field(..., description="本次新增的文档块数量")
