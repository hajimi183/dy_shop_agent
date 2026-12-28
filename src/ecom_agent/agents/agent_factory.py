import asyncio
import logging
from abc import ABC, abstractmethod
from collections.abc import Sequence
from importlib import import_module
from typing import Any

from deepagents import (
    AsyncSubAgent,
    CompiledSubAgent,
    DeepAgentState,
    SubAgent,
    create_deep_agent,
)
from deepagents.backends import BackendProtocol
from langchain.agents.middleware import AgentMiddleware
from langchain.agents.structured_output import ResponseFormat
from langchain.tools import BaseTool
from langchain_core.runnables import Runnable
from langchain_mcp_adapters.client import MultiServerMCPClient

from ecom_agent.config.nacos.nacos_agent_spec import get_agent_spec
from ecom_agent.config.nacos.nacos_schemas import AgentSpec
from ecom_agent.tools import get_tools
from ecom_agent.utils.create_model import create_model
from ecom_agent.utils.func_tools import func_cache

_logger = logging.getLogger(__name__)

# 子 Agent 注册表：远程 AgentSpec 中的 subagents 名称 → 本地工厂模块
_AGENT_FACTORIES = {
    "douyin_shop_agent": "ecom_agent.agents.douyin_shop_agent",
    "market_analysis_agent": "ecom_agent.agents.market_analysis_agent",
    "video_agent": "ecom_agent.agents.video_agent",
}


class AgentFactory(ABC):
    """读取 Nacos AgentSpec，组装模型、工具、MCP 与子 Agent 后交给 Deep Agents。"""

    agent_config: AgentSpec | None = None

    @property
    @abstractmethod
    def name(self) -> str: ...

    def _get_model(self) -> Any:
        if not self.agent_config:
            return create_model()
        return create_model(self.agent_config.model)

    @func_cache(ttl=86400)
    async def _get_mcp_tools(self, mcp_name: str) -> Sequence[BaseTool]:
        if not self.agent_config:
            return []
        if mcp_name not in self.agent_config.mcps:
            return []
        mcp_config = self.agent_config.mcps[mcp_name]
        client = MultiServerMCPClient(
            connections={
                mcp_name: {"transport": "streamable_http", "url": mcp_config.url}
            },
            tool_name_prefix=True,
        )
        try:
            mcp_tools = await client.get_tools()
        except Exception:  # noqa: BLE001 - 单个 MCP 服务异常不应让 Agent 起不来
            _logger.exception("加载 MCP 工具失败：%s（%s）", mcp_name, mcp_config.url)
            return []

        disabled_tool_names = [f"{mcp_name}_{name}" for name in mcp_config.disabled_tools]
        return [tool for tool in mcp_tools if tool.name not in disabled_tool_names]

    async def _get_tools(self) -> Sequence[BaseTool]:
        if not self.agent_config:
            return []
        tools = get_tools(self.agent_config.tools)
        if self.agent_config.mcps:
            mcp_tool_groups = await asyncio.gather(
                *[
                    self._get_mcp_tools(mcp_name)
                    for mcp_name in self.agent_config.mcps
                ],
                return_exceptions=True,
            )
            for mcp_tools in mcp_tool_groups:
                if isinstance(mcp_tools, BaseException):
                    _logger.warning("MCP 工具组加载异常：%s", mcp_tools)
                    continue
                tools.extend(mcp_tools)
        return tools

    async def _get_subagents(self) -> list[dict]:
        if not self.agent_config:
            return []
        specs = await asyncio.gather(
            *[get_agent_spec(name) for name in self.agent_config.subagents],
            return_exceptions=True,
        )

        subagents = []
        for spec in specs:
            if isinstance(spec, BaseException):
                _logger.warning("子 Agent 配置加载异常：%s", spec)
                continue
            if spec.name not in _AGENT_FACTORIES:
                continue
            try:
                module = import_module(_AGENT_FACTORIES[spec.name])
                runnable = await getattr(module, "factory")()
            except Exception:  # noqa: BLE001 - 单个子 Agent 初始化失败不阻塞主 Agent
                _logger.exception("初始化子 Agent 失败：%s", spec.name)
                continue
            subagents.append(
                {"name": spec.name, "description": spec.description, "runnable": runnable}
            )
        return subagents

    async def factory(self) -> Runnable:
        agent_config = await get_agent_spec(self.name)
        self.agent_config = agent_config
        model = self._get_model()
        return await self.create_agent(
            model=model,
            system_prompt=agent_config.system_prompt,
            tools=await self._get_tools(),
            subagents=await self._get_subagents(),
        )

    async def create_agent(
        self,
        *,
        model: Any,
        system_prompt: str,
        tools: Sequence[BaseTool],
        subagents: list[dict],
    ) -> Runnable:
        config: dict[str, Any] = {
            "model": model,
            "system_prompt": system_prompt,
            "tools": tools,
            "state_schema": self.get_state_schema(),
            "subagents": self.get_subagents(subagents),
            "middleware": self.get_middlewares(),
            "response_format": self.get_response_format(),
        }
        backend = self.get_backend()
        if backend is not None:
            config["backend"] = backend
        return create_deep_agent(**config)

    def get_backend(self) -> BackendProtocol | None:
        return None

    def get_middlewares(self) -> Sequence[AgentMiddleware]:
        return []

    def get_subagents(
        self, subagent_configs: list[dict]
    ) -> Sequence[SubAgent | CompiledSubAgent | AsyncSubAgent] | None:
        return [CompiledSubAgent(**config) for config in subagent_configs]

    def get_state_schema(self) -> type[DeepAgentState] | None:
        return DeepAgentState

    def get_response_format(self) -> ResponseFormat[Any] | None:
        return None
