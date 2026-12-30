import asyncio
import json
import logging
from pathlib import Path

import httpx

from ecom_agent.config.nacos.nacos_access_token import get_access_token
from ecom_agent.config.nacos.nacos_mcp import get_mcps
from ecom_agent.config.nacos.nacos_prompt import get_prompts
from ecom_agent.config.nacos.nacos_schemas import AgentSpec
from ecom_agent.config.nacos_settings import nacos_settings
from ecom_agent.utils.func_tools import func_cache

_logger = logging.getLogger(__name__)
_DEFAULT_SNAPSHOT_PATH = Path(__file__).with_name("default_agentspecs.json")
_fallback_specs: dict[str, AgentSpec] | None = None


def _load_fallback_spec(agent_name: str) -> AgentSpec | None:
    """加载仓库内置的 AgentSpec 快照，保证 Nacos 为空时仍可启动。"""
    global _fallback_specs
    if _fallback_specs is None:
        specs: dict[str, AgentSpec] = {}
        try:
            raw = json.loads(_DEFAULT_SNAPSHOT_PATH.read_text(encoding="utf-8"))
            for item in raw.get("agents") or []:
                config = dict(item.get("content") or {})
                resources = item.get("resources") or {}
                prompt = "\n\n".join(
                    str(value) for value in resources.values() if value
                )
                config["name"] = item.get("name")
                config["description"] = (
                    item.get("description") or config.get("description") or ""
                )
                config["system_prompt"] = prompt
                # Nacos manifest 里 mcps 是名称列表；本地快照不发起网络请求，按空字典降级
                if not isinstance(config.get("mcps"), dict):
                    config["mcps"] = {}
                specs[str(config["name"])] = AgentSpec.model_validate(config)
        except Exception:  # noqa: BLE001 - 快照缺失不影响主流程
            _logger.exception("读取内置 AgentSpec 快照失败：%s", _DEFAULT_SNAPSHOT_PATH)
        _fallback_specs = specs
    spec = _fallback_specs.get(agent_name)
    return spec.model_copy(deep=True) if spec is not None else None


def _fallback_spec(agent_name: str) -> AgentSpec:
    spec = _load_fallback_spec(agent_name)
    if spec is not None:
        _logger.warning("Nacos AgentSpec 不可用，使用内置快照：%s", agent_name)
        return spec
    return AgentSpec(name=agent_name)


@func_cache(ttl=nacos_settings.ttl, lazy=True)
async def get_agent_spec(agent_name: str) -> AgentSpec:
    """读取 AgentSpec，并拼接系统指令、关联 Prompt 与 MCP 端点。"""
    if not nacos_settings.server_address:
        return _fallback_spec(agent_name)
    try:
        access_token = await get_access_token()
    except Exception:  # noqa: BLE001 - Nacos 不可用时先降级，等下次 TTL 刷新恢复
        _logger.exception("获取 Nacos token 失败，AgentSpec 使用内置快照：%s", agent_name)
        return _fallback_spec(agent_name)

    payload = None
    for attempt in range(3):
        try:
            async with httpx.AsyncClient(
                base_url=nacos_settings.server_address,
                headers={"accessToken": access_token},
                timeout=10,
            ) as client:
                response = await client.get(
                    "/nacos/v3/client/ai/agentspecs",
                    params={
                        "namespaceId": nacos_settings.namespace_id,
                        "name": agent_name,
                        "label": "production",
                    },
                )
                response.raise_for_status()
                payload = response.json()
            break
        except (httpx.HTTPError, ValueError) as exc:
            _logger.warning(
                "读取 Nacos AgentSpec 失败（%s，第 %s 次）：%s",
                agent_name,
                attempt + 1,
                exc,
            )
            if attempt < 2:
                await asyncio.sleep(0.5 * (attempt + 1))
    if not isinstance(payload, dict):
        _logger.error("Nacos AgentSpec 连续读取失败，使用内置快照：%s", agent_name)
        return _fallback_spec(agent_name)
    if payload.get("code") != 0:
        _logger.error(
            "Nacos AgentSpec 返回错误，使用内置快照：%s code=%s message=%s",
            agent_name,
            payload.get("code"),
            payload.get("message"),
        )
        return _fallback_spec(agent_name)

    try:
        data = payload.get("data")
        if not isinstance(data, dict) or not data:
            _logger.warning("Nacos AgentSpec 为空，使用内置快照：%s", agent_name)
            return _fallback_spec(agent_name)
        config = json.loads(data.get("content") or "{}")
        if "mcps" in config:
            config["mcps"] = await get_mcps(config["mcps"] or [])
        resources = data.get("resource") or {}
        resource_key = f"instruction_{agent_name}/AGENTS__MD"
        resource = resources.get(resource_key)
        system_prompt = (
            resource.get("content", "") if isinstance(resource, dict) else ""
        )
        if not system_prompt and not config.get("tools") and not config.get("subagents"):
            _logger.warning("Nacos AgentSpec 内容不完整，使用内置快照：%s", agent_name)
            return _fallback_spec(agent_name)
        prompt = await get_prompts(config.get("link_prompts") or [])
        config["name"] = agent_name
        config["description"] = (
            data.get("description") or config.get("description") or ""
        )
        config["system_prompt"] = system_prompt + "\n\n" + prompt
        return AgentSpec.model_validate(config)
    except Exception:  # noqa: BLE001 - 远程配置损坏不应让 Agent 启动崩溃
        _logger.exception("解析 Nacos AgentSpec 失败，使用内置快照：%s", agent_name)
        return _fallback_spec(agent_name)
