"""
Agent Chain — 基于 LangGraph ReAct 模式的智能 Agent。

与 RAG Chain 的区别：
- RAG Chain：固定流程，LLM 只负责生成答案
- Agent：LLM 自主决定调用哪些工具、调用几次，直到任务完成
"""
import re
from typing import Optional

import psycopg
from psycopg import AsyncConnection
from langchain_community.tools import DuckDuckGoSearchRun
from langchain_core.messages import HumanMessage
from langchain_core.tools import Tool
from langchain_core.tools.retriever import create_retriever_tool
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.memory import MemorySaver
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
# from langgraph.prebuilt import create_react_agent
from langchain.agents import create_agent

from app.config import LLM_BASE_URL, LLM_MODEL, LLM_TEMPERATURE, OPENAI_API_KEY, TOP_K, PG_CONNECTION
from app.core.vector_store import load_or_create
from app.utils.logger import get_logger

logger = get_logger(__name__)

# checkpointer：启动时由 init_checkpointer() 替换为 AsyncPostgresSaver
# 未初始化前退化为 MemorySaver（开发/测试场景）
_memory: MemorySaver | AsyncPostgresSaver = MemorySaver()
_pg_conn: Optional[AsyncConnection] = None
_agent = None


def _pg_conn_string() -> str:
    """将 SQLAlchemy URL 转换为 psycopg3 原生连接字符串。"""
    return PG_CONNECTION.replace("postgresql+psycopg://", "postgresql://", 1)


async def init_checkpointer() -> None:
    """
    初始化 AsyncPostgresSaver 作为对话历史的持久化 checkpointer。
    在 FastAPI lifespan 启动阶段调用。
    """
    global _memory, _pg_conn, _agent
    try:
        conn = await AsyncConnection.connect(
            _pg_conn_string(), autocommit=True, prepare_threshold=0
        )
        saver = AsyncPostgresSaver(conn)
        await saver.setup()
        _pg_conn = conn
        _memory = saver
        _agent = None  # 重建 agent 使用新 checkpointer
        logger.info("AsyncPostgresSaver 初始化成功，对话历史将持久化到数据库")
    except Exception as e:
        logger.warning(f"AsyncPostgresSaver 初始化失败，退化为 MemorySaver: {e}")


async def close_checkpointer() -> None:
    """在 FastAPI lifespan 关闭阶段调用，释放 psycopg 异步连接。"""
    global _pg_conn
    if _pg_conn and not _pg_conn.closed:
        await _pg_conn.close()
        logger.info("AsyncPostgresSaver 连接已关闭")


def _build_llm() -> ChatOpenAI:
    return ChatOpenAI(
        model=LLM_MODEL,
        temperature=LLM_TEMPERATURE,
        openai_api_key=OPENAI_API_KEY,
        openai_api_base=LLM_BASE_URL,
        streaming=True,
    )


def _safe_eval(expression: str) -> str:
    """安全的数学表达式求值，仅允许数字和基础运算符。"""
    if not re.match(r'^[\d\s\+\-\*\/\(\)\.\%\*]+$', expression.strip()):
        return "错误：只支持基础数学表达式，如 '2**10'、'(3+5)*2'"
    try:
        result = eval(expression, {"__builtins__": {}}, {})  # noqa: S307
        return str(result)
    except Exception as e:
        return f"计算错误: {e}"


# 包装成独立函数，避免 ToolNode 反射 DuckDuckGoSearchRun 内部方法时
# 遇到其模块未导入 uuid 而导致 get_type_hints() 失败
_ddgs = DuckDuckGoSearchRun()


def _web_search(query: str) -> str:
    return _ddgs.run(query)


def _build_tools() -> list:
    """构建 Agent 可用的工具列表。"""
    tools = []

    # 工具 1：知识库检索（复用现有 FAISS 向量库）
    try:
        vector_store = load_or_create()
        retriever = vector_store.as_retriever(search_kwargs={"k": TOP_K})
        tools.append(create_retriever_tool(
            retriever,
            name="knowledge_search",
            description=(
                "搜索本地知识库，用于回答与上传文档相关的问题。"
                "当问题涉及专业文档、内部资料时优先使用此工具。"
                "输入：用户的问题或关键词。"
            ),
        ))
        logger.info("工具已加载: knowledge_search")
    except Exception as e:
        logger.warning(f"知识库工具加载失败（索引未建立？）: {e}")

    # 工具 2：网络搜索
    tools.append(Tool(
        name="web_search",
        func=_web_search,
        description=(
            "使用 DuckDuckGo 搜索互联网上的实时信息。"
            "当问题涉及最新新闻、时事、或知识库中没有的内容时使用。"
            "输入：搜索关键词。"
        ),
    ))
    logger.info("工具已加载: web_search")

    # 工具 3：数学计算
    tools.append(Tool(
        name="calculator",
        func=_safe_eval,
        description=(
            "执行数学计算，支持加减乘除、幂运算等。"
            "输入：合法的数学表达式，如 '2**10'、'(3+5)*2'。"
        ),
    ))
    logger.info("工具已加载: calculator")

    return tools


def _get_agent():
    """获取或创建 LangGraph Agent（全局单例）。"""
    global _agent
    if _agent is None:
        logger.info("初始化 LangGraph Agent ...")
        tools = _build_tools()
        _agent = create_agent(
            model=_build_llm(),
            tools=tools,
            system_prompt=(
                "你是一个智能助手，可以使用知识库、网络搜索和计算器来回答问题。\n"
                "优先使用知识库查询专业文档，知识库没有时使用网络搜索，"
                "数学计算问题使用计算器。"
            ),
            checkpointer=_memory,
        )
        logger.info(f"Agent 初始化完成，已加载工具: {[t.name for t in tools]}")
    return _agent


def agent_ask(question: str, session_id: str = "default") -> dict:
    """
    使用 LangGraph ReAct Agent 回答问题（非流式）。

    历史记录通过 thread_id=session_id 自动管理，无需外部维护。
    返回格式与 ask() 保持兼容。
    """
    agent = _get_agent()
    logger.info(f"[Agent][{session_id}] 提问: {question}")

    result = agent.invoke(
        {"messages": [HumanMessage(content=question)]},
        config={"configurable": {"thread_id": session_id}},
    )

    # LangGraph 返回消息列表，最后一条是 AI 的最终回答
    answer = result["messages"][-1].content
    logger.info(f"[Agent][{session_id}] 回答长度: {len(answer)}")
    return {"answer": answer, "source_documents": []}


async def agent_ask_stream(question: str, session_id: str = "default"):
    """
    使用 LangGraph ReAct Agent 回答问题（流式）。

    通过 astream_events 逐 token 产出 AI 最终回复内容。
    yields: str — 每次产出一个文本片段（token）
    """
    agent = _get_agent()
    logger.info(f"[Agent][{session_id}] 流式提问: {question}")

    async for event in agent.astream_events(
        {"messages": [HumanMessage(content=question)]},
        config={"configurable": {"thread_id": session_id}},
        version="v2",
    ):
        # on_chat_model_stream 事件携带 LLM 逐 token 输出
        if event["event"] == "on_chat_model_stream":
            chunk = event["data"]["chunk"]
            # 跳过工具调用的中间 token，只取纯文本回复
            if chunk.content and not chunk.tool_call_chunks:
                yield chunk.content


def reset_agent() -> None:
    """
    重置 Agent 单例（仅重建 Agent 图，保留对话历史）。
    重建知识库索引后调用，使 Agent 重新加载最新的向量库。
    注意：_memory（MemorySaver）不会被清除，各会话历史记忆继续保留。
    """
    global _agent
    _agent = None
    logger.info("Agent 已重置，下次调用时将重新初始化（历史记忆保留）")
