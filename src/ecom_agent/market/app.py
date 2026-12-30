"""蝉妈妈选品数据查询接口 + 简单网页表单。"""

from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from ecom_agent.security.token import verify_authorization
from ecom_agent.market.analysis import analyze_hot_products
from ecom_agent.market.chanmama import (
    DAY_TYPES,
    SORT_OPTIONS,
    ChanmamaAuthError,
    ChanmamaError,
    fetch_product_details,
    load_session,
    search_products,
    session_file,
)
from ecom_agent.market.douyin_detail import fetch_douyin_details
from ecom_agent.market.reviews import (
    ReviewCollectionError,
    ReviewDatabaseError,
    get_negative_reviews,
    get_stored_reviews,
    list_cached_searches,
)

_STATIC = Path(__file__).resolve().parent / "static"

app = FastAPI(title="蝉妈妈选品数据查询接口", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


class SelectedProduct(BaseModel):
    promotion_id: str = Field(min_length=8, max_length=80)
    product_id: str | None = None
    rank: int | None = None
    title: str | None = None
    price: float | str | None = None
    price_text: str | None = None
    period_sales_text: str | None = None
    commission_rate: str | None = None
    shop_name: str | None = None
    category: str | None = None
    url: str | None = None


class DetailRequest(BaseModel):
    items: list[SelectedProduct] = Field(min_length=1, max_length=20)


class NegativeReviewRequest(BaseModel):
    keyword: str = Field(min_length=1, max_length=50)
    shops: int = Field(
        default=3,
        ge=1,
        le=10,
        description="按销量排序取前几家商家/商品，默认 3",
    )
    per_shop: int = Field(
        default=10,
        ge=1,
        le=30,
        description="每家商家采集前几条差评，默认 10",
    )
    force_refresh: bool = False


@app.get("/")
def index() -> FileResponse:
    return FileResponse(_STATIC / "index.html")


@app.get("/reviews")
def reviews_page() -> FileResponse:
    return FileResponse(_STATIC / "reviews.html")


@app.get("/health")
def health() -> dict[str, Any]:
    return {"ok": True, "service": "chanmama-market"}


@app.get("/api/meta")
def api_meta() -> dict[str, Any]:
    return {
        "ok": True,
        "sorts": [
            {"value": "sales_desc", "label": "销量最高"},
            {"value": "sales_asc", "label": "销量最低"},
            {"value": "price_asc", "label": "价格从低到高"},
            {"value": "price_desc", "label": "价格从高到低"},
        ],
        "day_types": [
            {"value": value, "label": label} for value, label in DAY_TYPES.items()
        ],
        "default_keyword": "扳手",
    }


def _error(code: str, message: str, status_code: int) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={"ok": False, "code": code, "message": message},
    )


def _require_user(authorization: str | None) -> str:
    """差评等用户数据必须携带有效登录 JWT，返回用户 ID 字符串。"""
    try:
        return verify_authorization(authorization)
    except Exception:  # noqa: BLE001 - 令牌无效统一 401
        raise HTTPException(status_code=401, detail="未登录或登录已过期") from None


@app.get("/api/session")
def api_session() -> Any:
    try:
        session = load_session()
    except ChanmamaAuthError as exc:
        return _error("login_required", str(exc), 401)
    expire_at = int(session.get("expire_at") or 0)
    return {
        "ok": True,
        "session_file": str(session_file()),
        "expire_at": expire_at,
        "expired": bool(expire_at and expire_at < time.time()),
    }


@app.get("/api/search")
def api_search(
    keyword: str = Query(..., min_length=1, max_length=100),
    sort: str = Query("sales_desc"),
    day_type: int = Query(1),
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=50),
) -> Any:
    if sort not in SORT_OPTIONS:
        return _error("invalid_param", f"不支持的排序方式：{sort}", 400)
    if day_type not in DAY_TYPES:
        return _error("invalid_param", f"不支持的时间范围：{day_type}", 400)
    try:
        return search_products(
            keyword=keyword,
            sort=sort,
            day_type=day_type,
            page=page,
            size=size,
        )
    except ChanmamaAuthError as exc:
        return _error("login_required", str(exc), 401)
    except ChanmamaError as exc:
        return _error("upstream_error", str(exc), 502)


@app.get("/api/analysis/hot-products")
def api_hot_products_analysis(
    keyword: str = Query(..., min_length=1, max_length=100),
    sort: str = Query("sales_desc"),
    day_type: int = Query(1),
    limit: int = Query(10, ge=3, le=20),
    include_details: bool = Query(True),
    detail_limit: int = Query(3, ge=0, le=5),
) -> Any:
    if sort not in SORT_OPTIONS:
        return _error("invalid_param", f"不支持的排序方式：{sort}", 400)
    if day_type not in DAY_TYPES:
        return _error("invalid_param", f"不支持的时间范围：{day_type}", 400)
    try:
        return analyze_hot_products(
            keyword=keyword,
            sort=sort,
            day_type=day_type,
            limit=limit,
            include_details=include_details,
            detail_limit=detail_limit,
        )
    except ValueError as exc:
        return _error("invalid_param", str(exc), 400)
    except ChanmamaAuthError as exc:
        return _error("login_required", str(exc), 401)
    except ChanmamaError as exc:
        return _error("upstream_error", str(exc), 502)
    except Exception as exc:  # noqa: BLE001 - 分析接口兜底，避免 500 裸错误
        return _error("internal_error", f"选品分析失败：{exc}", 500)


@app.get("/api/reviews/cached")
def api_reviews_cached(
    authorization: str | None = Header(default=None),
) -> Any:
    """返回当前用户已缓存的关键词清单与汇总信息。"""
    user_id = _require_user(authorization)
    try:
        searches = list_cached_searches(user_id)
        total_reviews = sum(int(item.get("review_count") or 0) for item in searches)
        return {
            "ok": True,
            "count": len(searches),
            "total_reviews": total_reviews,
            "searches": searches,
        }
    except ReviewDatabaseError as exc:
        return _error("database_unavailable", str(exc), 503)


@app.get("/api/reviews/stored")
def api_reviews_stored(
    keyword: str = Query("", max_length=50),
    limit: int = Query(200, ge=1, le=500),
    offset: int = Query(0, ge=0),
    shop_name: str = Query("", max_length=100),
    authorization: str | None = Header(default=None),
) -> Any:
    """只读回显当前用户某个关键词（可指定商家）的差评记录，不触发 ADB 采集。"""
    user_id = _require_user(authorization)
    try:
        return get_stored_reviews(
            user_id=user_id,
            keyword=keyword,
            limit=limit,
            offset=offset,
            shop_name=shop_name,
        )
    except ReviewDatabaseError as exc:
        return _error("database_unavailable", str(exc), 503)
    except ValueError as exc:
        return _error("invalid_param", str(exc), 400)


@app.post("/api/reviews/negative")
def api_negative_reviews(
    payload: NegativeReviewRequest,
    authorization: str | None = Header(default=None),
) -> Any:
    """差评采集：默认先查当前用户的数据库缓存，命中直接返回；否则走 ADB 脚本采集。"""
    user_id = _require_user(authorization)
    try:
        return get_negative_reviews(
            keyword=payload.keyword,
            shops=payload.shops,
            per_shop=payload.per_shop,
            force_refresh=payload.force_refresh,
            user_id=user_id,
        )
    except ValueError as exc:
        return _error("invalid_param", str(exc), 400)
    except ReviewDatabaseError as exc:
        return _error("database_unavailable", str(exc), 503)
    except ReviewCollectionError as exc:
        return _error("collection_failed", str(exc), 502)
    except Exception as exc:  # noqa: BLE001 - 兜底避免 500 裸错误
        return _error("internal_error", f"差评采集失败：{exc}", 500)


@app.post("/api/products/details")
def api_product_details(payload: DetailRequest) -> Any:
    selected = [item.model_dump() for item in payload.items]
    try:
        items = fetch_product_details(selected)
    except ChanmamaAuthError as exc:
        return _error("login_required", str(exc), 401)
    except ChanmamaError as exc:
        return _error("upstream_error", str(exc), 502)

    douyin_candidates = [
        {
            "promotion_id": item.get("promotion_id"),
            "product_id": item.get("product_id"),
            "url": item.get("url"),
            "title": item.get("title"),
        }
        for item in items
        if not item.get("error") and item.get("product_id")
    ]
    douyin_map: dict[str, dict[str, object]] = {}
    douyin_batch_error = ""
    if douyin_candidates:
        try:
            douyin_map = fetch_douyin_details(douyin_candidates)
        except Exception as exc:  # 抖音详情失败不影响蝉妈妈详情结果
            douyin_batch_error = f"抖音详情抓取失败：{exc}"
    for item in items:
        promotion_id = str(item.get("promotion_id") or "")
        if item.get("error"):
            continue
        if promotion_id in douyin_map:
            item["douyin"] = douyin_map[promotion_id]
        elif douyin_batch_error:
            item["douyin"] = {"error": douyin_batch_error[:180]}
        elif item.get("product_id"):
            item["douyin"] = {"error": "抖音详情未返回"}

    failed = sum(1 for item in items if item.get("error"))
    return {
        "ok": True,
        "count": len(items),
        "success_count": len(items) - failed,
        "failed_count": failed,
        "items": items,
    }


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        app,
        host=os.getenv("CHANMAMA_SERVICE_HOST", "127.0.0.1"),
        port=int(os.getenv("CHANMAMA_SERVICE_PORT", "8932")),
    )
