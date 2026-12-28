import logging
import shutil
import time
from urllib.parse import urlencode, urlparse

import asyncio

import oss2
from playwright.async_api import (
    BrowserContext,
    Error as PlaywrightError,
    Page,
    Playwright,
    TimeoutError as PlaywrightTimeoutError,
    async_playwright,
)

from ecom_agent.browser_worker.settings import WorkerSettings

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
        self._context: BrowserContext | None = None

    @property
    def started(self) -> bool:
        return self._context is not None

    async def start(self) -> None:
        if self._context is not None:
            return
        self.settings.profile_dir.mkdir(parents=True, exist_ok=True)
        self._playwright = await async_playwright().start()
        try:
            self._context = await self._playwright.chromium.launch_persistent_context(
                user_data_dir=str(self.settings.profile_dir),
                channel=self.settings.channel,
                headless=self.settings.headless,
                slow_mo=self.settings.slow_mo_ms,
                viewport={"width": 1440, "height": 960},
                accept_downloads=True,
            )
        except Exception:
            await self._playwright.stop()
            self._playwright = None
            raise
        self._context.set_default_timeout(self.settings.timeout_ms)
        self._context.set_default_navigation_timeout(self.settings.timeout_ms)

    async def get_page(self) -> Page:
        await self.start()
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
            await self.start()
            if self._context is None:
                raise RuntimeError("浏览器上下文未初始化") from exc
            pages = [page for page in self._context.pages if not page.is_closed()]
            if pages:
                return pages[-1]
            return await self._context.new_page()

    async def _reset(self) -> None:
        """丢弃已失效的上下文和 Playwright 实例。"""
        context, self._context = self._context, None
        playwright, self._playwright = self._playwright, None
        if context is not None:
            try:
                await context.close()
            except Exception:  # noqa: BLE001 - 清理阶段忽略已关闭错误
                pass
        if playwright is not None:
            try:
                await playwright.stop()
            except Exception:  # noqa: BLE001 - 清理阶段忽略停止错误
                pass

    async def recover(self) -> None:
        """动作超时或浏览器异常后重置上下文；下次请求会按需重新启动。"""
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
                    await self.start()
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
        path = self.settings.qr_image_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(image)
        if self._oss_configured():
            try:
                return await asyncio.to_thread(self._upload_qr_to_oss, image)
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

    def _upload_qr_to_oss(self, image: bytes) -> str:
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
        key = self.settings.oss_qr_object_key
        bucket.put_object(key, image)
        return bucket.sign_url(
            "GET",
            key,
            self.settings.oss_qr_url_expires_seconds,
            slash_safe=True,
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
        try:
            if self._context is not None:
                await self._context.close()
        except Exception:  # noqa: BLE001 - 退出清理忽略已关闭错误
            pass
        finally:
            self._context = None
        try:
            if self._playwright is not None:
                await self._playwright.stop()
        except Exception:  # noqa: BLE001
            pass
        finally:
            self._playwright = None

    async def logout(self) -> None:
        """注销登录态：关闭浏览器并删除持久化 profile，清除 Cookie 与本地存储。"""
        await self._reset()
        shutil.rmtree(self.settings.profile_dir, ignore_errors=True)
        self.settings.qr_image_path.unlink(missing_ok=True)
