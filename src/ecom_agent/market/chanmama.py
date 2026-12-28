"""蝉妈妈商品搜索接口客户端：直接调用 HTTP 接口并解密响应，不依赖浏览器。"""

from __future__ import annotations

import base64
import gzip
import json
import os
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
from Crypto.Cipher import AES
from Crypto.Util.Padding import unpad

SEARCH_URL = "https://api-service.chanmama.com/v6/product/search"
DETAIL_INFO_URL = "https://api-service.chanmama.com/v1/home/product/info"
OVERVIEW_URL = "https://api-service.chanmama.com/v1/product/new/overview"
DEFAULT_SESSION_FILE = Path.home() / ".ecom_agent" / "chanmama-session.json"
DEFAULT_DECRYPT_KEY = b"Kj7pQr4Df8s6tXbW"

SORT_OPTIONS: dict[str, tuple[str, str]] = {
    "sales_desc": ("duration_volume", "desc"),
    "sales_asc": ("duration_volume", "asc"),
    "price_asc": ("price", "asc"),
    "price_desc": ("price", "desc"),
}
DAY_TYPES = {1: "昨天", 7: "近7天", 30: "近30天"}

_BASE_PAYLOAD: dict[str, Any] = {
    "multi_category_id": "-1",
    "keyword": "",
    "page": 1,
    "size": 20,
    "sort": "duration_volume",
    "day_type": 1,
    "fans_gender": 0,
    "fans_age": "",
    "fans_province": "",
    "order_gender": 0,
    "order_age": "",
    "order_city": [""],
    "price": "",
    "platform": "jinritemai",
    "shipments_province": "",
    "expr_score": "",
    "services_labels": "",
    "is_free_mail": 0,
    "has_coupon": 0,
    "mulit_commission_rate": "",
    "has_jx_commission": 0,
    "has_commission": 0,
    "duration_volume": "",
    "duration_pv_count": "",
    "duration_author_count": "",
    "good_comment_rate": "",
    "bring_author_id": "",
    "bring_author_nickname": "",
    "bring_brand_code": "",
    "bring_brand_name": "",
    "most_volume": -1,
    "most_aweme_volume": 0,
    "most_live_volume": 0,
    "most_other_volume": 0,
    "channel": -1,
    "is_new_product": 0,
    "global_purchase": 0,
    "order_by": "desc",
    "cal_day30_volume_trend": 0,
    "is_low_price": 0,
    "is_price_40_plus": 0,
    "industry_efficacy": "",
    "industry_ingredients": "",
    "industry_people": "",
    "industry_scene": "",
    "industry_selling": "",
    "industry_packaging": "",
    "industry_color": "",
    "industry_spec": "",
    "industry_style": "",
    "industry_kind": "",
    "industry_new_time": "",
    "industry_fabric": "",
    "industry_pattern": "",
    "industry_craft": "",
    "industry_function": "",
    "industry_taste": "",
    "industry_place_origin": "",
    "is_match_category": 0,
}


class ChanmamaError(RuntimeError):
    """蝉妈妈接口调用失败。"""


class ChanmamaAuthError(ChanmamaError):
    """蝉妈妈登录态缺失或已过期。"""


def session_file() -> Path:
    return Path(os.getenv("CHANMAMA_SESSION_FILE", str(DEFAULT_SESSION_FILE))).expanduser()


def load_session() -> dict[str, Any]:
    path = session_file()
    if not path.exists():
        raise ChanmamaAuthError(
            f"未找到蝉妈妈登录会话 {path}，请先运行 deploy/chanmama_login.py 扫码登录"
        )
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ChanmamaAuthError(f"蝉妈妈登录会话文件无法读取：{exc}") from exc
    if not isinstance(data, dict) or not data.get("cookie"):
        raise ChanmamaAuthError("蝉妈妈登录会话不完整，请重新登录")
    return data


def _decrypt(data: str) -> Any:
    key = os.getenv("CHANMAMA_DECRYPT_KEY", "").encode() or DEFAULT_DECRYPT_KEY
    raw = base64.b64decode(data)
    decrypted = unpad(AES.new(key, AES.MODE_ECB).decrypt(raw), AES.block_size)
    return json.loads(gzip.decompress(decrypted).decode("utf-8"))


def _clean(value: Any) -> str:
    if value is None:
        return ""
    text = str(value).strip()
    if text in {"-", "**", "None", "null"}:
        return ""
    return text


def _extract_price(item: dict[str, Any]) -> tuple[float | str | None, bool]:
    price = item.get("price")
    try:
        number = float(price) if price is not None else 0.0
    except (TypeError, ValueError):
        number = 0.0
    if number > 0:
        return round(number, 2), False
    for key in ("trade_price_text", "sku_union_price_text", "price_text"):
        text = _clean(item.get(key))
        if text:
            return text, False
    masked = any(
        str(item.get(key) or "").strip() == "**"
        for key in ("trade_price_text", "sku_union_price_text")
    )
    return None, masked


def _product_id(url: str) -> str:
    match = re.search(r"[?&]id=(\d+)", url)
    return match.group(1) if match else ""


def _category(item: dict[str, Any]) -> str:
    category = item.get("v11_category")
    if not isinstance(category, dict):
        return ""
    parts = [category.get("big"), category.get("first"), category.get("second"), category.get("third"), category.get("fourth")]
    return " / ".join(str(part) for part in parts if part)


def _count(value: Any) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return 0
    return number if number > 0 else 0


def _detail_url(promotion_id: str) -> str:
    return f"https://www.chanmama.com/promotionRank/{promotion_id}.html" if promotion_id else ""


def public_douyin_url(url: str) -> str:
    if not url:
        return ""
    if "origin_type=" in url:
        return re.sub(r"([?&])origin_type=[^&]*", r"\1origin_type=604", url)
    return url + ("&" if "?" in url else "?") + "origin_type=604"


def normalize_item(item: dict[str, Any], rank: int) -> dict[str, Any]:
    url = str(item.get("url") or item.get("dy_url") or "")
    promotion_id = str(item.get("promotion_id") or "").strip()
    price, masked = _extract_price(item)
    if price is None:
        price_text = "会员可见" if masked else "--"
    elif isinstance(price, (int, float)):
        price_text = f"¥{price:g}"
    else:
        price_text = str(price)
    return {
        "rank": rank,
        "product_id": _product_id(url),
        "promotion_id": promotion_id,
        "detail_url": _detail_url(promotion_id),
        "title": str(item.get("title") or "").strip(),
        "price": price,
        "price_text": price_text,
        "price_masked": masked,
        "period_sales_text": _clean(item.get("duration_volume_text")) or "--",
        "sales_amount_text": _clean(item.get("duration_amount_text")) or "--",
        "total_sales_text": _clean(item.get("sales_text")) or "--",
        "commission_rate": _clean(item.get("duration_product_rate_text"))
        or _clean(item.get("jx_commission_rate"))
        or "--",
        "live_sales_text": _clean(item.get("duration_live_volume_text")) or "--",
        "video_sales_text": _clean(item.get("duration_aweme_volume_text")) or "--",
        "card_sales_text": _clean(item.get("duration_other_volume_text")) or "--",
        "author_count": _count(item.get("duration_author_count")),
        "video_count": _count(item.get("duration_video_count")),
        "shop_name": str(item.get("shop_name") or "").strip() or "--",
        "category": _category(item),
        "image": str(item.get("image") or ""),
        "url": url,
        "douyin_url": public_douyin_url(url),
    }


def search_products(
    keyword: str,
    sort: str = "sales_desc",
    day_type: int = 1,
    page: int = 1,
    size: int = 20,
) -> dict[str, Any]:
    keyword = keyword.strip()
    if not keyword:
        raise ChanmamaError("关键词不能为空")
    if sort not in SORT_OPTIONS:
        raise ChanmamaError(f"不支持的排序方式：{sort}")
    if day_type not in DAY_TYPES:
        raise ChanmamaError(f"不支持的时间范围：{day_type}")
    page = max(1, int(page))
    size = max(1, min(int(size), 50))

    session = load_session()
    api_sort, order_by = SORT_OPTIONS[sort]
    payload = dict(_BASE_PAYLOAD)
    payload.update(
        keyword=keyword,
        page=page,
        size=size,
        sort=api_sort,
        order_by=order_by,
        day_type=day_type,
    )
    headers = dict(session.get("headers") or {})
    headers["cookie"] = str(session["cookie"])
    headers.setdefault("content-type", "application/json;charset=UTF-8")

    try:
        response = httpx.post(
            SEARCH_URL, json=payload, headers=headers, timeout=30
        )
        response.raise_for_status()
        body = response.json()
    except httpx.HTTPError as exc:
        raise ChanmamaError(f"请求蝉妈妈接口失败：{exc}") from exc
    except ValueError as exc:
        raise ChanmamaError("蝉妈妈接口返回了非 JSON 响应") from exc

    err_code = body.get("errCode") if isinstance(body, dict) else None
    err_msg = str(body.get("errMsg") or "") if isinstance(body, dict) else ""
    if (
        err_code == 40004
        or "未登录" in err_msg
        or "重新登录" in err_msg
        or "另一个设备登录" in err_msg
        or "其他设备登录" in err_msg
    ):
        raise ChanmamaAuthError(
            f"蝉妈妈登录态已失效（可能账号在另一设备登录），"
            f"请运行 deploy/chanmama_login.py 重新扫码登录：{err_msg or err_code}"
        )
    if err_code != 0:
        if "权限不足" in err_msg:
            raise ChanmamaError(
                "蝉妈妈接口权限不足：当前登录账号为普通会员，仅支持「昨天」范围；"
                "近 7 天/近 30 天需会员权限"
            )
        raise ChanmamaError(f"蝉妈妈接口错误：{err_msg or err_code}")

    data = body.get("data")
    if isinstance(data, dict) and data.get("is_encrypt") and isinstance(data.get("data"), str):
        data = _decrypt(data["data"])
    if not isinstance(data, dict):
        raise ChanmamaError("蝉妈妈接口返回结构异常")

    raw_items = data.get("list") or []
    items = [
        normalize_item(item, page * size - size + index + 1)
        for index, item in enumerate(raw_items)
        if isinstance(item, dict)
    ]
    raw_page_info = data.get("page_info")
    page_info: dict[str, Any] = raw_page_info if isinstance(raw_page_info, dict) else {}
    return {
        "ok": True,
        "keyword": keyword,
        "sort": sort,
        "day_type": day_type,
        "day_type_label": DAY_TYPES[day_type],
        "page": int(page_info.get("page") or page),
        "size": int(page_info.get("size") or size),
        "total": int(page_info.get("totalCount") or 0),
        "total_pages": int(page_info.get("totalPage") or 0),
        "price_masked": bool(items) and all(item["price_masked"] for item in items),
        "count": len(items),
        "items": items,
    }


def _session_headers(session: dict[str, Any]) -> dict[str, str]:
    headers = {str(key): str(value) for key, value in (session.get("headers") or {}).items()}
    headers["cookie"] = str(session["cookie"])
    headers.setdefault("content-type", "application/json;charset=UTF-8")
    return headers


def _check_response_body(body: Any, context: str) -> dict[str, Any]:
    if not isinstance(body, dict):
        raise ChanmamaError(f"{context}返回结构异常")
    code = body.get("errCode")
    message = str(body.get("errMsg") or "")
    if code not in (0, "0", None):
        if (
            code == 40004
            or "未登录" in message
            or "重新登录" in message
            or "另一个设备登录" in message
            or "其他设备登录" in message
        ):
            raise ChanmamaAuthError(
                f"蝉妈妈登录态已失效（可能账号在另一设备登录），"
                f"请运行 deploy/chanmama_login.py 重新扫码登录：{message or code}"
            )
        if "权限不足" in message:
            raise ChanmamaError(f"{context}权限不足：{message}")
        raise ChanmamaError(f"{context}错误：{message or code}")
    data = body.get("data")
    if isinstance(data, dict) and data.get("is_encrypt") and isinstance(data.get("data"), str):
        data = _decrypt(data["data"])
    if not isinstance(data, dict):
        raise ChanmamaError(f"{context}返回结构异常")
    return data


def _clean_image_url(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    if text.startswith('"') and text.endswith('"'):
        try:
            text = str(json.loads(text))
        except ValueError:
            text = text.strip('"')
    elif text.startswith("'") and text.endswith("'"):
        text = text[1:-1]
    return text if text.startswith("http") else ""


def _format_timestamp(value: Any) -> str:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return ""
    if number <= 0:
        return ""
    return datetime.fromtimestamp(number).strftime("%Y-%m-%d")


def _ratio_text(value: Any) -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "--"
    return f"{number:.2f}%" if number > 0 else "--"


def _detail_price(product: dict[str, Any], selected: dict[str, Any]) -> tuple[float | str | None, str, bool]:
    price, masked = _extract_price(product)
    list_price = selected.get("price")
    list_text = str(selected.get("price_text") or "").strip()
    if list_text and list_text not in {"会员可见", "--", "**"} and (price is None or masked):
        return list_price if isinstance(list_price, (int, float, str)) else None, list_text, False
    if price is None:
        return None, ("会员可见" if masked else "--"), masked
    if isinstance(price, (int, float)):
        return price, f"¥{price:g}", False
    return price, str(price), False


def fetch_product_detail(selected: dict[str, Any]) -> dict[str, Any]:
    promotion_id = str(selected.get("promotion_id") or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_-]{8,80}", promotion_id):
        raise ChanmamaError("promotion_id 格式不正确")
    session = load_session()
    headers = _session_headers(session)

    try:
        response = httpx.get(
            DETAIL_INFO_URL,
            params={"promotion_id": promotion_id},
            headers=headers,
            timeout=30,
        )
        response.raise_for_status()
        info_data = _check_response_body(response.json(), "蝉妈妈商品详情接口")
    except httpx.HTTPError as exc:
        raise ChanmamaError(f"请求蝉妈妈详情接口失败：{exc}") from exc
    except ValueError as exc:
        raise ChanmamaError("蝉妈妈详情接口返回了非 JSON 响应") from exc

    product = info_data.get("product")
    if not isinstance(product, dict):
        raise ChanmamaError("蝉妈妈详情接口缺少商品数据")
    new_data = info_data.get("new")
    new_data = new_data if isinstance(new_data, dict) else {}

    overview: dict[str, Any] = {}
    try:
        end_date = date.today() - timedelta(days=1)
        start_date = end_date - timedelta(days=29)
        ov_resp = httpx.get(
            OVERVIEW_URL,
            params={
                "promotion_id": promotion_id,
                "start_date": start_date.isoformat(),
                "end_date": end_date.isoformat(),
            },
            headers=headers,
            timeout=30,
        )
        if ov_resp.status_code == 200:
            ov_body = ov_resp.json()
            if isinstance(ov_body, dict) and ov_body.get("errCode") == 40004:
                raise ChanmamaAuthError("蝉妈妈登录态已失效，请重新登录")
            if isinstance(ov_body, dict) and ov_body.get("errCode") in (0, "0", None):
                ov_data = ov_body.get("data")
                if isinstance(ov_data, dict) and ov_data.get("is_encrypt") and isinstance(ov_data.get("data"), str):
                    ov_data = _decrypt(ov_data["data"])
                if isinstance(ov_data, dict):
                    overview = ov_data
    except httpx.HTTPError:
        overview = {}

    images: list[str] = []
    for raw_image in product.get("images") or []:
        image = _clean_image_url(raw_image)
        if image and image not in images:
            images.append(image)
    cover = _clean_image_url(product.get("image")) or (images[0] if images else "")
    if cover and cover not in images:
        images.insert(0, cover)

    price, price_text, price_masked = _detail_price(product, selected)
    url = str(product.get("url") or product.get("short_url") or selected.get("url") or "")
    services_raw = product.get("services_label_array") or new_data.get("services_label_array") or []
    services = [str(item) for item in services_raw if item] if isinstance(services_raw, list) else []

    shop_rating = product.get("shop_expr_score")
    try:
        rating_number = float(shop_rating) if shop_rating is not None else 0.0
    except (TypeError, ValueError):
        rating_number = 0.0
    shop_rating_text = f"{rating_number:.1f}" if rating_number > 0 else "--"

    return {
        "promotion_id": promotion_id,
        "product_id": _product_id(url) or str(selected.get("product_id") or ""),
        "rank": selected.get("rank"),
        "title": str(product.get("title") or selected.get("title") or "").strip(),
        "price": price,
        "price_text": price_text,
        "price_masked": price_masked,
        "images": images,
        "cover": cover,
        "shop_name": str(product.get("shop_name") or selected.get("shop_name") or "--").strip() or "--",
        "shop_rating": shop_rating_text,
        "shop_icon": _clean_image_url(product.get("shop_icon")),
        "category": str(
            product.get("v11_category_text")
            or product.get("dy_official_category_text")
            or selected.get("category")
            or "--"
        ).strip()
        or "--",
        "brand": str(product.get("brand_name") or "").strip() or "--",
        "first_available": _format_timestamp(new_data.get("first_available")) or "--",
        "services": services,
        "services_text": "、".join(services) if services else "--",
        "yesterday_sales_text": _clean(selected.get("period_sales_text")) or "--",
        "month_volume_text": _clean(product.get("day30_volume_text")) or "--",
        "month_amount_text": _clean(overview.get("total_amount_text")) or "--",
        "total_volume_text": _clean(product.get("history_total_volume_text")) or "--",
        "month_view_count": _count(overview.get("view_count")) or _count(product.get("pv_count")),
        "related_author": _count(overview.get("related_author")),
        "related_aweme": _count(overview.get("related_aweme")),
        "good_ratio_text": _ratio_text(product.get("good_ratio")),
        "comment_count": _count(product.get("comment_num")) or _count(product.get("comment_count")),
        "order_count": _count(product.get("order_count")),
        "commission_rate": _clean(selected.get("commission_rate")) or "--",
        "url": url,
        "douyin_url": public_douyin_url(url),
        "detail_url": _detail_url(promotion_id),
    }


def fetch_product_details(selected_items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    unique: list[dict[str, Any]] = []
    seen: set[str] = set()
    for raw in selected_items[:20]:
        if not isinstance(raw, dict):
            continue
        promotion_id = str(raw.get("promotion_id") or "").strip()
        if not promotion_id or promotion_id in seen:
            continue
        if not re.fullmatch(r"[A-Za-z0-9_-]{8,80}", promotion_id):
            raise ChanmamaError(f"promotion_id 格式不正确：{promotion_id[:30]}")
        seen.add(promotion_id)
        item = dict(raw)
        item["promotion_id"] = promotion_id
        unique.append(item)
    if not unique:
        raise ChanmamaError("没有选择可抓取的商品")

    def work(item: dict[str, Any]) -> dict[str, Any]:
        promotion_id = str(item["promotion_id"])
        try:
            return fetch_product_detail(item)
        except ChanmamaAuthError:
            raise
        except ChanmamaError as exc:
            return {
                "promotion_id": promotion_id,
                "product_id": str(item.get("product_id") or ""),
                "rank": item.get("rank"),
                "title": str(item.get("title") or ""),
                "detail_url": _detail_url(promotion_id),
                "error": str(exc),
            }

    with ThreadPoolExecutor(max_workers=min(4, len(unique))) as pool:
        futures = [pool.submit(work, item) for item in unique]
        return [future.result() for future in futures]
