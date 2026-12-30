"""市场分析工具：通过 8932 市场数据服务查询蝉妈妈榜单并返回爆款统计。"""

from __future__ import annotations

import os
from typing import Any, Literal

import httpx
from langchain_core.tools import tool
from pydantic import BaseModel, Field

MARKET_SERVICE_URL = os.getenv("CHANMAMA_SERVICE_URL", "http://127.0.0.1:8932").rstrip("/")


def _auth_headers() -> dict[str, str]:
    """用当前登录用户身份签发短期令牌，调用市场服务的用户数据接口。"""
    try:
        from ecom_agent.security.token import create_token
        from ecom_agent.utils.shared import get_user_id

        return {"Authorization": f"Bearer {create_token(get_user_id(), ttl_seconds=600)}"}
    except Exception:  # noqa: BLE001 - 脱离 Agent 运行时（脚本/测试）时不带令牌
        return {}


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
            response = await client.get(
                "/api/analysis/hot-products", params=params, headers=_auth_headers()
            )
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


class MarketCollectNegativeReviewsInput(BaseModel):
    keyword: str = Field(
        min_length=1,
        max_length=50,
        description="要采集的热销商品关键词，例如「扳手」「书本」；工具按销量排序取前几家商家/商品",
    )
    shops: int = Field(
        default=3,
        ge=1,
        le=10,
        description="按销量排序取前几家商家/商品，默认 3，最多 10；会连同商家名称入库",
    )
    per_shop: int = Field(
        default=10,
        ge=1,
        le=30,
        description="每家商家/商品采集前几条差评，默认 10，最多 30；shops × per_shop 不超过 100",
    )


@tool("market_collect_negative_reviews", args_schema=MarketCollectNegativeReviewsInput)
async def market_collect_negative_reviews(
    keyword: str,
    shops: int = 3,
    per_shop: int = 10,
) -> dict[str, Any]:
    """专门通过 ADB 连接安卓手机，采集抖音商城某关键词“销量排序前 N 个商家/商品、每家前 M 条差评”并写入 SQLite 缓存。

    该工具始终重新采集（不读旧缓存）：调用 ADB 手机脚本搜索关键词 → 销量排序
    → 依次打开前 shops 个商品/商家 → 读取商家名称与商品标题 → 采集差评前 per_shop 条
    → 保存 CSV 并连同商家名称、销量排名写入 SQLite。耗时取决于商家数与评价数。

    要求运行市场服务的机器已安装 adb 并连接开启 USB 调试的安卓手机；云端或没有手机时会返回 ok=false 和原因。
    返回字段：keyword / shops / per_shop / product_scope / shops_detail / reviews / csv_path / collected_at，
    失败时返回 ok=false、error_type、message。仅采集原始数据，不要编造；如果返回 ok=false 请如实告知用户原因。
    """
    body = {
        "keyword": keyword,
        "shops": shops,
        "per_shop": per_shop,
        "force_refresh": True,
    }
    try:
        async with httpx.AsyncClient(
            base_url=MARKET_SERVICE_URL,
            timeout=1860,
            trust_env=False,
        ) as client:
            response = await client.post(
                "/api/reviews/negative", json=body, headers=_auth_headers()
            )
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


class MarketQueryStoredReviewsInput(BaseModel):
    keyword: str = Field(
        default="",
        max_length=50,
        description="要查询已入库差评的关键词；留空时返回所有已入库关键词清单与汇总，不会触发采集",
    )
    shop_name: str = Field(
        default="",
        max_length=100,
        description="可选：只看某个商家的差评，需与已入库的商家名称一致",
    )
    limit: int = Field(
        default=200,
        ge=1,
        le=500,
        description="最多返回多少条差评，默认 200，最多 500",
    )
    offset: int = Field(
        default=0,
        ge=0,
        description="分页偏移，默认 0",
    )


@tool("market_query_stored_reviews", args_schema=MarketQueryStoredReviewsInput)
async def market_query_stored_reviews(
    keyword: str = "",
    shop_name: str = "",
    limit: int = 200,
    offset: int = 0,
) -> dict[str, Any]:
    """只读查询已写入 SQLite 的差评数据，绝不调用 ADB、不会触发采集。

    - 关键词留空：返回已入库的关键词清单与汇总（count、total_reviews、searches）。
    - 填写关键词：返回该关键词已入库的差评列表与商家列表（found、meta、total、reviews、shops），
      支持按 shop_name 过滤和 limit/offset 分页；若该关键词没有入库记录，found=false。
    """
    try:
        async with httpx.AsyncClient(
            base_url=MARKET_SERVICE_URL,
            timeout=60,
            trust_env=False,
        ) as client:
            if not keyword.strip():
                response = await client.get(
                    "/api/reviews/cached", headers=_auth_headers()
                )
            else:
                response = await client.get(
                    "/api/reviews/stored",
                    params={
                        "keyword": keyword,
                        "shop_name": shop_name,
                        "limit": limit,
                        "offset": offset,
                    },
                    headers=_auth_headers(),
                )
    except httpx.TimeoutException:
        return {
            "ok": False,
            "error_type": "timeout",
            "message": "市场数据服务响应超时，请稍后重试",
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
