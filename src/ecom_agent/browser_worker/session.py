import asyncio
import logging
import shutil
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urlencode, urlparse

import oss2
from playwright.async_api import (
    Browser,
    BrowserContext,
    Error as PlaywrightError,
    Page,
    Playwright,
    TimeoutError as PlaywrightTimeoutError,
    async_playwright,
)

from ecom_agent.browser_worker.settings import WorkerSettings
from ecom_agent.portal.browser_state import (
    load_user_state,
    parse_context_user_id,
    store_user_state,
    update_user_state_if_unchanged,
)

_logger = logging.getLogger(__name__)

_BROWSER_DEAD_MARKERS = (
    "target page, context or browser has been closed",
    "target closed",
    "browser has been closed",
    "connection closed",
    "target crashed",
    "protocol error",
    "browser has disconnected",
)


def _is_browser_dead_error(exc: BaseException) -> bool:
    text = str(exc).lower()
    return any(marker in text for marker in _BROWSER_DEAD_MARKERS)


class HumanTakeoverRequired(RuntimeError):
    """需要用户在 Worker 打开的浏览器中完成登录或页面处理。"""


class LoginRequired(HumanTakeoverRequired):
    """登录态缺失或失效，需要用户完成扫码登录。"""


class BrowserSession:
    def __init__(self, settings: WorkerSettings) -> None:
        self.settings = settings
        self._playwright: Playwright | None = None
        self._browser: Browser | None = None
        self._context: BrowserContext | None = None
        # 当前上下文归属：None 表示旧的共享持久化 profile 模式
        self._context_key: str | None = None
        self._user_id: int | None = None
        self._state_updated_at: datetime | None = None

    @property
    def started(self) -> bool:
        return self._context is not None

    @property
    def context_key(self) -> str | None:
        return self._context_key

    def _apply_defaults(self, context: BrowserContext) -> None:
        context.set_default_timeout(self.settings.timeout_ms)
        context.set_default_navigation_timeout(self.settings.timeout_ms)

    async def _start_persistent(self) -> None:
        """旧的共享模式：启动持久化 profile 浏览器。"""
        if self._context is not None:
            return
        self.settings.profile_dir.mkdir(parents=True, exist_ok=True)
        self._playwright = await async_playwright().start()
        try:
            self._context = await self._playwright.chromium.launch_persistent_context(
                user_data_dir=str(self.settings.profile_dir),
                channel=self.settings.channel or None,
                headless=self.settings.headless,
                slow_mo=self.settings.slow_mo_ms,
                viewport={"width": 1440, "height": 960},
                accept_downloads=True,
            )
        except Exception:
            await self._reset()
            raise
        self._apply_defaults(self._context)

    async def _create_user_context(self) -> None:
        """按用户从加密存储加载 storage_state，创建独立浏览器上下文。"""
        if self._context is not None or self._user_id is None:
            return
        state, updated_at = await asyncio.to_thread(load_user_state, self._user_id)
        self._state_updated_at = updated_at
        self._playwright = await async_playwright().start()
        try:
            self._browser = await self._playwright.chromium.launch(
                channel=self.settings.channel or None,
                headless=self.settings.headless,
                slow_mo=self.settings.slow_mo_ms,
            )
            try:
                self._context = await self._browser.new_context(
                    storage_state=state if state else None,
                    viewport={"width": 1440, "height": 960},
                    accept_downloads=True,
                )
            except Exception:  # noqa: BLE001 - 历史上下文损坏时降级为全新上下文
                if not state:
                    raise
                _logger.warning("用户 %s 的浏览器上下文无法恢复，使用空上下文", self._user_id)
                self._context = await self._browser.new_context(
                    viewport={"width": 1440, "height": 960},
                    accept_downloads=True,
                )
        except Exception:
            await self._reset()
            raise
        self._apply_defaults(self._context)

    async def _ensure_context(self) -> None:
        if self._context is not None:
            return
        if self._user_id is not None:
            await self._create_user_context()
        else:
            await self._start_persistent()

    async def use_context(self, context_key: str | None) -> None:
        """切换到请求指定的用户上下文；未指定或旧格式时回退到共享持久化 profile。"""
        key = context_key or "default"
        if self._context is not None and (self._context_key or "default") == key:
            return
        await self._persist_current()
        await self._reset()
        user_id = parse_context_user_id(context_key) if context_key else None
        self._context_key = key
        self._user_id = user_id
        self._state_updated_at = None
        await self._ensure_context()

    async def _persist_current(self) -> None:
        """把当前用户上下文写回数据库（仅当数据库版本未被 Portal 绑定覆盖）。"""
        if self._user_id is None or self._context is None:
            return
        user_id = self._user_id
        try:
            state = await self._context.storage_state()
        except Exception:  # noqa: BLE001 - 浏览器已关闭时无法导出
            return
        try:
            if self._state_updated_at is None:
                if not state.get("cookies"):
                    return
                self._state_updated_at = await asyncio.to_thread(
                    store_user_state, user_id, state
                )
                return
            updated = await asyncio.to_thread(
                update_user_state_if_unchanged,
                user_id,
                state,
                self._state_updated_at,
            )
            if updated is not None:
                self._state_updated_at = updated
            else:
                _logger.info("用户 %s 的浏览器上下文已被 portal 更新，跳过本次回写", user_id)
        except Exception:  # noqa: BLE001 - 回写失败不影响动作结果
            _logger.warning("回写用户 %s 的浏览器上下文失败", user_id, exc_info=True)

    async def persist(self) -> None:
        await self._persist_current()

    async def get_page(self) -> Page:
        await self._ensure_context()
        if self._context is None:
            raise RuntimeError("浏览器上下文未初始化")
        try:
            pages = [page for page in self._context.pages if not page.is_closed()]
            if pages:
                return pages[-1]
            return await self._context.new_page()
        except Exception as exc:  # noqa: BLE001 - 浏览器被手动关闭后需要自愈
            _logger.warning("浏览器上下文不可用，尝试重启：%s", exc)
            await self._reset()
            await self._ensure_context()
            if self._context is None:
                raise RuntimeError("浏览器上下文未初始化") from exc
            pages = [page for page in self._context.pages if not page.is_closed()]
            if pages:
                return pages[-1]
            return await self._context.new_page()

    async def _reset(self) -> None:
        """丢弃已失效的上下文、浏览器和 Playwright 实例。"""
        context, self._context = self._context, None
        browser, self._browser = self._browser, None
        playwright, self._playwright = self._playwright, None
        if context is not None:
            try:
                await context.close()
            except Exception:  # noqa: BLE001 - 清理阶段忽略已关闭错误
                pass
        if browser is not None:
            try:
                await browser.close()
            except Exception:  # noqa: BLE001
                pass
        if playwright is not None:
            try:
                await playwright.stop()
            except Exception:  # noqa: BLE001 - 清理阶段忽略停止错误
                pass

    async def recover(self) -> None:
        """动作超时或浏览器异常后重置上下文；下次请求会按需重新启动。"""
        await self._persist_current()
        await self._reset()

    async def open(self, url: str | None = None) -> Page:
        target = url or self.settings.home_url
        last_exc: Exception | None = None
        for attempt in range(2):
            page = await self.get_page()
            try:
                await page.goto(target, wait_until="domcontentloaded")
                try:
                    await page.wait_for_load_state("networkidle", timeout=5_000)
                except PlaywrightTimeoutError:
                    pass
                return page
            except PlaywrightError as exc:
                last_exc = exc
                if attempt == 0 and _is_browser_dead_error(exc):
                    _logger.warning("打开页面时浏览器连接失效，重启后重试：%s", exc)
                    await self._reset()
                    await self._ensure_context()
                    continue
                raise
        if last_exc is not None:
            raise last_exc
        raise RuntimeError("打开页面失败")

    async def snapshot(self) -> dict:
        page = await self.get_page()
        body = page.locator("body")
        text = await body.inner_text() if await body.count() else ""
        return {
            "url": page.url,
            "title": await page.title(),
            "text": text[:5000],
        }

    async def ensure_authenticated(self) -> None:
        page = await self.get_page()
        parsed = urlparse(page.url)
        hostname = parsed.hostname or ""
        if hostname != "fxg.jinritemai.com" or "login" in parsed.path.lower():
            raise LoginRequired("请在 Worker 浏览器中完成抖店登录，然后重试")
        password = page.locator('input[type="password"]:visible')
        if await password.count():
            raise LoginRequired("请在 Worker 浏览器中完成抖店登录，然后重试")
        body = page.locator("body")
        text = await body.inner_text() if await body.count() else ""
        if any(
            marker in text
            for marker in (
                "扫码登录",
                "验证码登录",
                "账号密码登录",
                "登录状态过期",
                "请重新登录",
                "登录已失效",
                "登录失效",
            )
        ):
            raise LoginRequired("请在 Worker 浏览器中完成登录或验证码，然后重试")

    async def capture_login_qr(self) -> str:
        """打开抖音扫码授权页，保存截图并返回可访问地址。"""
        redirect_uri = (
            "https://fxg.jinritemai.com/login/common"
            f"?channel=zhaoshang&fxg_login_time_start={int(time.time() * 1000)}"
        )
        query = urlencode(
            {
                "client_key": "aw7tduvjdk1a0x3r",
                "state": "douyin",
                "response_type": "code",
                "scope": "mobile,user_info",
                "redirect_uri": redirect_uri,
            }
        )
        page = await self.open(f"https://open.douyin.com/platform/oauth/pc/auth?{query}")
        try:
            await page.wait_for_load_state("networkidle", timeout=5_000)
        except PlaywrightTimeoutError:
            pass
        image = await page.screenshot(type="png")
        return await self._share_qr_image(
            image, self.settings.qr_image_path, self.settings.oss_qr_object_key
        )

    async def _douyin_qr_clip(self, page: Page) -> dict[str, float] | None:
        """定位抖音创作者登录页上真正渲染出来的二维码图片区域。"""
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
                    candidates.sort((a, b) => a.y - b.y);
                    return candidates[0] || null;
                }"""
            )
        except Exception:  # noqa: BLE001 - 页面跳转中执行失败视为尚未渲染
            return None
        if not rect:
            return None
        return {
            "x": max(0, rect["x"] - 16),
            "y": max(0, rect["y"] - 16),
            "width": rect["width"] + 32,
            "height": rect["height"] + 32,
        }

    async def capture_douyin_creator_qr(self) -> str | None:
        """打开抖音创作者中心上传页：已登录返回 None，未登录时截图二维码并返回可访问地址。"""
        page = await self.open(self.settings.douyin_upload_url)
        try:
            await page.wait_for_load_state("networkidle", timeout=5_000)
        except PlaywrightTimeoutError:
            pass
        # 登录页是慢速单页应用，需要等待二维码图片真正渲染出来（最长约 45 秒）
        clip: dict[str, float] | None = None
        for _ in range(45):
            if await self.is_douyin_creator_authenticated():
                return None
            clip = await self._douyin_qr_clip(page)
            if clip is not None:
                await asyncio.sleep(0.8)
                clip = await self._douyin_qr_clip(page) or clip
                break
            await asyncio.sleep(1.0)
        if clip is not None:
            image = await page.screenshot(type="png", clip=clip)
        else:
            image = await page.screenshot(type="png")
        return await self._share_qr_image(
            image,
            self.settings.douyin_qr_image_path,
            self.settings.oss_douyin_qr_object_key,
        )

    async def _share_qr_image(
        self, image: bytes, path: Path, object_key: str
    ) -> str:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(image)
        if self._oss_configured():
            try:
                return await asyncio.to_thread(
                    self._upload_qr_to_oss, image, object_key
                )
            except Exception as exc:  # noqa: BLE001 - 上传失败要明确返回原因，不能返回不可访问的本地地址
                raise RuntimeError(f"登录二维码上传到 OSS 失败：{exc}") from exc
        # 未配置 OSS 时返回本地文件地址（仅本机调试可用）
        return path.resolve().as_uri()

    def _oss_configured(self) -> bool:
        return bool(
            self.settings.oss_endpoint
            and self.settings.oss_bucket
            and self.settings.oss_access_key_id
            and self.settings.oss_access_key_secret
        )

    def _upload_qr_to_oss(self, image: bytes, object_key: str) -> str:
        endpoint = self.settings.oss_endpoint
        bucket_name = self.settings.oss_bucket
        access_key_id = self.settings.oss_access_key_id
        access_key_secret = self.settings.oss_access_key_secret
        if not (endpoint and bucket_name and access_key_id and access_key_secret):
            raise RuntimeError("OSS 配置不完整")
        if not endpoint.lower().startswith(("http://", "https://")):
            endpoint = f"https://{endpoint}"
        auth = oss2.Auth(access_key_id, access_key_secret)
        bucket = oss2.Bucket(auth, endpoint, bucket_name)
        bucket.put_object(object_key, image)
        return bucket.sign_url(
            "GET",
            object_key,
            self.settings.oss_qr_url_expires_seconds,
            slash_safe=True,
        )

    async def _creator_page_authenticated(self, page: Page) -> bool:
        """判断给定页面是否处于已登录的抖音创作者中心。"""
        if not page.url or page.url == "about:blank":
            return False
        parsed = urlparse(page.url)
        if (parsed.hostname or "") != "creator.douyin.com":
            return False
        if "login" in parsed.path.lower():
            return False
        password = page.locator('input[type="password"]:visible')
        if await password.count():
            return False
        body = page.locator("body")
        text = await body.inner_text() if await body.count() else ""
        if any(
            marker in text
            for marker in (
                "扫码登录",
                "手机号登录",
                "验证码登录",
                "密码登录",
                "登录后即可发布",
                "请先登录",
            )
        ):
            return False
        # 只有登录后的创作者中心页面才同时出现“作品发布”和“发布视频”，避免营销首屏误判
        return "作品发布" in text and "发布视频" in text

    async def is_douyin_creator_authenticated(self) -> bool:
        """不抛异常地判断当前页是否已登录抖音创作者中心。"""
        if self._context is None:
            return False
        try:
            page = await self.get_page()
            return await self._creator_page_authenticated(page)
        except (HumanTakeoverRequired, PlaywrightError):
            return False

    async def ensure_douyin_creator_authenticated(self) -> None:
        """当前页不是已登录的创作者中心时抛 LoginRequired。"""
        page = await self.get_page()
        if await self._creator_page_authenticated(page):
            return
        raise LoginRequired(
            "请在 Worker 浏览器中完成抖音创作者中心登录，然后重试"
        )

    async def is_authenticated(self) -> bool:
        """不抛异常地判断当前页是否已登录；未启动或空白页返回 False。"""
        if self._context is None:
            return False
        try:
            page = await self.get_page()
            if not page.url or page.url == "about:blank":
                return False
            parsed = urlparse(page.url)
            hostname = parsed.hostname or ""
            if hostname == "im.jinritemai.com":
                if "login" in parsed.path.lower():
                    return False
                body = page.locator("body")
                text = await body.inner_text() if await body.count() else ""
                return not any(
                    marker in text
                    for marker in ("扫码登录", "登录已失效", "登录状态过期", "请重新登录")
                )
            if hostname != "fxg.jinritemai.com":
                return False
            await self.ensure_authenticated()
            return True
        except (HumanTakeoverRequired, PlaywrightError):
            return False

    async def close(self) -> None:
        await self._persist_current()
        await self._reset()

    async def logout(self) -> None:
        """注销登录态：旧模式删除持久化 profile；用户模式清空数据库里的上下文。"""
        user_id = self._user_id
        await self._reset()
        if user_id is not None:
            try:
                await asyncio.to_thread(
                    store_user_state,
                    user_id,
                    {"cookies": [], "origins": []},
                )
            except Exception:  # noqa: BLE001
                _logger.warning("清空用户 %s 的浏览器上下文失败", user_id, exc_info=True)
            self._state_updated_at = None
            return
        shutil.rmtree(self.settings.profile_dir, ignore_errors=True)
        self.settings.qr_image_path.unlink(missing_ok=True)
        self.settings.douyin_qr_image_path.unlink(missing_ok=True)
