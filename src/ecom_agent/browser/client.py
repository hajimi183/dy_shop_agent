"""常驻浏览器 Worker 的 HTTP 客户端。

页面操作、登录态、频控与验证码检测都在 Worker 内完成；
Agent 侧只发送语义动作，不直接操作 Playwright 页面。
"""

import asyncio
from typing import Any

import httpx

from ecom_agent.config.browser_settings import browser_settings


class BrowserActionError(RuntimeError):
    """Worker 不可用或动作执行失败。"""


# 部分动作在 Worker 侧等待时间较长，客户端超时需略大于 Worker 侧超时
_ACTION_TIMEOUT_SECONDS = {
    "douyin.upload_video": 620,
}


def _response_detail(response: httpx.Response) -> Any:
    try:
        payload = response.json()
    except ValueError:
        return response.text.strip() or f"HTTP {response.status_code}"
    if isinstance(payload, dict) and "detail" in payload:
        return payload["detail"]
    return payload


def _detail_text(detail: Any) -> str:
    if isinstance(detail, dict):
        message = detail.get("message")
        if message:
            return str(message)
        return str(detail)
    return str(detail)


def _current_context_key() -> str | None:
    """从 Agent 运行时取当前认证用户，映射为 Worker 上下文键；无身份时返回 None。"""
    try:
        from ecom_agent.utils.shared import get_user_id

        return f"u_{get_user_id()}"
    except Exception:  # noqa: BLE001 - 脱离 LangGraph 运行时（脚本/测试）沿用默认上下文
        return None


async def run_action(
    *,
    shop_id: str,
    action: str,
    payload: dict[str, Any],
    context_key: str | None = None,
) -> dict[str, Any]:
    effective_context_key = context_key or _current_context_key()
    timeout_seconds = max(
        browser_settings.request_timeout_seconds,
        _ACTION_TIMEOUT_SECONDS.get(action, 0),
    )
    response: httpx.Response | None = None
    for attempt in range(2):
        try:
            async with httpx.AsyncClient(
                base_url=browser_settings.worker_url,
                timeout=timeout_seconds,
                trust_env=False,  # Worker 调用不走系统代理，避免 127.0.0.1 被代理劫持
            ) as client:
                response = await client.post(
                    "/v1/actions",
                    json={
                        "shop_id": shop_id,
                        "action": action,
                        "payload": payload,
                        "context_key": effective_context_key,
                    },
                )
            break
        except httpx.ConnectError as exc:
            # 连接都没建立说明请求未发送，可以安全重试一次
            if attempt == 0:
                await asyncio.sleep(0.5)
                continue
            raise BrowserActionError(
                f"无法连接浏览器 Worker（{browser_settings.worker_url}），"
                f"动作 {action} 未执行：{exc}"
            ) from exc
        except httpx.TimeoutException as exc:
            raise BrowserActionError(
                f"浏览器动作 {action} 请求超时（{browser_settings.worker_url}），"
                "结果未知，请先确认页面状态后再决定是否重试："
                f"{exc}"
            ) from exc
        except httpx.HTTPError as exc:
            raise BrowserActionError(
                f"浏览器动作 {action} 请求失败（{browser_settings.worker_url}），"
                f"结果未知：{exc}"
            ) from exc

    if response is None:
        raise BrowserActionError(f"浏览器动作 {action} 未收到 Worker 响应")
    if response.status_code == 409:
        detail = _response_detail(response)
        if isinstance(detail, dict) and detail.get("login_required"):
            message = str(detail.get("message", "抖店未登录或登录已过期"))
            if action.startswith("douyin."):
                return {
                    "ok": False,
                    "action": action,
                    "login_required": True,
                    "message": (
                        f"{message}；服务器上的浏览器当前未登录抖音创作者中心。"
                        "请先询问用户是否要扫码登录；用户同意后调用 douyin_creator_login "
                        "工具获取二维码地址，用户用手机抖音扫码登录服务器浏览器后，再重试刚才的动作。"
                        "不要让用户自己打开抖音创作者中心或用自己设备登录，那不会改变服务器上的登录态。"
                    ),
                }
            return {
                "ok": False,
                "action": action,
                "login_required": True,
                "message": (
                    f"{message}；服务器上的抖店浏览器当前未登录。"
                    "请先询问用户是否要扫码登录；用户同意后调用 shop_login 工具获取二维码地址，"
                    "用户用手机抖音扫码登录服务器浏览器后，再重试刚才的动作。"
                    "不要让用户自己打开抖店后台或用自己设备登录，那不会改变服务器上的登录态。"
                ),
            }
        raise BrowserActionError(
            f"浏览器动作 {action} 失败：HTTP 409 {_detail_text(detail)}"
        )
    if response.status_code >= 400:
        raise BrowserActionError(
            f"浏览器动作 {action} 失败：HTTP {response.status_code} "
            f"{_detail_text(_response_detail(response))}"
        )
    try:
        data = response.json()
    except ValueError as exc:
        raise BrowserActionError(
            f"浏览器动作 {action} 返回了无法解析的响应：{response.text[:300]}"
        ) from exc
    if not isinstance(data, dict):
        raise BrowserActionError(f"浏览器动作 {action} 返回结构异常")
    return data
