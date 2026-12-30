"""用户 JWT 的签发与校验，Portal、Agent Server、市场服务共用同一份密钥。"""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone

import jwt
from dotenv import load_dotenv

load_dotenv()

_ISSUER = "ecom-agent"
_AUDIENCE = "ecom-agent-api"


def _secret() -> str:
    secret = (os.getenv("AUTH_TOKEN_SECRET") or "").strip()
    if len(secret.encode("utf-8")) < 32:
        raise ValueError("AUTH_TOKEN_SECRET 必须配置为至少 32 字节的随机密钥")
    return secret


def create_token(user_id: int | str, *, ttl_seconds: int = 7 * 24 * 3600) -> str:
    subject = str(user_id).strip()
    if not subject:
        raise ValueError("user_id 不能为空")
    now = datetime.now(timezone.utc)
    return jwt.encode(
        {
            "sub": subject,
            "iss": _ISSUER,
            "aud": _AUDIENCE,
            "iat": now,
            "exp": now + timedelta(seconds=ttl_seconds),
        },
        _secret(),
        algorithm="HS256",
    )


def verify_token(token: str) -> str:
    """校验签名、有效期与签发方，返回用户 ID 字符串；无效令牌抛 InvalidTokenError。"""
    claims = jwt.decode(
        token,
        _secret(),
        algorithms=["HS256"],
        issuer=_ISSUER,
        audience=_AUDIENCE,
        options={"require": ["sub", "iss", "aud", "iat", "exp"]},
    )
    user_id = claims["sub"]
    if not isinstance(user_id, str) or not user_id.strip():
        raise jwt.InvalidTokenError("invalid subject")
    return user_id


def bearer_token(authorization: str | None) -> str | None:
    """从 Authorization: Bearer <token> 中提取令牌，格式不对返回 None。"""
    if not authorization:
        return None
    schema, sep, token = authorization.partition(" ")
    if schema.lower() != "bearer" or not sep or not token or token != token.strip():
        return None
    return token


def verify_authorization(authorization: str | None) -> str:
    """校验请求头并返回用户 ID；无效抛 jwt.InvalidTokenError。"""
    token = bearer_token(authorization)
    if token is None:
        raise jwt.InvalidTokenError("missing bearer token")
    return verify_token(token)
