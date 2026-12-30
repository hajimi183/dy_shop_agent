"""用户浏览器上下文（Playwright storage_state）的加密存取，Portal 与 Worker 共用。

数据库是唯一来源：browser_states 每个用户一行，密文由 PORTAL_STATE_SECRET 派生密钥加密。
"""

from __future__ import annotations

import os
import time
from datetime import datetime
from typing import Any

import psycopg
from psycopg.rows import dict_row

from ecom_agent.portal.security import decrypt_state, encrypt_state
from ecom_agent.portal.settings import portal_settings

STATE_TABLE = "portal_browser_states"


def database_url() -> str:
    url = (
        portal_settings.database_url
        or os.getenv("PORTAL_DATABASE_URL")
        or os.getenv("DOUYIN_REVIEWS_DATABASE_URL")
        or ""
    )
    if not url:
        raise RuntimeError(
            "未配置 PORTAL_DATABASE_URL / DOUYIN_REVIEWS_DATABASE_URL，无法访问数据库"
        )
    return url


def connect() -> psycopg.Connection:
    return psycopg.connect(database_url(), row_factory=dict_row)


def context_key_for_user(user_id: int | str) -> str:
    return f"u_{user_id}"


def parse_context_user_id(context_key: str | None) -> int | None:
    """把 Worker 请求里的 context_key（u_12）解析为用户 ID；非该格式返回 None。"""
    if not context_key or not context_key.startswith("u_"):
        return None
    suffix = context_key[2:]
    if not suffix.isdigit():
        return None
    return int(suffix)


def load_user_state(user_id: int) -> tuple[dict[str, Any] | None, datetime | None]:
    with connect() as conn:
        row = conn.execute(
            f"SELECT state_encrypted, updated_at FROM {STATE_TABLE} WHERE user_id = %s",
            (user_id,),
        ).fetchone()
    if not row:
        return None, None
    try:
        state = decrypt_state(bytes(row["state_encrypted"]))
    except Exception:  # noqa: BLE001 - 密钥变更/密文损坏视为无可用上下文
        state = None
    return state, row["updated_at"]


def store_user_state(user_id: int, state: dict[str, Any]) -> datetime:
    """Portal 绑定成功后无条件覆盖写入。"""
    blob = encrypt_state(state)
    with connect() as conn:
        row = conn.execute(
            f"""
            INSERT INTO {STATE_TABLE} (user_id, state_encrypted, updated_at)
            VALUES (%s, %s, now())
            ON CONFLICT (user_id) DO UPDATE
            SET state_encrypted = EXCLUDED.state_encrypted, updated_at = now()
            RETURNING updated_at
            """,
            (user_id, blob),
        ).fetchone()
    return row["updated_at"]


def update_user_state_if_unchanged(
    user_id: int, state: dict[str, Any], expected_updated_at: datetime | None
) -> datetime | None:
    """Worker 动作结束后回写：仅当数据库中仍是它加载时的版本才覆盖，避免覆盖 Portal 新绑定。"""
    if expected_updated_at is None:
        return None
    blob = encrypt_state(state)
    with connect() as conn:
        row = conn.execute(
            f"""
            UPDATE {STATE_TABLE}
            SET state_encrypted = %s, updated_at = now()
            WHERE user_id = %s AND updated_at = %s
            RETURNING updated_at
            """,
            (blob, user_id, expected_updated_at),
        ).fetchone()
    return row["updated_at"] if row else None


def _cookie_valid(cookie: dict[str, Any]) -> bool:
    expires = cookie.get("expires")
    if expires is None or expires == -1:
        return True
    try:
        return float(expires) > time.time()
    except (TypeError, ValueError):
        return True


def state_has_login(state: dict[str, Any] | None, provider: str) -> bool:
    """根据 storage_state 的 cookies 粗略判断某平台登录态是否还在。"""
    if not state:
        return False
    cookies = state.get("cookies") or []
    for cookie in cookies:
        if not isinstance(cookie, dict) or not _cookie_valid(cookie):
            continue
        name = str(cookie.get("name") or "")
        domain = str(cookie.get("domain") or "")
        if provider == "douyin":
            if name in {"sessionid", "sessionid_ss"} and "douyin.com" in domain:
                return True
        elif provider == "shop":
            if "jinritemai.com" not in domain:
                continue
            if name in {"sessionid", "sessionid_ss", "SHOP_ID"}:
                return True
    return False
