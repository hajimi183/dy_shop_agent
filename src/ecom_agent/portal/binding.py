"""扫码绑定：为当前用户在服务端浏览器里完成抖音/抖店登录，导出并加密保存 storage_state。"""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlparse

from playwright.async_api import (
    Browser,
    BrowserContext,
    Playwright,
    TimeoutError as PlaywrightTimeoutError,
    async_playwright,
)

from ecom_agent.portal.browser_state import load_user_state, store_user_state
from ecom_agent.portal.settings import portal_settings

_logger = logging.getLogger(__name__)

CREATOR_UPLOAD_URL = "https://creator.douyin.com/creator-micro/content/upload"
FXG_LOGIN_URL = "https://fxg.jinritemai.com/login/common"
FXG_HOME_URL = "https://fxg.jinritemai.com/ffa/mshop/homepage/index"


def _cookies_logged_in(cookies: list[dict[str, Any]], provider: str) -> bool:
    now = time.time()
    for cookie in cookies:
        expires = cookie.get("expires")
        if expires not in (None, -1):
            try:
                if float(expires) <= now:
                    continue
            except (TypeError, ValueError):
                pass
        name = str(cookie.get("name") or "")
        domain = str(cookie.get("domain") or "")
        if provider == "douyin":
            if name in {"sessionid", "sessionid_ss"} and "douyin.com" in domain:
                return True
        elif provider == "shop":
            if "jinritemai.com" in domain and name in {"sessionid", "sessionid_ss"}:
                return True
    return False


async def _page_logged_in(page: Any, provider: str) -> bool:
    """页面内容层面判断是否已登录，作为 Cookie 判断的补充。"""
    try:
        url = page.url or ""
        parsed = urlparse(url)
        host = parsed.hostname or ""
        if provider == "douyin":
            if host != "creator.douyin.com" or "login" in parsed.path.lower():
                return False
            text = await page.locator("body").inner_text(timeout=3000)
            if "扫码登录" in text or "验证码登录" in text or "密码登录" in text:
                return False
            # 仅登录后的创作者中心页面才同时出现“作品发布”和“发布视频”（首页营销页不算）
            return "作品发布" in text and "发布视频" in text
        if host != "fxg.jinritemai.com" or "login" in parsed.path.lower():
            return False
        if "/ffa/" not in parsed.path:
            return False
        text = await page.locator("body").inner_text(timeout=3000)
        if any(
            marker in text
            for marker in ("扫码登录", "手机登录", "验证码登录", "账号密码登录", "登录已失效")
        ):
            return False
        return any(
            marker in text
            for marker in ("工作台", "商品管理", "订单管理", "店铺")
        )
    except Exception:  # noqa: BLE001 - 页面切换中判断失败视为未登录
        return False


@dataclass
class BindTicket:
    id: str
    user_id: int
    provider: str
    status: str = "pending"  # pending | success | failed | expired
    message: str = "等待扫码"
    qr_png: bytes | None = None
    qr_version: int = 0
    # 平台扫码轮询返回的状态：new / scanned / confirmed 等
    qr_scan_status: str = ""
    created_at: float = field(default_factory=time.time)
    finished_at: float | None = None
    task: asyncio.Task | None = None
    # 用户点击“我已扫码确认”后置为 True，由后台任务重新加载页面校验登录态
    confirm_requested: bool = False

    def public(self) -> dict[str, Any]:
        return {
            "ticket_id": self.id,
            "provider": self.provider,
            "status": self.status,
            "message": self.message,
            "has_qr": self.qr_png is not None,
            "qr_version": self.qr_version,
            "qr_scan_status": self.qr_scan_status,
        }


class BindingManager:
    def __init__(self) -> None:
        self._tickets: dict[str, BindTicket] = {}

    def get(self, ticket_id: str) -> BindTicket | None:
        return self._tickets.get(ticket_id)

    def _cleanup(self) -> None:
        cutoff = time.time() - 3600
        for key in [
            key
            for key, ticket in self._tickets.items()
            if ticket.finished_at is not None and ticket.finished_at < cutoff
        ]:
            self._tickets.pop(key, None)

    async def start(self, user_id: int, provider: str) -> BindTicket:
        if provider not in {"douyin", "shop"}:
            raise ValueError("不支持的绑定平台")
        self._cleanup()
        # 同一用户同一平台只保留最新任务
        for ticket in self._tickets.values():
            if (
                ticket.user_id == user_id
                and ticket.provider == provider
                and ticket.status == "pending"
                and ticket.task is not None
                and not ticket.task.done()
            ):
                ticket.task.cancel()
                ticket.status = "expired"
                ticket.message = "已被新的绑定请求取代"
                ticket.finished_at = time.time()
        ticket = BindTicket(id=uuid.uuid4().hex, user_id=user_id, provider=provider)
        self._tickets[ticket.id] = ticket
        ticket.task = asyncio.create_task(self._run(ticket))
        return ticket

    async def _qr_clip(self, page: Any, provider: str) -> dict[str, float] | None:
        """定位页面上真正渲染出来的二维码区域，返回裁剪参数；未渲染返回 None。"""
        if provider == "douyin":
            try:
                rect = await page.evaluate(
                    """() => {
                        const nodes = Array.from(document.querySelectorAll('img,canvas'));
                        const candidates = [];
                        for (const el of nodes) {
                            const r = el.getBoundingClientRect();
                            if (r.width < 120 || r.height < 120) continue;
                            if (r.width > 360 || r.height > 360) continue;
                            if (Math.abs(r.width - r.height) > 24) continue;
                            if (el.tagName === 'IMG') {
                                const src = String(el.src || '');
                                if (!src.startsWith('data:image/png') && !src.startsWith('data:image/jpeg')) continue;
                                if (!el.complete || el.naturalWidth < 200) continue;
                            }
                            if (r.bottom < 0 || r.right < 0) continue;
                            candidates.push({x: r.x, y: r.y, width: r.width, height: r.height});
                        }
                        // 取最靠上的方形图，通常是登录二维码
                        candidates.sort((a, b) => a.y - b.y);
                        return candidates[0] || null;
                    }"""
                )
            except Exception:  # noqa: BLE001 - 页面跳转中执行失败时视为尚未渲染
                return None
            if not rect:
                return None
            return {
                "x": max(0, rect["x"] - 16),
                "y": max(0, rect["y"] - 16),
                "width": rect["width"] + 32,
                "height": rect["height"] + 32,
            }
        try:
            container = page.locator(".account-center-qrcode-image-container").first
            if await container.count():
                box = await container.bounding_box()
                if box and box["width"] > 100 and box["height"] > 100:
                    return {
                        "x": max(0, box["x"] - 20),
                        "y": max(0, box["y"] - 20),
                        "width": box["width"] + 40,
                        "height": box["height"] + 40,
                    }
        except Exception:  # noqa: BLE001 - 元素定位失败视为尚未渲染
            return None
        return None

    async def _wait_for_qr_clip(
        self, page: Any, provider: str, timeout: float = 40.0
    ) -> dict[str, float] | None:
        deadline = time.time() + timeout
        while time.time() < deadline:
            if await _page_logged_in(page, provider):
                return None
            clip = await self._qr_clip(page, provider)
            if clip:
                # 刚渲染时图片可能还在解码，稍等再截图
                await asyncio.sleep(0.8)
                return await self._qr_clip(page, provider) or clip
            await asyncio.sleep(1.0)
        return None

    def _watch_qr_status(self, ticket: BindTicket, page: Any) -> None:
        """监听平台扫码轮询响应，实时更新前端提示并输出诊断日志。"""

        async def on_response(resp: Any) -> None:
            url = resp.url or ""
            if "check_qrconnect" not in url and "check_login" not in url:
                return
            try:
                payload = await resp.json()
            except Exception:  # noqa: BLE001
                return
            data = payload.get("data") if isinstance(payload, dict) else None
            status = str((data or {}).get("status") or (data or {}).get("status_code") or "")
            if status and status != ticket.qr_scan_status:
                ticket.qr_scan_status = status
                set_cookie = resp.headers.get("set-cookie", "")
                _logger.info(
                    "扫码轮询 %s status=%s set-cookie=%s",
                    ticket.provider,
                    status,
                    set_cookie[:120],
                )
                if status in {"scanned", "scanned_login"}:
                    ticket.message = "已扫码，请在手机上点击确认登录"
                elif status in {"confirmed", "confirm", "success", "login", "logined"}:
                    ticket.message = "手机已确认，正在登录…"

        page.on("response", lambda r: asyncio.create_task(on_response(r)))

    async def _prepare_page(
        self,
        context: BrowserContext,
        provider: str,
        ticket: BindTicket | None = None,
    ) -> Any:
        page = await context.new_page()
        if ticket is not None:
            self._watch_qr_status(ticket, page)
        if provider == "douyin":
            try:
                await page.goto(
                    CREATOR_UPLOAD_URL, wait_until="domcontentloaded", timeout=45_000
                )
            except PlaywrightTimeoutError:
                # 页面资源加载慢时继续等待二维码元素渲染
                _logger.info("抖音创作者中心页面加载超时，继续等待二维码渲染")
            # 创作者中心单页应用渲染较慢，等待登录二维码真正出现（最长 45 秒）
            clip = await self._wait_for_qr_clip(page, provider, timeout=45.0)
            if clip is None:
                try:
                    await page.reload(
                        wait_until="domcontentloaded", timeout=30_000
                    )
                except Exception:  # noqa: BLE001 - 刷新失败仍继续尝试等待一次
                    pass
                await self._wait_for_qr_clip(page, provider, timeout=35.0)
        else:
            try:
                await page.goto(
                    FXG_LOGIN_URL, wait_until="domcontentloaded", timeout=45_000
                )
            except PlaywrightTimeoutError:
                _logger.info("抖店登录页加载超时，继续等待二维码渲染")
            await asyncio.sleep(4.0)
            try:
                switcher = page.locator(".login-switcher--cell").first
                if await switcher.count():
                    await switcher.click(force=True)
            except Exception:  # noqa: BLE001 - 切换失败时仍继续等待二维码
                _logger.warning("切换抖店扫码登录失败", exc_info=True)
            await self._wait_for_qr_clip(page, provider, timeout=25.0)
        return page

    async def _screenshot_qr(self, page: Any, provider: str) -> bytes | None:
        clip = await self._qr_clip(page, provider)
        if clip is None:
            return None
        try:
            return await page.screenshot(type="png", clip=clip)
        except Exception:  # noqa: BLE001 - 裁剪失败时退回整页截图
            _logger.warning("截取二维码区域失败，退回整页截图", exc_info=True)
            return await page.screenshot(type="png")

    def _set_qr(self, ticket: BindTicket, qr: bytes | None) -> None:
        if qr is not None:
            ticket.qr_png = qr
            ticket.qr_version += 1

    async def _finish_success(self, ticket: BindTicket, context: BrowserContext) -> None:
        storage_state = await context.storage_state()
        await asyncio.to_thread(store_user_state, ticket.user_id, storage_state)
        ticket.status = "success"
        ticket.message = "绑定成功"
        ticket.finished_at = time.time()

    async def _run(self, ticket: BindTicket) -> None:
        timeout = portal_settings.bind_timeout_seconds
        playwright: Playwright | None = None
        browser: Browser | None = None
        try:
            playwright = await async_playwright().start()
            browser = await playwright.chromium.launch(
                channel=portal_settings.browser_channel or None,
                headless=portal_settings.bind_headless,
                args=["--disable-blink-features=AutomationControlled"],
                ignore_default_args=["--enable-automation"],
            )
            state, _ = await asyncio.to_thread(load_user_state, ticket.user_id)
            context = await browser.new_context(
                storage_state=state if state else None,
                viewport={"width": 1024, "height": 760},
            )
            page = await self._prepare_page(context, ticket.provider, ticket)

            deadline = time.time() + timeout
            last_refresh = time.time()
            while time.time() < deadline:
                cookies = await context.cookies()
                if _cookies_logged_in(cookies, ticket.provider) or await _page_logged_in(
                    page, ticket.provider
                ):
                    await self._finish_success(ticket, context)
                    return
                if ticket.confirm_requested:
                    ticket.confirm_requested = False
                    ticket.message = "正在校验登录状态…"
                    # 先等待最多 8 秒，让手机确认的结果同步到当前页面，避免过早跳转打断登录
                    confirmed = False
                    for _ in range(16):
                        cookies = await context.cookies()
                        if _cookies_logged_in(cookies, ticket.provider) or await _page_logged_in(
                            page, ticket.provider
                        ):
                            confirmed = True
                            break
                        await asyncio.sleep(0.5)
                    if confirmed:
                        await self._finish_success(ticket, context)
                        return
                    # 仍未登录：说明二维码可能已过期或需要重新打开页面刷新二维码
                    target = (
                        CREATOR_UPLOAD_URL
                        if ticket.provider == "douyin"
                        else FXG_HOME_URL
                    )
                    try:
                        await page.goto(
                            target, wait_until="domcontentloaded", timeout=25_000
                        )
                        await asyncio.sleep(3.0)
                    except Exception as exc:  # noqa: BLE001 - 跳转失败仍按现有 Cookie 判断
                        _logger.info("确认登录后刷新页面失败：%s", exc)
                    cookies = await context.cookies()
                    if _cookies_logged_in(cookies, ticket.provider) or await _page_logged_in(
                        page, ticket.provider
                    ):
                        await self._finish_success(ticket, context)
                        return
                    try:
                        body_snippet = (
                            await page.locator("body").inner_text(timeout=3000)
                        )[:100].replace("\n", " ")
                    except Exception:  # noqa: BLE001
                        body_snippet = ""
                    _logger.info(
                        "用户确认绑定 %s 后仍未检测到登录，url=%s cookies=%s body=%s",
                        ticket.provider,
                        page.url,
                        [
                            (c.get("name"), c.get("domain"))
                            for c in cookies
                            if "douyin" in str(c.get("domain") or "")
                            or "jinritemai" in str(c.get("domain") or "")
                        ],
                        body_snippet,
                    )
                    ticket.message = (
                        "未检测到登录，已刷新二维码；请重新扫码并在手机确认后稍等几秒"
                    )
                    qr = await self._screenshot_qr(page, ticket.provider)
                    if qr is not None:
                        self._set_qr(ticket, qr)
                    last_refresh = time.time()
                    await asyncio.sleep(1.0)
                    continue
                if ticket.qr_png is None:
                    qr = await self._screenshot_qr(page, ticket.provider)
                    if qr is not None:
                        self._set_qr(ticket, qr)
                if time.time() - last_refresh > 75:
                    # 二维码会过期，定期刷新并通过 qr_version 通知前端更新二维码
                    try:
                        await page.close()
                    except Exception:  # noqa: BLE001
                        pass
                    ticket.qr_scan_status = ""
                    page = await self._prepare_page(context, ticket.provider, ticket)
                    qr = await self._screenshot_qr(page, ticket.provider)
                    if qr is not None:
                        self._set_qr(ticket, qr)
                    last_refresh = time.time()
                await asyncio.sleep(1.0)
            ticket.status = "expired"
            ticket.message = "二维码已过期，请重新获取"
            ticket.finished_at = time.time()
        except asyncio.CancelledError:
            ticket.status = "expired"
            ticket.message = "绑定已取消"
            ticket.finished_at = time.time()
            raise
        except Exception as exc:  # noqa: BLE001 - 绑定失败需要把原因回传给前端
            _logger.exception("扫码绑定失败：%s", ticket.provider)
            ticket.status = "failed"
            ticket.message = f"绑定失败：{type(exc).__name__}: {exc}"
            ticket.finished_at = time.time()
        finally:
            try:
                if browser is not None:
                    await browser.close()
            except Exception:  # noqa: BLE001
                pass
            try:
                if playwright is not None:
                    await playwright.stop()
            except Exception:  # noqa: BLE001
                pass


binding_manager = BindingManager()
