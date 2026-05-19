from typing import Dict

from langchain_community.chat_message_histories import ChatMessageHistory
from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
from langchain_core.runnables import RunnableLambda, RunnablePassthrough
from langchain_core.runnables.history import RunnableWithMessageHistory
from langchain_openai import ChatOpenAI

from app.config import LLM_BASE_URL, LLM_MODEL, LLM_TEMPERATURE, OPENAI_API_KEY, TOP_K
from app.core.vector_store import load_or_create
from app.utils.logger import get_logger

logger = get_logger(__name__)

# 每个 session 独立的对话历史（替代 ConversationBufferMemory）
_session_histories: Dict[str, ChatMessageHistory] = {}
# 链全局单例（向量库/LLM 不变时复用）
_chain_with_history = None

# ─────────────────────────────────────────────────────────────
# Prompt 模板
# ─────────────────────────────────────────────────────────────

# ① 将问题改写为不依赖历史的独立问题
_CONTEXTUALIZE_PROMPT = ChatPromptTemplate.from_messages([
    (
        "system",
        "给定对话历史和最新的用户问题，将问题改写为不依赖历史的独立问题。"
        "如果问题已经是独立的，直接返回原问题，不要回答它。",
    ),
    MessagesPlaceholder("chat_history"),
    ("human", "{input}"),
])

# ② 基于检索结果回答
_QA_PROMPT = ChatPromptTemplate.from_messages([
    (
        "system",
        "你是专业的问答助手，根据以下检索到的上下文回答问题。"
        "如果上下文中没有相关信息，请如实说明，不要编造答案。\n\n"
        "上下文：\n{context}",
    ),
    MessagesPlaceholder("chat_history"),
    ("human", "{input}"),
])


def _build_llm() -> ChatOpenAI:
    return ChatOpenAI(
        model=LLM_MODEL,
        temperature=LLM_TEMPERATURE,
        openai_api_key=OPENAI_API_KEY,
        openai_api_base=LLM_BASE_URL,
    )


def _build_chain() -> RunnableWithMessageHistory:
    """构建 LCEL RAG 管道并包装历史记录。"""
    llm = _build_llm()
    retriever = load_or_create().as_retriever(search_kwargs={"k": TOP_K})

    # 有历史时先改写问题，再检索
    contextualize_chain = _CONTEXTUALIZE_PROMPT | llm | StrOutputParser()

    def _contextualize(inputs: dict) -> str:
        if inputs.get("chat_history"):
            return contextualize_chain.invoke(inputs)
        return inputs["input"]

    def _format_docs(docs: list) -> str:
        return "\n\n".join(doc.page_content for doc in docs)

    # LCEL 管道：改写问题 → 检索 → 拼上下文 → 生成回答
    chain = (
        RunnablePassthrough.assign(
            context=(
                RunnableLambda(_contextualize)
                | retriever
                | _format_docs
            )
        )
        | _QA_PROMPT
        | llm
        | StrOutputParser()
    )

    return RunnableWithMessageHistory(
        chain,
        _get_session_history,
        input_messages_key="input",
        history_messages_key="chat_history",
    )


def _get_session_history(session_id: str) -> ChatMessageHistory:
    if session_id not in _session_histories:
        _session_histories[session_id] = ChatMessageHistory()
    return _session_histories[session_id]


def _get_chain() -> RunnableWithMessageHistory:
    global _chain_with_history
    if _chain_with_history is None:
        logger.info("初始化 RAG Chain（LCEL）")
        _chain_with_history = _build_chain()
    return _chain_with_history


def reset_chain() -> None:
    """重置 RAG Chain 单例，索引更新后调用使其重新加载最新向量库。"""
    global _chain_with_history
    _chain_with_history = None
    logger.info("RAG Chain 已重置，下次调用将重新加载向量库")


def ask(question: str, session_id: str = "default") -> dict:
    chain = _get_chain()
    logger.info(f"[{session_id}] 提问: {question}")
    answer = chain.invoke(
        {"input": question},
        config={"configurable": {"session_id": session_id}},
    )
    logger.info(f"[{session_id}] 回答长度: {len(answer)}")
    # source_documents 在 LCEL 管道内部消耗，此处保持接口兼容返回空列表
    return {"answer": answer, "source_documents": []}
