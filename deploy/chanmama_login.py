#!/usr/bin/env python3
"""打开可见浏览器登录蝉妈妈，并把接口所需的 Cookie 与自定义请求头保存到本机会话文件。

用法：
  uv run python deploy/chanmama_login.py

会话默认保存到 ~/.ecom_agent/chanmama-session.json，可用 CHANMAMA_SESSION_FILE 覆盖；
不会写入项目目录，也不会提交到 Git。登录态过期后重新执行本脚本即可。
"""

from __future__ import annotations

import asyncio
import base64
import json
import os
import time
from pathlib import Path
from typing import Any

from playwright.async_api import async_playwright

PROFILE_DIR = Path.home() / ".ecom_agent" / "chanmama-profile"
SESSION_FILE = Path(
    os.getenv("CHANMAMA_SESSION_FILE", str(Path.home() / ".ecom_agent" / "chanmama-session.json"))
).expanduser()
START_URL = "https://www.chanmama.com/promotionRank/?keyword=%E6%89%B3%E6%89%8B"
SEARCH_PATH = "/v6/product/search"
_HEADER_KEEP = (
    "accept",
    "accept-language",
    "content-type",
    "origin",
    "referer",
    "user-agent",
    "x-client-hash",
    "x-client-id",
    "x-client-version",
    "x-encrypt-version",
    "x-platform-id",
)


def _expire_at(cookie: str) -> int:
    expire = 0
    for part in cookie.split("; "):
        if not (part.startswith("Authorization-By-CAS=") or part.startswith("LOGIN-TOKEN-FORSNS=")):
            continue
        token = part.split("=", 1)[1]
        try:
            payload = token.split(".")[1]
            payload += "=" * (-len(payload) % 4)
            data = json.loads(base64.urlsafe_b64decode(payload))
            expire = max(expire, int(data.get("exp") or 0))
        except (IndexError, ValueError, TypeError):
            continue
    return expire


async def _has_auth_cookie(context) -> bool:
    for cookie in await context.cookies():
        if (
            "chanmama" in str(cookie.get("domain") or "")
            and cookie.get("name") in {"LOGIN-TOKEN-FORSNS", "Authorization-By-CAS"}
            and cookie.get("value")
        ):
            return True
    return False


async def main() -> None:
    PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    state: dict[str, Any] = {"logged_in": False, "headers": None}

    async with async_playwright() as p:
        context = await p.chromium.launch_persistent_context(
            user_data_dir=str(PROFILE_DIR),
            channel="msedge",
            headless=False,
            viewport={"width": 1440, "height": 960},
            locale="zh-CN",
        )
        page = context.pages[0] if context.pages else await context.new_page()

        async def on_request(request) -> None:
            if SEARCH_PATH not in request.url or state["headers"] is not None:
                return
            try:
                headers = await request.all_headers()
            except Exception:
                return
            cookie = headers.get("cookie") or ""
            if (
                cookie
                and headers.get("x-client-hash")
                and ("LOGIN-TOKEN-FORSNS=" in cookie or "Authorization-By-CAS=" in cookie)
            ):
                state["headers"] = headers

        page.on("request", lambda r: asyncio.create_task(on_request(r)))

        print("已打开浏览器，请在窗口中登录蝉妈妈（手机验证码或微信扫码）…", flush=True)
        await page.goto(START_URL, wait_until="domcontentloaded", timeout=60000)

        deadline = time.time() + 600
        last_reload = 0.0
        while time.time() < deadline:
            if state["headers"] is not None:
                break
            if await _has_auth_cookie(context):
                if not state["logged_in"]:
                    state["logged_in"] = True
                    print("检测到登录成功，正在刷新页面抓取接口请求头…", flush=True)
                    await asyncio.sleep(2)
                if time.time() - last_reload > 8:
                    last_reload = time.time()
                    try:
                        await page.goto(START_URL, wait_until="domcontentloaded", timeout=60000)
                    except Exception:
                        pass
            await asyncio.sleep(1)

        headers = state["headers"]
        if not headers:
            print("等待登录超时，未抓到带登录令牌的商品搜索请求；请重新运行本脚本并完成登录。", flush=True)
            await context.close()
            return

        kept = {key: headers[key] for key in _HEADER_KEEP if key in headers}
        cookie = headers["cookie"]
        expire_at = _expire_at(cookie)
        SESSION_FILE.parent.mkdir(parents=True, exist_ok=True)
        SESSION_FILE.write_text(
            json.dumps(
                {
                    "cookie": cookie,
                    "headers": kept,
                    "expire_at": expire_at,
                    "saved_at": int(time.time()),
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        print(f"登录会话已保存到 {SESSION_FILE}", flush=True)
        if expire_at:
            print(f"预计有效期至 {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(expire_at))}", flush=True)
        await context.close()


if __name__ == "__main__":
    asyncio.run(main())
