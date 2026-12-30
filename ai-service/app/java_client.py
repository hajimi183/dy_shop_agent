from typing import Any

import httpx

from .config import settings


class JavaApiError(RuntimeError):
    pass


def _client() -> httpx.Client:
    return httpx.Client(base_url=settings.java_api_base, timeout=20.0)


def _unwrap(resp: httpx.Response) -> Any:
    resp.raise_for_status()
    try:
        body = resp.json()
    except Exception as exc:
        raise JavaApiError(f"Java 接口返回非 JSON：{resp.text[:200]}") from exc
    if body.get("code") != 0:
        raise JavaApiError(str(body.get("message") or "Java 接口调用失败"))
    return body.get("data")


def api_get(path: str, params: dict | None = None) -> Any:
    with _client() as client:
        return _unwrap(client.get(path, params=params))


def api_post(path: str, payload: dict | None = None) -> Any:
    with _client() as client:
        return _unwrap(client.post(path, json=payload or {}))
