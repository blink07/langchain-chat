from typing import List, Optional

from langchain_core.documents import Document
from langchain_postgres import PGEngine, PGVectorStore
from sqlalchemy import create_engine, text

from app.config import PG_CONNECTION, PG_COLLECTION_NAME, TOP_K, EMBEDDING_DIMENSIONS
from app.core.embedding import get_embeddings
from app.utils.logger import get_logger

logger = get_logger(__name__)

_engine: Optional[PGEngine] = None
_vector_store: Optional[PGVectorStore] = None
_index_has_data: bool = False


def _get_engine() -> PGEngine:
    """获取或创建 PGEngine（懒加载）。"""
    global _engine
    if _engine is None:
        _engine = PGEngine.from_connection_string(
            url=PG_CONNECTION,
            pool_pre_ping=True,   # 用前探活，自动丢弃已断开的僵尸连接
            pool_recycle=1800,    # 30 分钟回收连接，防止 idle-timeout 断联
        )
    return _engine


def _init_table(overwrite: bool = False) -> None:
    """
    创建向量表。
    - overwrite=False（默认）：表已存在则跳过
    - overwrite=True：先删除旧表再重建（全量重建时使用）
    """
    logger.info(f"初始化向量表 '{PG_COLLECTION_NAME}'，向量维度: {EMBEDDING_DIMENSIONS}")
    try:
        _get_engine().init_vectorstore_table(
            table_name=PG_COLLECTION_NAME,
            vector_size=EMBEDDING_DIMENSIONS,
            overwrite_existing=overwrite,
        )
    except Exception as e:
        # langchain_postgres 0.0.x 使用 CREATE TABLE（不含 IF NOT EXISTS）
        # 非覆盖模式下，表已存在时直接跳过即可
        if not overwrite and "already exists" in str(e).lower():
            logger.info(f"向量表 '{PG_COLLECTION_NAME}' 已存在，跳过创建")
        else:
            raise


def _get_or_init_store() -> PGVectorStore:
    """获取或初始化 PGVectorStore（懒加载，自动建表）。"""
    global _vector_store
    if _vector_store is None:
        _init_table(overwrite=False)
        _vector_store = PGVectorStore.create_sync(
            engine=_get_engine(),
            embedding_service=get_embeddings(),
            table_name=PG_COLLECTION_NAME,
        )
    return _vector_store


def _check_table_has_data() -> bool:
    """通过 SQL 检查向量表是否已有数据，不触发 Embedding API。"""
    try:
        sq_engine = create_engine(PG_CONNECTION)
        with sq_engine.connect() as conn:
            row = conn.execute(
                text(f'SELECT 1 FROM "{PG_COLLECTION_NAME}" LIMIT 1')
            ).fetchone()
        return row is not None
    except Exception as e:
        logger.warning(f"检查向量表数据失败（表可能尚未创建）: {e}")
        return False


def get_vector_store() -> Optional[PGVectorStore]:
    return _vector_store


def is_index_ready() -> bool:
    return _index_has_data


def load_or_create(docs: Optional[List[Document]] = None) -> PGVectorStore:
    """
    全量重建索引（传入 docs）或仅连接已有表（不传 docs）。
    全量重建会先删表重建，再写入所有文档。
    """
    global _vector_store, _index_has_data

    if docs:
        logger.info(f"全量重建 PGVectorStore 索引，文档块数量: {len(docs)}")
        _init_table(overwrite=True)  # 删旧表，重新建表
        _vector_store = PGVectorStore.create_sync(
            engine=_get_engine(),
            embedding_service=get_embeddings(),
            table_name=PG_COLLECTION_NAME,
        )
        _vector_store.add_documents(docs)
        _index_has_data = True
        logger.info("PGVectorStore 索引构建完成")
    else:
        # 仅连接：建表（已存在则跳过），检查是否有数据
        _vector_store = _get_or_init_store()
        _index_has_data = _check_table_has_data()
        if _index_has_data:
            logger.info(f"向量表 '{PG_COLLECTION_NAME}' 已有数据，索引就绪")
        else:
            logger.warning(f"向量表 '{PG_COLLECTION_NAME}' 暂无数据，请调用 /index 建立索引")

    return _vector_store


def add_documents(docs: List[Document]) -> int:
    """增量追加文档，不清空已有数据。"""
    global _index_has_data
    store = _get_or_init_store()
    store.add_documents(docs)
    _index_has_data = True
    logger.info(f"新增 {len(docs)} 个文档块到索引")
    return len(docs)


def similarity_search(query: str, k: int = TOP_K) -> List[Document]:
    if not _index_has_data:
        raise RuntimeError("向量库未初始化，请先调用 /index 接口建立索引")
    return _get_or_init_store().similarity_search(query, k=k)
