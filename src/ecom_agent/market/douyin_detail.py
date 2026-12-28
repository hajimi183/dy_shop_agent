"""抓取抖音商品详情页（H5，origin_type=604）的相册图、详情图、参数与简介信息。"""

from __future__ import annotations

import asyncio
import json
import os
import re
from typing import Any

from playwright.async_api import BrowserContext, Page, async_playwright


def _clean_url(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    match = re.search(r"url\(([^)]+)\)", text)
    if match:
        text = match.group(1)
    text = text.strip().strip('"').strip("'")
    if text.startswith("//"):
        text = "https:" + text
    return text if text.startswith("http") else ""


def _dedupe(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value and value not in seen:
            seen.add(value)
            result.append(value)
    return result


def _collect_texts(obj: Any, result: list[str], depth: int = 0) -> None:
    if depth > 6 or len(result) >= 12:
        return
    if isinstance(obj, dict):
        for key, value in obj.items():
            if key in {"text", "content", "desc"} and isinstance(value, str):
                text = value.strip()
                if text and text not in result:
                    result.append(text)
            else:
                _collect_texts(value, result, depth + 1)
    elif isinstance(obj, list):
        for item in obj:
            _collect_texts(item, result, depth + 1)


def _product_url(product_id: str) -> str:
    return (
        "https://haohuo.jinritemai.com/ecommerce/trade/detail/index.html"
        f"?id={product_id}&origin_type=604"
    )


def _product_id(selected: dict[str, Any]) -> str:
    product_id = str(selected.get("product_id") or "").strip()
    if product_id.isdigit():
        return product_id
    url = str(selected.get("url") or "")
    match = re.search(r"[?&]id=(\d+)", url)
    return match.group(1) if match else ""


async def _wait_and_scroll(page: Page) -> None:
    try:
        await page.wait_for_selector(
            ".product-param, .product-big-img-list__every-img, .head-figure__media-view__content",
            timeout=6000,
        )
    except Exception:
        pass
    await page.wait_for_timeout(1200)
    for _ in range(4):
        await page.mouse.wheel(0, 900)
        await page.wait_for_timeout(350)


async def _fetch_one(context: BrowserContext, selected: dict[str, Any]) -> dict[str, Any]:
    product_id = _product_id(selected)
    if not product_id:
        return {"error": "缺少抖音商品 ID"}
    url = _product_url(product_id)
    page = await context.new_page()
    api_bodies: list[str] = []

    async def on_response(response) -> None:
        if "/aweme/v2/shop/promotion/pack/h5" not in response.url:
            return
        try:
            api_bodies.append(await response.text())
        except Exception:
            pass

    page.on("response", lambda r: asyncio.create_task(on_response(r)))
    try:
        await page.goto(url, wait_until="domcontentloaded", timeout=30000)
        await _wait_and_scroll(page)
        body_text = await page.locator("body").inner_text()
        if "检测到当前环境存在安全风险" in body_text or "本页面仅限在抖店" in body_text:
            await page.reload(wait_until="domcontentloaded", timeout=30000)
            await _wait_and_scroll(page)
            body_text = await page.locator("body").inner_text()

        dom = await page.evaluate(
            """() => {
                const unwrap = (s) => {
                    const text = String(s || '');
                    const m = text.match(/url\\(["']?(.*?)["']?\\)/);
                    return m ? m[1] : text;
                };
                const gallery = Array.from(
                    document.querySelectorAll('.head-figure__media-view__content')
                ).map((el) => unwrap(getComputedStyle(el).backgroundImage || el.style.backgroundImage));
                const detail = Array.from(
                    document.querySelectorAll('.product-big-img-list__every-img')
                ).map((el) => el.currentSrc || el.src);
                const params = Array.from(
                    document.querySelectorAll('.product-param__params__content__item__content__row')
                ).map((row) => {
                    const keyEl = row.querySelector('.product-param__params__content__item__content__row__key');
                    const valueEl = row.querySelector('.product-param__params__content__item__content__row__value');
                    return {
                        key: (keyEl ? keyEl.innerText : '').trim(),
                        value: (valueEl ? valueEl.innerText : '').replace(/\\s+/g, ' ').trim(),
                    };
                }).filter((item) => item.key);
                return {
                    gallery,
                    detail,
                    params,
                    bodyText: (document.body.innerText || '').slice(0, 1200),
                };
            }"""
        )
    except Exception as exc:
        return {"error": str(exc)[:200], "douyin_url": url}
    finally:
        await page.close()

    api_data: dict[str, Any] = {}
    if api_bodies:
        try:
            payload = json.loads(api_bodies[-1])
            promotion = payload.get("promotion_h5")
            if isinstance(promotion, dict):
                api_data = promotion
        except (TypeError, ValueError):
            api_data = {}

    basic = api_data.get("basic_info_data")
    basic = basic if isinstance(basic, dict) else {}
    title_info = basic.get("title_info")
    title_info = title_info if isinstance(title_info, dict) else {}
    price_info = basic.get("price_info")
    price_info = price_info if isinstance(price_info, dict) else {}
    price_node = price_info.get("price")
    price_node = price_node if isinstance(price_node, dict) else {}
    min_price = str(price_node.get("min_price") or "").strip()

    head = api_data.get("head_figure_data")
    head = head if isinstance(head, dict) else {}
    gallery: list[str] = []
    for media in head.get("media_list") or []:
        if not isinstance(media, dict):
            continue
        for entry in media.get("content_list") or []:
            if isinstance(entry, dict):
                gallery.append(_clean_url(entry.get("url")))
    gallery = _dedupe(gallery + [_clean_url(x) for x in (dom.get("gallery") or [])])

    detail_images = _dedupe([_clean_url(x) for x in (dom.get("detail") or [])])

    params: list[dict[str, str]] = []
    for row in dom.get("params") or []:
        if not isinstance(row, dict):
            continue
        key = str(row.get("key") or "").strip()
        value = str(row.get("value") or "").strip()
        if key and value:
            params.append({"key": key, "value": value})

    support = api_data.get("product_support_info_data")
    support = support if isinstance(support, dict) else {}
    safety = support.get("safety_content")
    safety = safety if isinstance(safety, dict) else {}
    services: list[str] = []
    for item in safety.get("safety_popup_content") or []:
        if isinstance(item, dict):
            title = str(item.get("title") or "").strip()
            if title and title not in services and "本商品享受" not in title:
                services.append(title)

    logistics_texts: list[str] = []
    _collect_texts(support.get("logistics_content"), logistics_texts)
    logistics = [text for text in logistics_texts if text not in {"物流"}]

    shop_info = api_data.get("shop_info")
    shop_info = shop_info if isinstance(shop_info, dict) else {}
    shop_basic = shop_info.get("basic_info")
    shop_basic = shop_basic if isinstance(shop_basic, dict) else {}
    shop_name = str(shop_basic.get("shop_name") or "").strip()

    comment_data = api_data.get("comment_data")
    comment_data = comment_data if isinstance(comment_data, dict) else {}
    good_comment = comment_data.get("good_comment")
    good_comment = good_comment if isinstance(good_comment, dict) else {}
    title_bar = good_comment.get("title_bar")
    title_bar = title_bar if isinstance(title_bar, dict) else {}
    comment_count = title_bar.get("sum")
    try:
        comment_count_int = int(comment_count) if comment_count is not None else 0
    except (TypeError, ValueError):
        comment_count_int = 0
    comment_samples: list[str] = []
    comment_preview: list[dict[str, str]] = []
    for comment in good_comment.get("comment_list") or []:
        if not isinstance(comment, dict):
            continue
        content = str(comment.get("content") or "").strip()
        name = str(comment.get("name") or "").strip() or "匿名用户"
        if content and content not in comment_samples:
            comment_samples.append(content)
            comment_preview.append({"name": name, "content": content})
        if len(comment_samples) >= 10:
            break

    title = str(title_info.get("title") or "").strip() or str(selected.get("title") or "").strip()
    if min_price and min_price not in {"?", "-", "0"}:
        price_text = f"¥{min_price}"
    else:
        price_text = "需抖音APP查看"

    params_text = "；".join(f"{item['key']}：{item['value']}" for item in params)
    services_text = "、".join(services)
    logistics_text = "；".join(logistics)

    return {
        "douyin_url": url,
        "douyin_title": title,
        "douyin_price_text": price_text,
        "douyin_gallery_images": gallery,
        "douyin_detail_images": detail_images,
        "douyin_params": params,
        "douyin_params_text": params_text,
        "douyin_services": services,
        "douyin_services_text": services_text,
        "douyin_logistics_text": logistics_text,
        "douyin_shop_name": shop_name,
        "douyin_comment_count": comment_count_int,
        "douyin_comments": comment_samples,
        "douyin_comment_preview": comment_preview,
        "douyin_intro_text": params_text or "暂无产品参数",
    }


async def _run(
    items: list[tuple[str, dict[str, Any]]], concurrency: int
) -> dict[str, dict[str, Any]]:
    async with async_playwright() as p:
        browser = await p.chromium.launch(
            channel=os.getenv("MARKET_BROWSER_CHANNEL", "msedge"),
            headless=True,
        )
        semaphore = asyncio.Semaphore(concurrency)

        async def worker(key: str, selected: dict[str, Any]) -> tuple[str, dict[str, Any]]:
            async with semaphore:
                context = await browser.new_context(
                    viewport={"width": 1360, "height": 900},
                    locale="zh-CN",
                )
                try:
                    return key, await _fetch_one(context, selected)
                finally:
                    await context.close()

        try:
            pairs = await asyncio.gather(*(worker(key, item) for key, item in items))
        finally:
            await browser.close()
    return dict(pairs)


def fetch_douyin_details(selected_items: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    unique: list[tuple[str, dict[str, Any]]] = []
    seen: set[str] = set()
    for item in selected_items:
        if not isinstance(item, dict):
            continue
        key = str(item.get("promotion_id") or item.get("product_id") or "").strip()
        if not key or key in seen:
            continue
        seen.add(key)
        unique.append((key, item))
    if not unique:
        return {}
    concurrency = max(1, min(int(os.getenv("MARKET_DOUYIN_CONCURRENCY", "3")), 5))
    return asyncio.run(_run(unique, concurrency))
