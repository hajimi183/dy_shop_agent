import asyncio
import logging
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

_logger = logging.getLogger(__name__)


async def _safe_diagnose(
    session: BrowserSession,
    action: str,
    exc: Exception,
    message: str,
) -> dict[str, Any] | None:
    """诊断失败不能覆盖原始动作结果。"""
    try:
        page = await session.get_page()
    except Exception:  # noqa: BLE001 - 浏览器不可用时只返回原始错误
        _logger.warning("诊断时无法获取浏览器页面：%s", action, exc_info=True)
        return None
    try:
        diagnosis = await diagnose_stuck(page, action, exc)
        diagnosis["error"] = message
        return diagnosis
    except Exception:  # noqa: BLE001 - 截图/视觉模型失败时降级为无诊断
        _logger.exception("生成卡住诊断失败：%s", action)
        return None


class ActionRequest(BaseModel):
    shop_id: str = Field(min_length=1)
    action: str = Field(min_length=1)
    payload: dict[str, Any] = Field(default_factory=dict)
    # 用户上下文键（u_<user_id>）；为空/旧格式时沿用共享持久化 profile
    context_key: str | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    session = BrowserSession(worker_settings)
    app.state.session = session
    app.state.actions = BrowserActions(session, worker_settings)
    app.state.action_lock = asyncio.Lock()
    try:
        yield
    finally:
        try:
            await session.close()
        except Exception:  # noqa: BLE001 - 退出清理不应阻塞进程结束
            _logger.exception("关闭浏览器会话失败")


app = FastAPI(title="电商浏览器 Worker", version="0.1.0", lifespan=lifespan)


@app.get("/health")
async def health(request: Request) -> dict[str, Any]:
    session: BrowserSession = request.app.state.session
    return {
        "ok": True,
        "browser_started": session.started,
        "context_key": session.context_key,
    }


@app.post("/v1/session/open")
async def open_session(request: Request, context_key: str | None = None) -> dict[str, Any]:
    async with request.app.state.action_lock:
        try:
            await request.app.state.session.use_context(context_key)
            page = await request.app.state.session.open()
            snapshot = await request.app.state.session.snapshot()
        except Exception as exc:  # noqa: BLE001 - 会话初始化失败返回明确错误
            _logger.exception("打开浏览器会话失败")
            raise HTTPException(
                status_code=500, detail=f"打开浏览器会话失败：{exc}"
            ) from exc
        finally:
            await request.app.state.session.persist()
    return {
        "ok": True,
        "result": {"url": page.url, **snapshot},
    }


@app.get("/v1/session/login-status")
async def login_status(request: Request, context_key: str | None = None) -> dict[str, Any]:
    async with request.app.state.action_lock:
        try:
            await request.app.state.session.use_context(context_key)
            authenticated = await request.app.state.session.is_authenticated()
        except Exception:  # noqa: BLE001 - 登录态探测异常视为未登录
            _logger.exception("检查登录状态失败")
            authenticated = False
        finally:
            await request.app.state.session.persist()
    return {"ok": True, "authenticated": authenticated}


@app.post("/v1/actions")
async def run_action(action_request: ActionRequest, request: Request) -> dict[str, Any]:
    async with request.app.state.action_lock:
        session: BrowserSession = request.app.state.session
        await session.use_context(action_request.context_key)
        try:
            return await _dispatch(action_request, request)
        finally:
            await session.persist()


async def _dispatch(action_request: ActionRequest, request: Request) -> dict[str, Any]:
    timeout_seconds = worker_settings.action_timeout_seconds
    if action_request.action == "douyin.upload_video":
        # 视频上传与发布等待时间较长，单独放宽超时
        timeout_seconds = max(
            timeout_seconds, worker_settings.douyin_upload_timeout_seconds
        )
    try:
        result = await asyncio.wait_for(
            request.app.state.actions.dispatch(
                shop_id=action_request.shop_id,
                action=action_request.action,
                payload=action_request.payload,
            ),
            timeout=timeout_seconds,
        )
    except asyncio.TimeoutError:
        _logger.error(
            "浏览器动作超时：%s（%s 秒）",
            action_request.action,
            timeout_seconds,
        )
        try:
            await asyncio.wait_for(
                request.app.state.session.recover(), timeout=10
            )
        except Exception:  # noqa: BLE001 - 恢复失败交给下次请求重新启动
            _logger.exception("超时后恢复浏览器会话失败")
        raise HTTPException(
            status_code=504,
            detail={
                "message": (
                    f"浏览器动作 {action_request.action} 执行超时"
                    f"（超过 {timeout_seconds} 秒），已尝试重置浏览器会话，请重试"
                ),
                "timeout": True,
            },
        ) from None
    except LoginRequired as exc:
        raise HTTPException(
            status_code=409,
            detail={"message": str(exc), "login_required": True},
        ) from exc
    except HumanTakeoverRequired as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except (ActionError, PlaywrightError) as exc:
        # 动作卡住/失败：截图并转成文字，把页面现状与排障建议返回给上层模型自纠错
        message = (
            f"浏览器操作失败，请检查页面状态与选择器：{exc}"
            if isinstance(exc, PlaywrightError)
            else str(exc)
        )
        diagnosis = await _safe_diagnose(
            request.app.state.session,
            action_request.action,
            exc,
            message,
        )
        if diagnosis is None:
            return {
                "ok": False,
                "shop_id": action_request.shop_id,
                "action": action_request.action,
                "stuck": False,
                "detail": message,
            }
        return {
            "ok": False,
            "shop_id": action_request.shop_id,
            "action": action_request.action,
            "stuck": True,
            "detail": message,
            "result": diagnosis,
        }
    except Exception as exc:  # noqa: BLE001 - 兜底未知异常，避免 Worker 返回裸 500
        _logger.exception("浏览器动作内部异常：%s", action_request.action)
        message = f"浏览器动作内部异常：{type(exc).__name__}: {exc}"
        diagnosis = await _safe_diagnose(
            request.app.state.session,
            action_request.action,
            exc,
            message,
        )
        return {
            "ok": False,
            "shop_id": action_request.shop_id,
            "action": action_request.action,
            "stuck": diagnosis is not None,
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
            summary = (
                result.get("message")
                or "；".join(str(item) for item in (result.get("errors") or []))
                or f"动作返回未完成状态：{status}"
            )
            diagnosis = await _safe_diagnose(
                request.app.state.session,
                action_request.action,
                RuntimeError(summary),
                summary,
            )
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
