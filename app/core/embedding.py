from functools import lru_cache

from langchain_openai import OpenAIEmbeddings
from openai import OpenAI

from app.config import EMBEDDING_BASE_URL, EMBEDDING_MODEL, OPENAI_API_KEY
from app.utils.logger import get_logger

logger = get_logger(__name__)


@lru_cache(maxsize=1)
def get_embeddings() -> OpenAIEmbeddings:
    logger.info(f"初始化 Embedding 模型: {EMBEDDING_MODEL}")
    return OpenAIEmbeddings(
        model=EMBEDDING_MODEL,
        openai_api_key=OPENAI_API_KEY,
        openai_api_base=EMBEDDING_BASE_URL,
        check_embedding_ctx_length=False,
        chunk_size=10,
    )