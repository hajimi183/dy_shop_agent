"""市场分析工具：通过 8932 市场数据服务查询蝉妈妈榜单并返回爆款统计。"""

from __future__ import annotations

import os
from typing import Any, Literal

import httpx
from langchain_core.tools import tool
from pydantic import BaseModel, Field

MARKET_SERVICE_URL = os.getenv("CHANMAMA_SERVICE_URL", "http://127.0.0.1:8932").rstrip("/")


class MarketHotProductsInput(BaseModel):
    keyword: str = Field(
        min_length=1,
        max_length=100,
        description="要分析的市场关键词，例如「扳手」「保温杯」等",
    )
    sort: Literal["sales_desc", "sales_asc", "price_asc", "price_desc"] = Field(
        default="sales_desc",
        description="排序方式，默认按销量从高到低；做选品爆款分析优先用 sales_desc",
    )
    limit: int = Field(
        default=10,
        ge=3,
        le=20,
        description="分析榜单样本数量，默认 10，最多 20",
    )
    include_details: bool = Field(
        default=True,
        description="是否抓取前几个热销商品的详情（产品参数等）；默认开启，设为 false 更快",
    )
    detail_limit: int = Field(
        default=3,
        ge=0,
        le=5,
        description="抓取详情的热销商品数量，默认 3，最多 5",
    )


@tool("market_hot_products", args_schema=MarketHotProductsInput)
async def market_hot_products(
    keyword: str,
    sort: str = "sales_desc",
    limit: int = 10,
    include_details: bool = True,
    detail_limit: int = 3,
) -> dict[str, Any]:
    """查询抖音电商市场关键词销量榜，并返回代码预先统计好的爆款特征数据。

    返回值包含：
    - scope：关键词、榜单口径（默认「昨天销量」）、市场命中总数、样本数量
    - stats.sales_bands：昨日销量区间分布
    - stats.commission_bands / high_commission_share_pct：佣金档位分布、20%+ 佣金占比
    - stats.shop_stats：参与店铺数、TOP 店铺集中度
    - stats.title_keywords：标题高频词及覆盖商品数
    - stats.price_bands：价格带分布（普通会员价格被打码时为空，同时给出 price_notice）
    - signals：由代码算出的确定性事实，可直接引用
    - top_products：榜单 Top 商品列表
    - details：前 N 个热销商品详情摘要（含产品参数、主图预览、评价数等）

    注意：蝉妈妈普通会员仅支持「昨天」且竞品价格打码；不要编造价格或销量。
    """
    params: dict[str, Any] = {
        "keyword": keyword,
        "sort": sort,
        "day_type": 1,
        "limit": limit,
        "include_details": include_details,
        "detail_limit": detail_limit,
    }
    try:
        async with httpx.AsyncClient(
            base_url=MARKET_SERVICE_URL,
            timeout=120,
            trust_env=False,
        ) as client:
            response = await client.get("/api/analysis/hot-products", params=params)
    except httpx.TimeoutException:
        return {
            "ok": False,
            "error_type": "timeout",
            "message": "市场数据服务响应超时，请稍后重试或减少 detail_limit",
        }
    except httpx.HTTPError as exc:
        return {
            "ok": False,
            "error_type": "service_unavailable",
            "message": f"无法连接市场数据服务（{MARKET_SERVICE_URL}）：{exc}",
        }

    try:
        payload = response.json()
    except ValueError:
        return {
            "ok": False,
            "error_type": "invalid_response",
            "message": f"市场数据服务返回非 JSON 响应：HTTP {response.status_code}",
        }
    if response.status_code >= 400 or not payload.get("ok"):
        code = str(payload.get("code") or "")
        message = str(payload.get("message") or f"市场数据服务返回 HTTP {response.status_code}")
        return {
            "ok": False,
            "error_type": "login_required" if code == "login_required" or response.status_code == 401 else code or "upstream_error",
            "message": message,
        }
    return payload


class MarketHotProductNegativeReviewsInput(BaseModel):
    keyword: str = Field(
        min_length=1,
        max_length=50,
        description="要分析的热销商品关键词，例如「扳手」「书本」；工具会取商城按销量排序的第 1 个商品",
    )
    count: int = Field(
        default=10,
        ge=1,
        le=30,
        description="需要返回的差评条数，默认 10，最多 30",
    )
    force_refresh: bool = Field(
        default=False,
        description="是否忽略本地数据库缓存、强制重新用 ADB 手机脚本采集；默认 false，缓存存在时直接读数据库",
    )


@tool("market_hot_product_negative_reviews", args_schema=MarketHotProductNegativeReviewsInput)
async def market_hot_product_negative_reviews(
    keyword: str,
    count: int = 10,
    force_refresh: bool = False,
) -> dict[str, Any]:
    """获取抖音商城某关键词「销量排序第 1 个热销商品」的差评列表，优先读本地数据库缓存。

    数据流：
    - 第一次查询（数据库没有该关键词）：调用 ADB 手机脚本搜索关键词 → 销量排序 → 打开第 1 个商品
      → 商品评价 → 差评 → 采集前 count 条，保存 CSV 并写入本地 SQLite 数据库（耗时可能 1~3 分钟）
    - 第二次查询相同关键词：直接读数据库缓存，返回 from_cache=true，不再操作手机
    - force_refresh=true：忽略缓存重新用 ADB 采集并覆盖该关键词缓存

    返回字段：
    - keyword / product_scope：分析对象（抖音商城销量第 1 个商品）
    - requested_count / count / cached_count：请求条数、实际返回条数、数据库缓存总数
    - from_cache / cache_hit / partial_cache / cache_note：是否命中缓存及说明
    - collected_at：采集时间
    - reviews：差评列表（user 用户名、time 时间、spec 已购规格、content 评价内容、views 浏览、useful 有用）
    - csv_path：导出的 CSV 文件路径
    - 失败时返回 ok=false、error_type、message（如未检测到安卓设备、脚本失败等）

    仅采集差评列表原始数据，不做编造；如果返回 ok=false 请如实告知用户原因。
    """
    body = {
        "keyword": keyword,
        "count": count,
        "force_refresh": force_refresh,
    }
    try:
        async with httpx.AsyncClient(
            base_url=MARKET_SERVICE_URL,
            timeout=660,
            trust_env=False,
        ) as client:
            response = await client.post("/api/reviews/negative", json=body)
    except httpx.TimeoutException:
        return {
            "ok": False,
            "error_type": "timeout",
            "message": "ADB 采集或服务响应超时，请检查手机页面是否卡住后重试",
        }
    except httpx.HTTPError as exc:
        return {
            "ok": False,
            "error_type": "service_unavailable",
            "message": f"无法连接市场数据服务（{MARKET_SERVICE_URL}）：{exc}",
        }

    try:
        payload = response.json()
    except ValueError:
        return {
            "ok": False,
            "error_type": "invalid_response",
            "message": f"市场数据服务返回非 JSON 响应：HTTP {response.status_code}",
        }
    if response.status_code >= 400 or not payload.get("ok"):
        code = str(payload.get("code") or "")
        message = str(payload.get("message") or f"市场数据服务返回 HTTP {response.status_code}")
        return {
            "ok": False,
            "error_type": code or "upstream_error",
            "message": message,
        }
    return payload
