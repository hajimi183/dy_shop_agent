#!/usr/bin/env python3
"""把仓库内置的 AgentSpec 快照幂等写入 Nacos，适用于全新部署和配置漂移检查。

用法：
  uv run python deploy/nacos/bootstrap_nacos.py --check   # 只检查，不写入
  uv run python deploy/nacos/bootstrap_nacos.py           # 缺失或发生变化时写入并发布

环境变量：
  NACOS_SERVER_ADDRESS  例如 http://127.0.0.1:8848
  NACOS_NAMESPACE_ID    默认 public
  NACOS_USERNAME / NACOS_PASSWORD
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

import httpx

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SNAPSHOT = REPO_ROOT / "src" / "ecom_agent" / "config" / "nacos" / "default_agentspecs.json"
DEFAULT_TAG = "production"


def _read_dotenv(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key:
            values[key] = value
    return values


def _config_value(name: str, dotenv: dict[str, str], default: str = "") -> str:
    return os.getenv(name) or dotenv.get(name) or default


def _load_login(base: str, username: str, password: str) -> httpx.Client:
    response = httpx.post(
        f"{base}/nacos/v3/auth/user/login",
        data={"username": username, "password": password},
        timeout=15,
    )
    response.raise_for_status()
    token = (response.json() or {}).get("accessToken")
    if not token:
        raise RuntimeError(f"Nacos 登录失败：{response.text[:200]}")
    return httpx.Client(
        base_url=base,
        headers={"accessToken": str(token)},
        timeout=20,
    )


def _normalize_agent(item: dict[str, Any]) -> dict[str, Any]:
    content = item.get("content")
    if isinstance(content, str):
        content = json.loads(content)
    resources = item.get("resources") or {}
    return {
        "name": str(item.get("name") or ""),
        "description": str(item.get("description") or ""),
        "bizTags": item.get("bizTags"),
        "content": content if isinstance(content, dict) else {},
        "resources": {
            str(key): (
                value.get("content", "") if isinstance(value, dict) else str(value)
            )
            for key, value in resources.items()
        },
    }


def _resource_payload(resources: dict[str, str]) -> dict[str, dict[str, Any]]:
    payload: dict[str, dict[str, Any]] = {}
    for key, content in resources.items():
        if key.startswith("instruction_") and key.endswith("/AGENTS__MD"):
            agent_name = key[len("instruction_") : -len("/AGENTS__MD")]
            name = f"{agent_name}/AGENTS.MD"
        else:
            name = key
        payload[key] = {
            "name": name,
            "type": "instruction",
            "content": content,
        }
    return payload


def _current_production(
    client: httpx.Client, namespace: str, name: str, tag: str
) -> dict[str, Any] | None:
    response = client.get(
        "/nacos/v3/client/ai/agentspecs",
        params={"namespaceId": namespace, "name": name, "label": tag},
    )
    if response.status_code == 404:
        return None
    try:
        payload = response.json()
    except ValueError:
        return None
    if payload.get("code") != 0 or not isinstance(payload.get("data"), dict):
        return None
    data = payload["data"]
    content = data.get("content")
    if isinstance(content, str):
        try:
            content = json.loads(content)
        except ValueError:
            content = {}
    resources = {
        key: value.get("content", "") if isinstance(value, dict) else str(value)
        for key, value in (data.get("resource") or {}).items()
    }
    return {
        "description": data.get("description") or "",
        "bizTags": data.get("bizTags"),
        "content": content if isinstance(content, dict) else {},
        "resources": resources,
    }


def _matches(existing: dict[str, Any] | None, desired: dict[str, Any]) -> bool:
    if not existing:
        return False
    return (
        existing.get("content") == desired["content"]
        and existing.get("resources") == desired["resources"]
        and (existing.get("description") or "") == desired["description"]
    )


def _latest_version(
    client: httpx.Client, namespace: str, name: str, tag: str
) -> str | None:
    response = client.get(
        "/nacos/v3/admin/ai/agentspecs",
        params={"namespaceId": namespace, "agentSpecName": name, "label": tag},
    )
    if response.status_code != 200:
        return None
    try:
        data = (response.json() or {}).get("data") or {}
    except ValueError:
        return None
    labels = data.get("labels") or {}
    version = labels.get(tag) or labels.get("latest")
    if version:
        return str(version)
    versions = data.get("versions") or []
    if versions and isinstance(versions[0], dict):
        return str(versions[0].get("version") or "") or None
    return None


def _bump_version(version: str | None) -> str:
    if not version:
        return "0.0.1"
    parts = str(version).split(".")
    while len(parts) < 3:
        parts.append("0")
    try:
        parts[-1] = str(int(parts[-1]) + 1)
    except ValueError:
        return f"{version}.1"
    return ".".join(parts[:3])


def _version_status(
    client: httpx.Client,
    namespace: str,
    name: str,
    version: str,
    tag: str = DEFAULT_TAG,
) -> tuple[str | None, str | None]:
    response = client.get(
        "/nacos/v3/admin/ai/agentspecs",
        params={"namespaceId": namespace, "agentSpecName": name, "label": tag},
    )
    if response.status_code != 200:
        return None, None
    try:
        data = (response.json() or {}).get("data") or {}
    except ValueError:
        return None, None
    for item in data.get("versions") or []:
        if isinstance(item, dict) and str(item.get("version")) == version:
            status = str(item.get("status") or "")
            pipeline_status = ""
            try:
                pipeline = json.loads(item.get("publishPipelineInfo") or "{}")
                pipeline_status = str(pipeline.get("status") or "")
            except (TypeError, ValueError):
                pass
            return status, pipeline_status
    return None, None


def _wait_for_reviewed(
    client: httpx.Client,
    namespace: str,
    name: str,
    version: str,
    tag: str = DEFAULT_TAG,
    timeout_seconds: int = 120,
) -> None:
    deadline = time.monotonic() + timeout_seconds
    last_state = ("", "")
    while time.monotonic() < deadline:
        status, pipeline = _version_status(client, namespace, name, version, tag)
        last_state = (status or "", pipeline)
        if status in {"reviewed", "online"}:
            return
        if status in {"failed", "rejected"} or pipeline in {"REJECTED", "FAILED"}:
            raise RuntimeError(
                f"{name} 版本 {version} 审核未通过：status={status} pipeline={pipeline}"
            )
        time.sleep(2)
    raise RuntimeError(
        f"{name} 版本 {version} 等待审核超时（status={last_state[0]} pipeline={last_state[1]}）"
    )


def _push_agent(
    client: httpx.Client,
    namespace: str,
    tag: str,
    agent: dict[str, Any],
) -> None:
    name = agent["name"]
    if not name:
        raise RuntimeError("快照中存在空的 AgentSpec name")
    existing = _current_production(client, namespace, name, tag)
    if _matches(existing, agent):
        print(f"[nacos] {name}: 已是最新，跳过")
        return

    previous = _latest_version(client, namespace, name, tag)
    target = _bump_version(previous)
    draft_data = {
        "namespaceId": namespace,
        "agentSpecName": name,
        "targetVersion": target,
    }
    if previous:
        draft_data["basedOnVersion"] = previous
    response = client.post("/nacos/v3/admin/ai/agentspecs/draft", data=draft_data)
    skip_edit = False
    if response.status_code == 409 and not previous:
        # 空环境上一次发布失败可能留下同版本草稿，等待审核完成后继续发布
        status, _ = _version_status(client, namespace, name, target, tag)
        if status in {"reviewing", "reviewed"}:
            print(f"[nacos] {name}: 发现已存在的 {target} 草稿，继续处理")
            skip_edit = True
        else:
            raise RuntimeError(f"{name} 创建草稿冲突：{response.text[:200]}")
    else:
        response.raise_for_status()
        payload = response.json()
        if payload.get("code") != 0:
            raise RuntimeError(f"{name} 创建草稿失败：{payload}")

    if not skip_edit:
        card = {
            "namespaceId": namespace,
            "name": name,
            "description": agent["description"],
            "bizTags": agent.get("bizTags") or "",
            "content": json.dumps(agent["content"], ensure_ascii=False, indent=2),
            "resource": _resource_payload(agent["resources"]),
        }
        response = client.put(
            "/nacos/v3/admin/ai/agentspecs/draft",
            data={
                "namespaceId": namespace,
                "agentSpecName": name,
                "version": target,
                "agentSpecCard": json.dumps(card, ensure_ascii=False),
                "setAsLatest": "true",
            },
        )
        response.raise_for_status()
        payload = response.json()
        if payload.get("code") != 0:
            raise RuntimeError(f"{name} 更新草稿失败：{payload}")

        response = client.post(
            "/nacos/v3/admin/ai/agentspecs/submit",
            data={
                "namespaceId": namespace,
                "agentSpecName": name,
                "version": target,
            },
        )
        response.raise_for_status()
        payload = response.json()
        if payload.get("code") != 0:
            raise RuntimeError(f"{name} 提交审核失败：{payload}")

    # Nacos 审核流水线是异步的，必须等 reviewed/online 后再 publish
    _wait_for_reviewed(client, namespace, name, target, tag)

    publish_payload: dict[str, Any] = {}
    for attempt in range(3):
        response = client.post(
            "/nacos/v3/admin/ai/agentspecs/publish",
            data={
                "namespaceId": namespace,
                "agentSpecName": name,
                "version": target,
                "updateLatestLabel": "true",
            },
        )
        try:
            publish_payload = response.json()
        except ValueError:
            publish_payload = {"code": -1, "message": response.text[:200]}
        if response.status_code == 200 and publish_payload.get("code") == 0:
            break
        if attempt == 2:
            raise RuntimeError(
                f"{name} 发布 {target} 失败：{publish_payload.get('message') or publish_payload}"
            )
        time.sleep(2)

    current = _current_production(client, namespace, name, tag)
    if not _matches(current, agent):
        raise RuntimeError(
            f"{name} 发布 {target} 后回读不一致，请检查标签 {tag} 是否已更新"
        )
    print(f"[nacos] {name}: 已发布 {target}（{tag}）")


def main() -> int:
    parser = argparse.ArgumentParser(description="幂等初始化 Nacos AgentSpec 快照")
    parser.add_argument("--snapshot", default=str(DEFAULT_SNAPSHOT))
    parser.add_argument("--namespace", default=None)
    parser.add_argument("--tag", default=DEFAULT_TAG)
    parser.add_argument("--check", action="store_true", help="只检查是否需要同步，不写入")
    args = parser.parse_args()

    dotenv = _read_dotenv(REPO_ROOT / ".env")
    base = _config_value("NACOS_SERVER_ADDRESS", dotenv, "http://127.0.0.1:8848").rstrip("/")
    namespace = args.namespace or _config_value("NACOS_NAMESPACE_ID", dotenv, "public")
    username = _config_value("NACOS_USERNAME", dotenv, "")
    password = _config_value("NACOS_PASSWORD", dotenv, "")
    if not base or not username or not password:
        print(
            "缺少 Nacos 配置，请设置环境变量或 .env："
            "NACOS_SERVER_ADDRESS / NACOS_NAMESPACE_ID / NACOS_USERNAME / NACOS_PASSWORD",
            file=sys.stderr,
        )
        return 2

    snapshot = json.loads(Path(args.snapshot).read_text(encoding="utf-8"))
    agents = [_normalize_agent(item) for item in snapshot.get("agents") or []]

    with _load_login(base, username, password) as client:
        if args.check:
            drift = False
            for agent in agents:
                existing = _current_production(client, namespace, agent["name"], args.tag)
                if _matches(existing, agent):
                    print(f"[nacos] {agent['name']}: 已同步")
                else:
                    print(f"[nacos] {agent['name']}: 缺失或与快照不一致")
                    drift = True
            return 1 if drift else 0

        for agent in agents:
            _push_agent(client, namespace, args.tag, agent)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
