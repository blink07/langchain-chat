from pathlib import Path
from typing import List

from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_community.document_loaders import (
    DirectoryLoader,
    PyPDFLoader,
    TextLoader,
    UnstructuredMarkdownLoader,
)

from app.config import CHUNK_OVERLAP, CHUNK_SIZE, KNOWLEDGE_DIR
from app.utils.logger import get_logger

logger = get_logger(__name__)

LOADER_MAP = {
    "**/*.pdf": PyPDFLoader,
    "**/*.txt": TextLoader,
    "**/*.md": UnstructuredMarkdownLoader,
}


def load_documents(docs_dir: Path = KNOWLEDGE_DIR) -> List[Document]:
    if not docs_dir.exists():
        logger.warning(f"文档目录不存在: {docs_dir}")
        return []

    docs: List[Document] = []
    for glob_pattern, loader_cls in LOADER_MAP.items():
        try:
            loader = DirectoryLoader(
                str(docs_dir),
                glob=glob_pattern,
                loader_cls=loader_cls,
                silent_errors=True,
            )
            loaded = loader.load()
            if loaded:
                docs.extend(loaded)
                logger.info(f"加载 {glob_pattern}: {len(loaded)} 个文档")
        except Exception as e:
            logger.error(f"加载 {glob_pattern} 失败: {e}")

    logger.info(f"共加载文档: {len(docs)}")
    return docs


def load_file(file_path: Path) -> List[Document]:
    """加载单个文件，根据扩展名选择对应 Loader"""
    suffix = file_path.suffix.lower()
    loader_cls = {
        ".pdf": PyPDFLoader,
        ".txt": TextLoader,
        ".md": UnstructuredMarkdownLoader,
    }.get(suffix)
    if loader_cls is None:
        raise ValueError(f"不支持的文件类型: {suffix}，仅支持 .pdf / .txt / .md")
    docs = loader_cls(str(file_path)).load()
    logger.info(f"加载文件 {file_path.name}: {len(docs)} 个文档")
    return docs


def split_documents(docs: List[Document]) -> List[Document]:
    if not docs:
        return []
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=CHUNK_SIZE,
        chunk_overlap=CHUNK_OVERLAP,
        separators=["\n\n", "\n", "。", "！", "？", ".", "!", "?", " ", ""],
    )
    chunks = splitter.split_documents(docs)
    logger.info(f"文档切分完成: {len(docs)} 篇 -> {len(chunks)} 个块")
    return chunks
