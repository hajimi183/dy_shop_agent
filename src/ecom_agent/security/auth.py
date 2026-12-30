"""LangGraph Agent Server 鉴权：校验 JWT，并把会话等资源绑定到 owner。"""

from __future__ import annotations

from typing import Never

from jwt import InvalidTokenError
from langgraph_sdk import Auth

from ecom_agent.security.token import bearer_token, verify_token

auth = Auth()


def _raise_invalid_token() -> Never:
    raise Auth.exceptions.HTTPException(status_code=401, detail="invalid token")


@auth.authenticate
async def authenticate(
    authorization: str | None,
) -> Auth.types.MinimalUserDict:
    """验证 Authorization: Bearer <token> 并返回当前用户。"""
    token = bearer_token(authorization)
    if token is None:
        _raise_invalid_token()
    try:
        identity = verify_token(token)
    except InvalidTokenError:
        _raise_invalid_token()
    except ValueError as exc:
        raise Auth.exceptions.HTTPException(
            status_code=503, detail="AUTH_TOKEN_SECRET is not configured"
        ) from exc
    return {"identity": identity}


@auth.on.assistants
async def on_assistants(ctx: Auth.types.AuthContext, value: dict) -> bool:
    """Assistant 为系统共享资源，不施加用户 owner 过滤。"""
    return True


@auth.on
async def authorization(ctx: Auth.types.AuthContext, value: dict) -> dict[str, str]:
    """线程等用户资源写入并限制 owner=当前用户。"""
    metadata = value.setdefault("metadata", {})
    metadata["owner"] = ctx.user.identity
    return {"owner": ctx.user.identity}
