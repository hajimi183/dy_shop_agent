"""常驻浏览器 Worker 的 HTTP 客户端。

页面操作、登录态、频控与验证码检测都在 Worker 内完成；
Agent 侧只发送语义动作，不直接操作 Playwright 页面。
"""

from typing import Any

import httpx

from ecom_agent.config.browser_settings import browser_settings


class BrowserActionError(RuntimeError):
    """Worker 不可用或动作执行失败。"""


async def run_action(*, shop_id: str, action: str, payload: dict[str, Any]) -> dict[str, Any]:
    try:
        async with httpx.AsyncClient(
            base_url=browser_settings.worker_url,
            timeout=browser_settings.request_timeout_seconds,
            trust_env=False,  # Worker 调用不走系统代理，避免 127.0.0.1 被代理劫持
        ) as client:
            response = await client.post(
                "/v1/actions",
                json={"shop_id": shop_id, "action": action, "payload": payload},
            )
    except httpx.TimeoutException as exc:
        raise BrowserActionError(
            f"浏览器动作 {action} 请求超时（{browser_settings.worker_url}）：{exc}"
        ) from exc
    except httpx.HTTPError as exc:
        raise BrowserActionError(
            f"无法连接浏览器 Worker（{browser_settings.worker_url}），"
            f"动作 {action} 未执行：{exc}"
        ) from exc

    if response.status_code == 409:
        detail = response.json().get("detail", "浏览器动作未完成，请稍后重试")
        if isinstance(detail, dict) and detail.get("login_required"):
            message = str(detail.get("message", "抖店未登录或登录已过期"))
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
            f"浏览器动作 {action} 失败：HTTP 409 {response.text}"
        )
    if response.status_code >= 400:
        raise BrowserActionError(
            f"浏览器动作 {action} 失败：HTTP {response.status_code} {response.text}"
        )
    return response.json()
