import asyncio
import logging

import httpx

from ecom_agent.config.nacos.nacos_access_token import get_access_token
from ecom_agent.config.nacos_settings import nacos_settings
from ecom_agent.utils.func_tools import func_cache

_logger = logging.getLogger(__name__)


@func_cache(ttl=nacos_settings.ttl, lazy=True)
async def get_prompt(prompt_name: str) -> str:
    try:
        access_token = await get_access_token()
        async with httpx.AsyncClient(
            base_url=nacos_settings.server_address,
            headers={"accessToken": access_token},
            timeout=10,
        ) as client:
            response = await client.get(
                "/nacos/v3/client/ai/prompt",
                params={
                    "namespaceId": nacos_settings.namespace_id,
                    "promptKey": prompt_name,
                    "label": "production",
                },
            )
            response.raise_for_status()
            payload = response.json()
    except (httpx.HTTPError, ValueError, KeyError) as exc:
        _logger.warning("读取 Nacos Prompt 失败（%s）：%s", prompt_name, exc)
        return ""
    if not isinstance(payload, dict) or payload.get("code") != 0:
        return ""
    return str((payload.get("data") or {}).get("template") or "")


async def get_prompts(prompt_names: list[str]) -> str:
    if not prompt_names:
        return ""
    prompts = await asyncio.gather(
        *[get_prompt(name) for name in prompt_names], return_exceptions=True
    )
    texts: list[str] = []
    for item in prompts:
        if isinstance(item, BaseException):
            _logger.warning("Prompt 加载异常：%s", item)
            continue
        if item:
            texts.append(item)
    return "\n\n".join(texts)
