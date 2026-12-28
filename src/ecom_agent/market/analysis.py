"""选品爆款分析：对蝉妈妈搜索结果做确定性统计，供 Agent 基于数据写分析结论。"""

from __future__ import annotations

import logging
import re
import warnings
from collections import Counter
from typing import Any

with warnings.catch_warnings():
    warnings.simplefilter("ignore", SyntaxWarning)
    import jieba

jieba.setLogLevel(logging.ERROR)

from ecom_agent.market.chanmama import (
    DAY_TYPES,
    SORT_OPTIONS,
    ChanmamaError,
    fetch_product_details,
    search_products,
)
from ecom_agent.market.douyin_detail import fetch_douyin_details

_TITLE_STOPWORDS = {
    "的",
    "了",
    "吗",
    "呢",
    "吧",
    "啊",
    "和",
    "与",
    "及",
    "或",
    "是",
    "在",
    "有",
    "为",
    "对",
    "把",
    "被",
    "给",
    "让",
    "从",
    "到",
    "就",
    "都",
    "也",
    "还",
    "很",
    "最",
    "更",
    "再",
    "又",
    "才",
    "只",
    "款",
    "个",
    "支",
    "套",
    "装",
    "级",
    "大",
    "小",
    "多",
    "新",
    "正品",
    "包邮",
    "旗舰店",
    "官方店",
    "专营店",
    "专卖店",
    "新款",
    "新款上市",
    "官方正品",
    "厂家直销",
}


def _parse_number(raw: str) -> float | None:
    text = raw.strip().lower().replace(",", "")
    if not text:
        return None
    multiplier = 1.0
    if text.endswith("w") or text.endswith("万"):
        multiplier = 10000.0
        text = text[:-1]
    try:
        return float(text) * multiplier
    except ValueError:
        return None


def parse_range(text: str) -> tuple[float | None, float | None]:
    """解析 '1w~2.5w' / '500~1000' / '30%+' 这类区间文案。"""
    raw = str(text or "").strip().replace(" ", "")
    if not raw or raw in {"--", "会员可见", "**"}:
        return None, None
    raw = raw.replace("%", "").replace("元", "")
    if raw.endswith("+"):
        low = _parse_number(raw[:-1])
        return low, None
    parts = re.split(r"[~～]", raw)
    if len(parts) == 2:
        low_text, high_text = parts
        low = _parse_number(low_text)
        high = _parse_number(high_text)
        if high is None and low is not None:
            if low_text.strip().lower().endswith(("w", "万")):
                try:
                    high = float(high_text) * 10000.0
                except ValueError:
                    high = None
        return low, high
    low = _parse_number(raw)
    return low, low


def _range_midpoint(low: float | None, high: float | None) -> float:
    if low is None and high is None:
        return -1.0
    if low is None:
        return float(high or 0)
    if high is None:
        return float(low) * 1.25
    return (float(low) + float(high)) / 2


def _band_stats(
    labels: list[str],
    parser: Any,
    *,
    sort_desc: bool = False,
) -> list[dict[str, Any]]:
    total = len(labels)
    counter = Counter(label for label in labels if label and label not in {"--", "会员可见"})
    bands: list[dict[str, Any]] = []
    for label, count in counter.items():
        low, high = parser(label)
        bands.append(
            {
                "label": label,
                "count": count,
                "share_pct": round(count / total * 100, 1) if total else 0.0,
                "sort_key": _range_midpoint(low, high) if parser is parse_range else (low or 0),
                "_sort_desc": sort_desc,
            }
        )
    if sort_desc:
        bands.sort(key=lambda item: (-float(item["sort_key"]), str(item["label"])))
    else:
        bands.sort(key=lambda item: (float(item["sort_key"]), str(item["label"])))
    for band in bands:
        band.pop("sort_key", None)
        band.pop("_sort_desc", None)
    return bands


def _price_bands(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    numeric_prices: list[float] = []
    for item in items:
        price = item.get("price")
        if isinstance(price, (int, float)) and float(price) > 0:
            numeric_prices.append(float(price))
    if not numeric_prices:
        return []
    buckets: list[tuple[str, float, float | None]] = [
        ("<10元", 0.0, 10.0),
        ("10~30元", 10.0, 30.0),
        ("30~50元", 30.0, 50.0),
        ("50~100元", 50.0, 100.0),
        ("100~300元", 100.0, 300.0),
        ("300元以上", 300.0, None),
    ]
    counts: Counter[str] = Counter()
    for price in numeric_prices:
        for label, low, high in buckets:
            if price >= low and (high is None or price < high):
                counts[label] += 1
                break
    total = len(numeric_prices)
    return [
        {"label": label, "count": counts.get(label, 0), "share_pct": round(counts.get(label, 0) / total * 100, 1)}
        for label, _, _ in buckets
        if counts.get(label, 0) > 0
    ]


def _title_keywords(titles: list[str], top_n: int = 12) -> list[dict[str, Any]]:
    """用中文分词提取跨商品标题高频词（同一标题内去重，按覆盖商品数统计）。"""
    counts: Counter[str] = Counter()
    total_titles = max(1, len([title for title in titles if title.strip()]))
    for title in titles:
        text = str(title or "").strip()
        if not text:
            continue
        tokens: set[str] = set()
        for raw in jieba.cut(text):
            token = raw.strip()
            if (
                len(token) < 2
                or token in _TITLE_STOPWORDS
                or re.fullmatch(r"[0-9%.\-~+]+", token)
            ):
                continue
            if len(token) == 1:
                continue
            tokens.add(token)
        for token in tokens:
            counts[token] += 1

    repeated = [(token, count) for token, count in counts.items() if count >= 2]
    selected = repeated if repeated else list(counts.items())
    selected.sort(key=lambda item: (-item[1], -len(item[0]), item[0]))
    return [
        {
            "keyword": phrase,
            "count": count,
            "title_coverage_pct": round(count / total_titles * 100, 1),
        }
        for phrase, count in selected[:top_n]
    ]


def _shop_stats(items: list[dict[str, Any]]) -> dict[str, Any]:
    names = [
        str(item.get("shop_name") or "").strip()
        for item in items
        if str(item.get("shop_name") or "").strip() not in {"", "--"}
    ]
    total = len(items) or 1
    counter = Counter(names)
    top_shops = [
        {"shop_name": name, "count": count, "share_pct": round(count / total * 100, 1)}
        for name, count in counter.most_common(5)
    ]
    top1_share = round(top_shops[0]["count"] / total * 100, 1) if top_shops else 0.0
    top3_count = sum(item["count"] for item in top_shops[:3])
    return {
        "sample_with_shop": len(names),
        "unique_shop_count": len(counter),
        "top_shops": top_shops,
        "top1_share_pct": top1_share,
        "top3_share_pct": round(top3_count / total * 100, 1),
    }


def _commission_share(bands: list[dict[str, Any]], threshold: float = 20.0) -> float:
    total_count = sum(int(band.get("count") or 0) for band in bands)
    if not total_count:
        return 0.0
    high_count = 0
    for band in bands:
        low, _ = parse_range(str(band.get("label") or ""))
        if low is not None and low >= threshold:
            high_count += int(band.get("count") or 0)
    return round(high_count / total_count * 100, 1)


def summarize_items(keyword: str, search_result: dict[str, Any]) -> dict[str, Any]:
    """对搜索接口返回结果做统计，不调用大模型，保证数字可核对。"""
    items = [item for item in search_result.get("items") or [] if isinstance(item, dict)]
    labels = str(search_result.get("day_type_label") or "")
    price_masked = bool(search_result.get("price_masked")) or (
        bool(items) and all(item.get("price_masked") for item in items)
    )
    sales_bands = _band_stats(
        [str(item.get("period_sales_text") or "--") for item in items],
        parse_range,
    )
    commission_bands = _band_stats(
        [str(item.get("commission_rate") or "--") for item in items],
        parse_range,
        sort_desc=True,
    )
    price_bands = _price_bands(items)
    title_keywords = _title_keywords([str(item.get("title") or "") for item in items])
    shop_stats = _shop_stats(items)

    top_products = [
        {
            "rank": item.get("rank"),
            "promotion_id": item.get("promotion_id"),
            "product_id": item.get("product_id"),
            "title": item.get("title"),
            "price_text": item.get("price_text"),
            "period_sales_text": item.get("period_sales_text"),
            "sales_amount_text": item.get("sales_amount_text"),
            "commission_rate": item.get("commission_rate"),
            "shop_name": item.get("shop_name"),
            "category": item.get("category"),
            "author_count": item.get("author_count"),
            "video_count": item.get("video_count"),
            "image": item.get("image"),
            "detail_url": item.get("detail_url"),
            "douyin_url": item.get("douyin_url"),
        }
        for item in items
    ]

    signals: list[str] = []
    if sales_bands:
        top_sales = max(sales_bands, key=lambda band: (band["count"], -len(str(band["label"]))))
        signals.append(
            f"样本中昨日销量区间「{top_sales['label']}」最多，"
            f"占 {top_sales['share_pct']}%（{top_sales['count']}/{len(items)}）"
        )
    if commission_bands:
        top_commission = commission_bands[0]
        high_share = _commission_share(commission_bands, 20.0)
        signals.append(
            f"佣金占比最高档为「{top_commission['label']}」，占 {top_commission['share_pct']}%；"
            f"佣金 20% 及以上的商品占 {high_share}%"
        )
    if title_keywords:
        top_words = "、".join(
            f"{item['keyword']}({item['count']})" for item in title_keywords[:5]
        )
        signals.append(f"标题高频词（括号内为覆盖商品数）：{top_words}")
    if shop_stats["sample_with_shop"]:
        signals.append(
            f"样本覆盖 {shop_stats['unique_shop_count']} 家店铺，"
            f"TOP1 店铺占比 {shop_stats['top1_share_pct']}%，TOP3 店铺合计占比 {shop_stats['top3_share_pct']}%"
        )
    price_notice = ""
    if price_masked:
        price_notice = (
            "当前蝉妈妈账号为普通会员，竞品价格字段被打码为「会员可见」，"
            "因此本报告没有计算价格带，也不能据此给出具体定价数值；"
            "如需价格带分析，需要升级会员权限后重新统计。"
        )
        signals.append("竞品价格被蝉妈妈普通会员权限隐藏，价格带未计算")
    elif price_bands:
        signals.append(
            "价格带有数据，最高占比档位："
            + max(price_bands, key=lambda band: band["count"])["label"]
        )

    return {
        "ok": True,
        "keyword": keyword,
        "scope": {
            "rank_by": f"{labels or DAY_TYPES.get(int(search_result.get('day_type') or 1), '昨天')}销量",
            "sort": search_result.get("sort") or "sales_desc",
            "day_type": search_result.get("day_type") or 1,
            "day_type_label": labels or DAY_TYPES.get(1, "昨天"),
            "sample_size": len(items),
            "market_total": int(search_result.get("total") or 0),
        },
        "price_visible": not price_masked and bool(price_bands),
        "price_notice": price_notice,
        "stats": {
            "sales_bands": sales_bands,
            "commission_bands": commission_bands,
            "high_commission_share_pct": _commission_share(commission_bands),
            "price_bands": price_bands,
            "shop_stats": shop_stats,
            "title_keywords": title_keywords,
        },
        "signals": signals,
        "top_products": top_products,
    }


def analyze_hot_products(
    keyword: str,
    sort: str = "sales_desc",
    day_type: int = 1,
    limit: int = 10,
    include_details: bool = True,
    detail_limit: int = 3,
) -> dict[str, Any]:
    """搜索 + 统计 + 可选抓取前几个商品详情，供选品爆款工具直接调用。"""
    keyword = keyword.strip()
    if not keyword:
        raise ValueError("关键词不能为空")
    if sort not in SORT_OPTIONS:
        raise ValueError(f"不支持的排序方式：{sort}")
    if day_type not in DAY_TYPES:
        raise ValueError(f"不支持的时间范围：{day_type}")
    limit = max(3, min(int(limit), 20))
    detail_limit = max(0, min(int(detail_limit), min(5, limit)))

    search_result = search_products(
        keyword=keyword,
        sort=sort,
        day_type=day_type,
        page=1,
        size=limit,
    )
    payload = summarize_items(keyword, search_result)
    payload["details"] = []
    payload["detail_error"] = ""

    if not include_details or detail_limit <= 0:
        return payload

    items = [
        item
        for item in search_result.get("items") or []
        if isinstance(item, dict) and item.get("promotion_id")
    ][:detail_limit]
    if not items:
        return payload

    selected = [
        {
            "promotion_id": item.get("promotion_id"),
            "product_id": item.get("product_id"),
            "rank": item.get("rank"),
            "title": item.get("title"),
            "price": item.get("price"),
            "price_text": item.get("price_text"),
            "period_sales_text": item.get("period_sales_text"),
            "commission_rate": item.get("commission_rate"),
            "shop_name": item.get("shop_name"),
            "category": item.get("category"),
            "url": item.get("url"),
        }
        for item in items
    ]

    douyin_map: dict[str, dict[str, Any]] = {}
    douyin_error = ""
    candidates = [
        {
            "promotion_id": item.get("promotion_id"),
            "product_id": item.get("product_id"),
            "url": item.get("url"),
            "title": item.get("title"),
        }
        for item in items
        if item.get("product_id")
    ]
    if candidates:
        try:
            douyin_map = fetch_douyin_details(candidates)
        except Exception as exc:  # 抖音详情失败不影响榜单统计
            douyin_error = f"抖音详情抓取失败：{exc}"

    try:
        details = fetch_product_details(selected)
    except ChanmamaError as exc:
        payload["detail_error"] = f"蝉妈妈详情抓取失败：{exc}"
        details = []
    except Exception as exc:  # noqa: BLE001 - 单次详情异常不影响榜单统计
        payload["detail_error"] = f"蝉妈妈详情抓取失败：{exc}"
        details = []

    summaries: list[dict[str, Any]] = []
    for detail in details:
        promotion_id = str(detail.get("promotion_id") or "")
        dy = douyin_map.get(promotion_id) or {}
        summaries.append(
            {
                "rank": detail.get("rank"),
                "promotion_id": promotion_id,
                "title": detail.get("title") or "",
                "shop_name": detail.get("shop_name") or "--",
                "yesterday_sales_text": detail.get("yesterday_sales_text") or "--",
                "month_volume_text": detail.get("month_volume_text") or "--",
                "commission_rate": detail.get("commission_rate") or "--",
                "good_ratio_text": detail.get("good_ratio_text") or "--",
                "comment_count": detail.get("comment_count") or 0,
                "services_text": detail.get("services_text") or "--",
                "category": detail.get("category") or "--",
                "brand": detail.get("brand") or "--",
                "params": dy.get("douyin_params") or [],
                "gallery_preview": (dy.get("douyin_gallery_images") or [])[:2],
                "detail_image_count": len(dy.get("douyin_detail_images") or []),
                "douyin_error": dy.get("error") or douyin_error or detail.get("error") or "",
            }
        )
    payload["details"] = summaries
    return payload
