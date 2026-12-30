"""门户服务：账号登录/邀请码注册、管理员建号、扫码绑定浏览器上下文。"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from ecom_agent.portal.binding import binding_manager
from ecom_agent.portal.browser_state import load_user_state, state_has_login
from ecom_agent.portal.db import (
    create_invite,
    create_user,
    get_user_by_id,
    get_user_by_username,
    init_schema,
    list_invites,
    list_users,
    register_with_invite,
    seed_admin,
    touch_last_login,
)
from ecom_agent.portal.security import verify_password
from ecom_agent.portal.settings import portal_settings
from ecom_agent.security.token import create_token, verify_authorization

_logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)

app = FastAPI(title="电商 Agent 门户", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        origin.strip()
        for origin in portal_settings.cors_origins.split(",")
        if origin.strip()
    ],
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=["*"],
)


@app.on_event("startup")
def startup() -> None:
    init_schema()
    admin = seed_admin()
    if admin:
        _logger.info("管理员账号就绪：%s", admin["username"])


# ---------------------------- 模型 ----------------------------


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)


class RegisterRequest(BaseModel):
    username: str = Field(min_length=3, max_length=32)
    password: str = Field(min_length=6, max_length=128)
    invite_code: str = Field(min_length=4, max_length=64)


class AdminCreateUserRequest(BaseModel):
    username: str = Field(min_length=3, max_length=32)
    password: str = Field(min_length=6, max_length=128)


class CreateInviteRequest(BaseModel):
    expires_hours: int | None = Field(default=24 * 7, ge=1, le=24 * 365)


class BindStartRequest(BaseModel):
    provider: str = Field(pattern="^(douyin|shop)$")


def _public_user(user: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": int(user["id"]),
        "username": user["username"],
        "role": user["role"],
        "is_active": bool(user["is_active"]),
    }


def _issue(user: dict[str, Any]) -> dict[str, Any]:
    token = create_token(
        user["id"], ttl_seconds=portal_settings.token_ttl_days * 24 * 3600
    )
    return {"token": token, "token_type": "bearer", "user": _public_user(user)}


# ---------------------------- 鉴权依赖 ----------------------------


def current_user(authorization: str | None = Header(default=None)) -> dict[str, Any]:
    try:
        subject = verify_authorization(authorization)
        user_id = int(subject)
    except Exception:  # noqa: BLE001 - 任何令牌问题统一 401
        raise HTTPException(status_code=401, detail="未登录或登录已过期") from None
    user = get_user_by_id(user_id)
    if not user or not user["is_active"]:
        raise HTTPException(status_code=401, detail="用户不存在或已禁用")
    return user


def admin_user(user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    if user["role"] != "admin":
        raise HTTPException(status_code=403, detail="需要管理员权限")
    return user


# ---------------------------- 账号 ----------------------------


@app.get("/api/health")
def health() -> dict[str, Any]:
    return {"ok": True, "service": "portal"}


@app.post("/api/auth/login")
def login(payload: LoginRequest) -> dict[str, Any]:
    user = get_user_by_username(payload.username.strip())
    if not user or not verify_password(payload.password, user["password_hash"]):
        raise HTTPException(status_code=401, detail="用户名或密码错误")
    if not user["is_active"]:
        raise HTTPException(status_code=403, detail="账号已被禁用")
    touch_last_login(int(user["id"]))
    return _issue(user)


@app.post("/api/auth/register")
def register(payload: RegisterRequest) -> dict[str, Any]:
    try:
        user = register_with_invite(
            payload.username.strip(), payload.password, payload.invite_code
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    touch_last_login(int(user["id"]))
    return _issue(user)


@app.post("/api/auth/logout")
def logout() -> dict[str, Any]:
    # JWT 无状态，前端丢弃令牌即可
    return {"ok": True}


@app.get("/api/auth/me")
def me(user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    return _public_user(user)


# ---------------------------- 管理员 ----------------------------


@app.get("/api/admin/users")
def admin_list_users(
    _: dict[str, Any] = Depends(admin_user),
) -> dict[str, Any]:
    return {
        "users": [
            {
                "id": int(row["id"]),
                "username": row["username"],
                "role": row["role"],
                "is_active": bool(row["is_active"]),
                "created_at": row["created_at"].isoformat() if row["created_at"] else None,
                "last_login_at": (
                    row["last_login_at"].isoformat() if row["last_login_at"] else None
                ),
            }
            for row in list_users()
        ]
    }


@app.post("/api/admin/users")
def admin_create_user(
    payload: AdminCreateUserRequest, _: dict[str, Any] = Depends(admin_user)
) -> dict[str, Any]:
    try:
        user = create_user(payload.username.strip(), payload.password, "user")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return _public_user(user)


@app.get("/api/admin/invites")
def admin_list_invites(
    _: dict[str, Any] = Depends(admin_user),
) -> dict[str, Any]:
    return {
        "invites": [
            {
                "code": row["code"],
                "created_at": row["created_at"].isoformat() if row["created_at"] else None,
                "expires_at": row["expires_at"].isoformat() if row["expires_at"] else None,
                "used_by_username": row["used_by_username"],
                "used_at": row["used_at"].isoformat() if row["used_at"] else None,
                "created_by_username": row["created_by_username"],
            }
            for row in list_invites()
        ]
    }


@app.post("/api/admin/invites")
def admin_create_invite(
    payload: CreateInviteRequest, admin: dict[str, Any] = Depends(admin_user)
) -> dict[str, Any]:
    row = create_invite(int(admin["id"]), payload.expires_hours)
    return {
        "code": row["code"],
        "expires_at": row["expires_at"].isoformat() if row["expires_at"] else None,
    }


# ---------------------------- 绑定 ----------------------------


@app.get("/api/bind/status")
def bind_status(user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    state, updated_at = load_user_state(int(user["id"]))
    return {
        "douyin": state_has_login(state, "douyin"),
        "shop": state_has_login(state, "shop"),
        "updated_at": updated_at.isoformat() if updated_at else None,
    }


@app.post("/api/bind/start")
async def bind_start(
    payload: BindStartRequest, user: dict[str, Any] = Depends(current_user)
) -> dict[str, Any]:
    ticket = await binding_manager.start(int(user["id"]), payload.provider)
    return ticket.public()


@app.get("/api/bind/tickets/{ticket_id}")
def bind_ticket(
    ticket_id: str, user: dict[str, Any] = Depends(current_user)
) -> dict[str, Any]:
    ticket = binding_manager.get(ticket_id)
    if ticket is None or ticket.user_id != int(user["id"]):
        raise HTTPException(status_code=404, detail="绑定会话不存在")
    return ticket.public()


@app.post("/api/bind/tickets/{ticket_id}/confirm")
def bind_ticket_confirm(
    ticket_id: str, user: dict[str, Any] = Depends(current_user)
) -> dict[str, Any]:
    """用户点击“我已扫码确认”后，让后台任务重新加载页面并校验登录状态。"""
    ticket = binding_manager.get(ticket_id)
    if ticket is None or ticket.user_id != int(user["id"]):
        raise HTTPException(status_code=404, detail="绑定会话不存在")
    if ticket.status == "pending":
        ticket.confirm_requested = True
    return ticket.public()


@app.get("/api/bind/tickets/{ticket_id}/qr.png")
def bind_ticket_qr(
    ticket_id: str, user: dict[str, Any] = Depends(current_user)
) -> Response:
    ticket = binding_manager.get(ticket_id)
    if ticket is None or ticket.user_id != int(user["id"]):
        raise HTTPException(status_code=404, detail="绑定会话不存在")
    if ticket.qr_png is None:
        raise HTTPException(status_code=202, detail="二维码生成中")
    return Response(
        content=ticket.qr_png,
        media_type="image/png",
        headers={"Cache-Control": "no-store"},
    )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        app,
        host=portal_settings.host,
        port=portal_settings.port,
    )
