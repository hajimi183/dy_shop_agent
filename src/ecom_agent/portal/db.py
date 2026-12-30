"""门户数据库表与基础 CRUD。所有表以 portal_ 为前缀，复用现有 PostgreSQL。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

import psycopg

from ecom_agent.portal.browser_state import STATE_TABLE, connect
from ecom_agent.portal.security import hash_password, new_invite_code
from ecom_agent.portal.settings import portal_settings

_SCHEMA_STATEMENTS = (
    """
    CREATE TABLE IF NOT EXISTS portal_users (
        id BIGSERIAL PRIMARY KEY,
        username TEXT NOT NULL UNIQUE,
        password_hash TEXT NOT NULL,
        role TEXT NOT NULL DEFAULT 'user' CHECK (role IN ('admin', 'user')),
        is_active BOOLEAN NOT NULL DEFAULT TRUE,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        last_login_at TIMESTAMPTZ
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS portal_invite_codes (
        code TEXT PRIMARY KEY,
        created_by BIGINT REFERENCES portal_users(id) ON DELETE SET NULL,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        expires_at TIMESTAMPTZ,
        used_by BIGINT REFERENCES portal_users(id) ON DELETE SET NULL,
        used_at TIMESTAMPTZ
    )
    """,
    f"""
    CREATE TABLE IF NOT EXISTS {STATE_TABLE} (
        user_id BIGINT PRIMARY KEY REFERENCES portal_users(id) ON DELETE CASCADE,
        state_encrypted BYTEA NOT NULL,
        updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
)


def init_schema() -> None:
    with connect() as conn:
        for statement in _SCHEMA_STATEMENTS:
            conn.execute(statement)


def seed_admin() -> dict[str, Any] | None:
    """首次启动按环境变量创建管理员账号；已存在则不动。"""
    username = portal_settings.admin_username.strip()
    password = portal_settings.admin_password
    if not username or not password:
        return None
    with connect() as conn:
        existing = conn.execute(
            "SELECT * FROM portal_users WHERE username = %s", (username,)
        ).fetchone()
        if existing:
            if existing["role"] != "admin":
                conn.execute(
                    "UPDATE portal_users SET role = 'admin' WHERE id = %s",
                    (existing["id"],),
                )
                existing["role"] = "admin"
            return existing
        row = conn.execute(
            """
            INSERT INTO portal_users (username, password_hash, role)
            VALUES (%s, %s, 'admin')
            RETURNING *
            """,
            (username, hash_password(password)),
        ).fetchone()
    return row


# ---------------------------- 用户 ----------------------------


def get_user_by_username(username: str) -> dict[str, Any] | None:
    with connect() as conn:
        return conn.execute(
            "SELECT * FROM portal_users WHERE username = %s", (username,)
        ).fetchone()


def get_user_by_id(user_id: int) -> dict[str, Any] | None:
    with connect() as conn:
        return conn.execute(
            "SELECT * FROM portal_users WHERE id = %s", (user_id,)
        ).fetchone()


def list_users() -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT id, username, role, is_active, created_at, last_login_at "
            "FROM portal_users ORDER BY id"
        ).fetchall()
    return list(rows)


def create_user(username: str, password: str, role: str = "user") -> dict[str, Any]:
    try:
        with connect() as conn:
            return conn.execute(
                """
                INSERT INTO portal_users (username, password_hash, role)
                VALUES (%s, %s, %s)
                RETURNING *
                """,
                (username, hash_password(password), role),
            ).fetchone()
    except psycopg.errors.UniqueViolation as exc:
        raise ValueError("用户名已存在") from exc


def register_with_invite(
    username: str, password: str, invite_code: str
) -> dict[str, Any]:
    code = invite_code.strip().upper()
    try:
        with connect() as conn:
            invite = conn.execute(
                """
                SELECT code FROM portal_invite_codes
                WHERE code = %s AND used_by IS NULL
                  AND (expires_at IS NULL OR expires_at > now())
                FOR UPDATE
                """,
                (code,),
            ).fetchone()
            if not invite:
                raise ValueError("邀请码无效或已过期")
            row = conn.execute(
                """
                INSERT INTO portal_users (username, password_hash, role)
                VALUES (%s, %s, 'user')
                RETURNING *
                """,
                (username, hash_password(password)),
            ).fetchone()
            conn.execute(
                """
                UPDATE portal_invite_codes
                SET used_by = %s, used_at = now()
                WHERE code = %s
                """,
                (row["id"], code),
            )
            return row
    except psycopg.errors.UniqueViolation as exc:
        raise ValueError("用户名已存在") from exc


def touch_last_login(user_id: int) -> None:
    with connect() as conn:
        conn.execute(
            "UPDATE portal_users SET last_login_at = now() WHERE id = %s",
            (user_id,),
        )


# ---------------------------- 邀请码 ----------------------------


def create_invite(
    created_by: int, expires_hours: int | None = 24 * 7
) -> dict[str, Any]:
    code = new_invite_code()
    expires_at = (
        datetime.now(timezone.utc) + timedelta(hours=expires_hours)
        if expires_hours
        else None
    )
    with connect() as conn:
        row = conn.execute(
            """
            INSERT INTO portal_invite_codes (code, created_by, expires_at)
            VALUES (%s, %s, %s)
            RETURNING *
            """,
            (code, created_by, expires_at),
        ).fetchone()
    return row


def list_invites(limit: int = 100) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute(
            """
            SELECT i.*, cu.username AS created_by_username, uu.username AS used_by_username
            FROM portal_invite_codes i
            LEFT JOIN portal_users cu ON cu.id = i.created_by
            LEFT JOIN portal_users uu ON uu.id = i.used_by
            ORDER BY i.created_at DESC
            LIMIT %s
            """,
            (limit,),
        ).fetchall()
    return list(rows)
