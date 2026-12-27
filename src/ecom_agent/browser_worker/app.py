import asyncio
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from playwright.async_api import Error as PlaywrightError
from pydantic import BaseModel, Field

from ecom_agent.browser_worker.actions import ActionError, BrowserActions
from ecom_agent.browser_worker.diagnose import diagnose_stuck
from ecom_agent.browser_worker.session import (
    BrowserSession,
    HumanTakeoverRequired,
    LoginRequired,
)
from ecom_agent.browser_worker.settings import worker_settings


class ActionRequest(BaseModel):
    shop_id: str = Field(min_length=1)
    action: str = Field(min_length=1)
    payload: dict[str, Any] = Field(default_factory=dict)


@asynccontextmanager
async def lifespan(app: FastAPI):
    session = BrowserSession(worker_settings)
    app.state.session = session
    app.state.actions = BrowserActions(session, worker_settings)
    app.state.action_lock = asyncio.Lock()
    try:
        yield
    finally:
        await session.close()


app = FastAPI(title="电商浏览器 Worker", version="0.1.0", lifespan=lifespan)


@app.get("/health")
async def health(request: Request) -> dict[str, Any]:
    return {"ok": True, "browser_started": request.app.state.session.started}


@app.post("/v1/session/open")
async def open_session(request: Request) -> dict[str, Any]:
    async with request.app.state.action_lock:
        page = await request.app.state.session.open()
        snapshot = await request.app.state.session.snapshot()
    return {
        "ok": True,
        "result": {"url": page.url, **snapshot},
    }


@app.get("/v1/session/login-status")
async def login_status(request: Request) -> dict[str, Any]:
    async with request.app.state.action_lock:
        authenticated = await request.app.state.session.is_authenticated()
    return {"ok": True, "authenticated": authenticated}


@app.post("/v1/actions")
async def run_action(action_request: ActionRequest, request: Request) -> dict[str, Any]:
    async with request.app.state.action_lock:
        try:
            result = await request.app.state.actions.dispatch(
                shop_id=action_request.shop_id,
                action=action_request.action,
                payload=action_request.payload,
            )
        except LoginRequired as exc:
            raise HTTPException(
                status_code=409,
                detail={"message": str(exc), "login_required": True},
            ) from exc
        except HumanTakeoverRequired as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except (ActionError, PlaywrightError) as exc:
            # 动作卡住/失败：截图并转成文字，把页面现状与排障建议返回给上层模型自纠错
            try:
                page = await request.app.state.session.get_page()
            except Exception:  # noqa: BLE001 - 浏览器不可用时只返回原始错误
                page = None
            if page is None:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            message = (
                f"浏览器操作失败，请检查页面状态与选择器：{exc}"
                if isinstance(exc, PlaywrightError)
                else str(exc)
            )
            diagnosis = await diagnose_stuck(page, action_request.action, exc)
            diagnosis["error"] = message
            return {
                "ok": False,
                "shop_id": action_request.shop_id,
                "action": action_request.action,
                "stuck": True,
                "detail": message,
                "result": diagnosis,
            }
        if isinstance(result, dict):
            status = result.get("status")
            stage = result.get("stage")
            pre_page_failure = stage == "precheck" or (
                action_request.action == "listing.create" and stage == "images"
            )
            if (
                status in {"failed", "unverified", "partial_failed", "precheck_failed"}
                and not pre_page_failure
            ):
                # 工具返回了异常/未完成结果：同样截图并让视觉模型结合页面现状分析原因
                try:
                    page = await request.app.state.session.get_page()
                except Exception:  # noqa: BLE001 - 无可用页面时保留原始结果
                    page = None
                if page is not None:
                    summary = (
                        result.get("message")
                        or "；".join(str(item) for item in (result.get("errors") or []))
                        or f"动作返回未完成状态：{status}"
                    )
                    try:
                        diagnosis = await diagnose_stuck(
                            page, action_request.action, RuntimeError(summary)
                        )
                    except Exception:  # noqa: BLE001 - 诊断失败不覆盖动作结果
                        diagnosis = None
                    if diagnosis:
                        result = {
                            **result,
                            "stuck": True,
                            "diagnosis": diagnosis,
                            "screenshot_path": diagnosis.get("screenshot_path"),
                            "screenshot_text": diagnosis.get("screenshot_text"),
                            "screenshot_text_source": diagnosis.get(
                                "screenshot_text_source"
                            ),
                            "screenshot_focus": diagnosis.get("screenshot_focus"),
                            "screenshot_scope": diagnosis.get("screenshot_scope"),
                            "page_viewport": diagnosis.get("page_viewport"),
                        }
    return {
        "ok": True,
        "shop_id": action_request.shop_id,
        "action": action_request.action,
        "result": result,
    }
