import asyncio
import logging

import httpx

from ecom_agent.config.nacos.nacos_access_token import get_access_token
from ecom_agent.config.nacos.nacos_schemas import MCPServerConfig
from ecom_agent.config.nacos_settings import nacos_settings
from ecom_agent.utils.func_tools import func_cache

_logger = logging.getLogger(__name__)


@func_cache(ttl=nacos_settings.ttl, lazy=True)
async def get_mcp_config(mcp_name: str) -> MCPServerConfig | None:
    try:
        access_token = await get_access_token()
        async with httpx.AsyncClient(
            base_url=nacos_settings.server_address,
            headers={"accessToken": access_token},
            timeout=10,
        ) as client:
            response = await client.get(
                "/nacos/v3/admin/ai/mcp",
                params={
                    "namespaceId": nacos_settings.namespace_id,
                    "mcpName": mcp_name,
                },
            )
            response.raise_for_status()
            payload = response.json()
    except (httpx.HTTPError, ValueError, KeyError) as exc:
        _logger.warning("读取 Nacos MCP 配置失败（%s）：%s", mcp_name, exc)
        return None
    if not isinstance(payload, dict) or payload.get("code") != 0:
        return None

    try:
        data = payload.get("data") or {}
        endpoints = data.get("backendEndpoints") or []
        if not endpoints:
            return None
        backend = endpoints[0]
        url = (
            f"{backend['protocol']}://{backend['address']}:"
            f"{backend['port']}{backend['path']}"
        )
        tools_meta = (data.get("toolSpec") or {}).get("toolsMeta") or {}
        disabled_tools = [
            name for name, value in tools_meta.items() if not value.get("enabled", True)
        ]
        return MCPServerConfig(name=mcp_name, url=url, disabled_tools=disabled_tools)
    except Exception:  # noqa: BLE001 - 单个 MCP 配置损坏不影响其它工具
        _logger.exception("解析 Nacos MCP 配置失败（%s）", mcp_name)
        return None


async def get_mcps(mcp_names: list[str]) -> dict[str, MCPServerConfig]:
    if not mcp_names:
        return {}
    configs = await asyncio.gather(
        *[get_mcp_config(name) for name in mcp_names], return_exceptions=True
    )
    result: dict[str, MCPServerConfig] = {}
    for config in configs:
        if isinstance(config, BaseException):
            _logger.warning("MCP 配置加载异常：%s", config)
            continue
        if config is not None:
            result[config.name] = config
    return result
