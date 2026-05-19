import os
from pathlib import Path

import dotenv

# 项目根目录（langchain-demo/）
BASE_DIR: Path = Path(__file__).resolve().parent.parent

dotenv.load_dotenv(BASE_DIR / "app" /".env")

# ───── LLM ─────
print(f"LLM config,OPENAI_API_KEY: {os.getenv('OPENAI_API_KEY')}")
OPENAI_API_KEY: str = os.getenv("OPENAI_API_KEY")
LLM_MODEL: str = os.getenv("LLM_MODEL", "deepseek-chat")
LLM_BASE_URL: str = os.getenv("LLM_BASE_URL", "https://api.deepseek.com/v1")
LLM_TEMPERATURE: float = float(os.getenv("LLM_TEMPERATURE", "0.5"))
print(f"LLM config, model: {LLM_MODEL}, base_url: {LLM_BASE_URL}, temperature: {LLM_TEMPERATURE}")

# ───── Embedding ─────
EMBEDDING_MODEL: str = os.getenv("EMBEDDING_MODEL", "deepseek-embedding")
EMBEDDING_BASE_URL: str = os.getenv("EMBEDDING_BASE_URL", "https://api.deepseek.com/v1")
EMBEDDING_DIMENSIONS: int = int(os.getenv("EMBEDDING_DIMENSIONS", "1024"))

# ───── 文档与索引路径 ─────
KNOWLEDGE_DIR: Path = Path(os.getenv("KNOWLEDGE_DIR", str(BASE_DIR / "knowledge")))
VECTOR_DB_DIR: Path = Path(os.getenv("VECTOR_DB_DIR", str(BASE_DIR / "vector_db")))

# ───── 文档切分 ─────
CHUNK_SIZE: int = int(os.getenv("CHUNK_SIZE", "500"))
CHUNK_OVERLAP: int = int(os.getenv("CHUNK_OVERLAP", "50"))

# ───── RAG 检索 ─────
TOP_K: int = int(os.getenv("TOP_K", "4"))

# ───── PostgreSQL / pgvector ─────
PG_CONNECTION: str = os.getenv("PG_CONNECTION")
PG_COLLECTION_NAME: str = os.getenv("PG_COLLECTION_NAME", "langchain_docs")

# ───── JWT Auth ─────
JWT_SECRET_KEY: str = os.getenv("JWT_SECRET_KEY", "change-me-in-production")
JWT_ALGORITHM: str = os.getenv("JWT_ALGORITHM", "HS256")
JWT_EXPIRE_MINUTES: int = int(os.getenv("JWT_EXPIRE_MINUTES", "1440"))

# 确保目录存在
KNOWLEDGE_DIR.mkdir(parents=True, exist_ok=True)
VECTOR_DB_DIR.mkdir(parents=True, exist_ok=True)
