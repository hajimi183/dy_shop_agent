import logging
from contextlib import asynccontextmanager

from langchain_core.runnables import RunnableConfig
from langfuse import propagate_attributes
from langfuse.langchain import CallbackHandler
from langfuse.types import TraceContext
from langgraph_sdk.runtime import ServerRuntime

from ecom_agent.utils.shared import get_thread_id

_logger = logging.getLogger(__name__)


def trace_wrapper(agent_factory, *, enviroment: str | None = None):
    """把 Agent 工厂包成 LangGraph Server 的追踪入口。"""

    @asynccontextmanager
    async def _trace(config: RunnableConfig, runtime: ServerRuntime):
        metadata = config.get("metadata", {})
        trace_id: str = metadata.get("trace_id", "")
        parent_span_id: str = metadata.get("parent_span_id", "")
        trace_context: TraceContext | None = None
        if trace_id and parent_span_id:
            trace_context = {"trace_id": trace_id, "parent_span_id": parent_span_id}

        trace_handler = None
        try:
            trace_handler = CallbackHandler(trace_context=trace_context)
        except Exception:  # noqa: BLE001 - 追踪不可用不影响主流程
            _logger.warning("初始化 Langfuse 追踪失败，降级为无追踪模式", exc_info=True)

        agent = await agent_factory()
        if trace_handler is not None:
            thread_id = get_thread_id()
            agent = agent.with_config(
                callbacks=[trace_handler],
                metadata={
                    "langfuse_session_id": thread_id,
                    "langfuse_user_id": (
                        runtime.user.identity if runtime.user is not None else ""
                    ),
                },
            )

        env = (
            enviroment
            if enviroment is not None
            else metadata.get("trace_environment", "")
        )
        if env:
            context = None
            try:
                context = propagate_attributes(environment=env)
                context.__enter__()
            except Exception:  # noqa: BLE001 - 追踪环境设置失败时继续执行
                _logger.warning("设置追踪环境失败，继续无追踪执行", exc_info=True)
                context = None
            try:
                yield agent
            finally:
                if context is not None:
                    try:
                        context.__exit__(None, None, None)
                    except Exception:  # noqa: BLE001 - 退出追踪环境失败忽略
                        _logger.warning("退出追踪环境失败", exc_info=True)
        else:
            yield agent

    return _trace
