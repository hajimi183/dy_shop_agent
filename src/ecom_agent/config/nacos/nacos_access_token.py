import asyncio
import time

import httpx

from ecom_agent.config.nacos_settings import nacos_settings

_access_token: str | None = None
_expires_at = 0.0
_token_lock = asyncio.Lock()


async def get_access_token() -> str:
    """获取 Nacos 登录令牌，进程内复用并在到期前 30 秒刷新。"""
    global _access_token, _expires_at
    if _access_token and time.monotonic() < _expires_at:
        return _access_token

    async with _token_lock:
        if _access_token and time.monotonic() < _expires_at:
            return _access_token

        start_at = time.monotonic()
        login_result = None
        last_exc: Exception | None = None
        for attempt in range(3):
            try:
                async with httpx.AsyncClient(
                    base_url=nacos_settings.server_address, timeout=10
                ) as client:
                    response = await client.post(
                        "/nacos/v3/auth/user/login",
                        data={
                            "username": nacos_settings.username,
                            "password": nacos_settings.password,
                        },
                    )
                    response.raise_for_status()
                    login_result = response.json()
                break
            except (httpx.HTTPError, ValueError) as exc:
                last_exc = exc
                if attempt < 2:
                    await asyncio.sleep(0.5 * (attempt + 1))
        if not isinstance(login_result, dict):
            raise RuntimeError(f"Nacos 登录失败：{last_exc}") from last_exc

        token = login_result.get("accessToken")
        if not token:
            raise RuntimeError("Nacos 登录响应缺少 accessToken")
        ttl = float(login_result.get("tokenTtl") or 0)
        if ttl <= 0:
            raise RuntimeError("Nacos 登录响应缺少有效 tokenTtl")
        _access_token = str(token)
        # 小 TTL 时不要提前 30 秒过期，避免每次请求都重新登录
        _expires_at = start_at + max(ttl - 30, ttl * 0.8)
        return _access_token
