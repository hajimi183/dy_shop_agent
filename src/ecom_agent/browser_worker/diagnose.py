import base64
import time
from pathlib import Path
from typing import Any

import httpx
from playwright.async_api import Error as PlaywrightError
from playwright.async_api import Page

from ecom_agent.config.vision_settings import resolve_vision_config, vision_settings

PAGE_STATE_JS = """() => {
    const compact = el => (el.innerText || '').replace(/\\s+/g, ' ').trim();
    const visible = el => {
        const rect = el.getBoundingClientRect();
        const style = getComputedStyle(el);
        return rect.width > 0 && rect.height > 0
            && style.display !== 'none'
            && style.visibility !== 'hidden'
            && style.opacity !== '0';
    };
    const dialogs = Array.from(
        document.querySelectorAll('[role=dialog], [class*=modal], [class*=Modal]')
    )
        .filter(visible)
        .filter(el => {
            const rect = el.getBoundingClientRect();
            return rect.width >= 120 && rect.height >= 60;
        })
        .map(el => ({
            text: compact(el).slice(0, 400),
            buttons: Array.from(el.querySelectorAll('button, [role=button], a'))
                .filter(visible)
                .map(compact)
                .filter(text => text.length > 0 && text.length <= 20)
                .slice(0, 12),
        }))
        .slice(0, 5);
    const toasts = Array.from(
        document.querySelectorAll(
            '.ecom-g-message, .ecom-g-message-notice-content, '
            + '.ecom-g-notification, [class*="toast"], '
            + '[class*="Toast"], [role=alert]'
        )
    )
        .filter(visible)
        .map(el => compact(el).slice(0, 200))
        .filter(text => text.length > 0);
    const errors = Array.from(
        document.querySelectorAll(
            '.ecom-g-form-item-explain-error, [class*="explain-error"]'
        )
    )
        .filter(visible)
        .map(el => compact(el).slice(0, 200))
        .filter(text => text.length > 0);
    const buttons = Array.from(
        document.querySelectorAll('button, [role=button]')
    )
        .filter(visible)
        .filter(el => {
            const text = compact(el);
            return text.length > 0 && text.length <= 16;
        })
        .map(compact)
        .slice(0, 25);
    return {
        url: location.href,
        title: document.title,
        dialogs,
        toasts: Array.from(new Set(toasts)).slice(0, 8),
        errors: Array.from(new Set(errors)).slice(0, 12),
        buttons: Array.from(new Set(buttons)),
        body_text: ((document.body && document.body.innerText) || '')
            .replace(/\\s+/g, ' ')
            .slice(0, 2500),
    };
}"""

VISION_PROMPT = """你是浏览器自动化排障助手。下面是一次抖店后台自动化动作卡住时的页面截图。
动作：{action}
报错：{error}
请用中文简洁回答：
1. 当前页面处于什么状态，是否有弹窗、提示或校验错误（请原样引用关键文字）；
2. 最可能卡住的原因属于哪类：参数/输入格式问题、未登录/验证码、页面加载中、还是页面流程改版/出现意外弹窗；
3. 如果属于参数问题，给出要修改什么参数；如果属于流程改版或意外弹窗，明确说明自动化脚本无法自行修复。
只描述截图中能看到的内容，不要编造。"""


async def _collect_page_state(page: Page) -> dict[str, Any]:
    try:
        state = await page.evaluate(PAGE_STATE_JS)
        return state if isinstance(state, dict) else {}
    except PlaywrightError:
        return {"url": getattr(page, "url", ""), "title": ""}


def _format_dom_summary(state: dict[str, Any]) -> str:
    parts: list[str] = []
    if state.get("title") or state.get("url"):
        parts.append(f"页面：{state.get('title') or ''}（{state.get('url') or ''}）")
    dialogs = state.get("dialogs") or []
    if dialogs:
        for dialog in dialogs[:3]:
            buttons = "、".join(dialog.get("buttons") or [])
            parts.append(
                f"可见弹窗：{dialog.get('text') or ''}"
                + (f"（按钮：{buttons}）" if buttons else "")
            )
    if state.get("toasts"):
        parts.append("页面提示：" + "；".join(state["toasts"]))
    if state.get("errors"):
        parts.append("表单错误：" + "；".join(state["errors"]))
    if state.get("body_text"):
        parts.append("可见文本节选：" + str(state["body_text"])[:700])
    return "\n".join(parts) if parts else "无法读取页面 DOM 信息"


async def _caption_with_vision(
    image_bytes: bytes, action: str, error: str
) -> str | None:
    api_key, base_url, model = resolve_vision_config()
    if not api_key or not base_url or not model:
        return None
    data_url = "data:image/png;base64," + base64.b64encode(image_bytes).decode("ascii")
    payload = {
        "model": model,
        "temperature": 0,
        "max_tokens": 500,
        "messages": [
            {
                "role": "user",
                "content": [
                    {
                        "type": "text",
                        "text": VISION_PROMPT.format(action=action, error=error),
                    },
                    {"type": "image_url", "image_url": {"url": data_url}},
                ],
            }
        ],
    }
    timeout = httpx.Timeout(vision_settings.timeout_ms / 1000)
    async with httpx.AsyncClient(timeout=timeout) as client:
        response = await client.post(
            f"{base_url}/chat/completions",
            headers={"Authorization": f"Bearer {api_key}"},
            json=payload,
        )
        response.raise_for_status()
        data = response.json()
    choices = data.get("choices") or []
    if not choices:
        return None
    content = (choices[0].get("message") or {}).get("content")
    if isinstance(content, list):
        content = "\n".join(
            str(block.get("text") or "")
            for block in content
            if isinstance(block, dict)
        )
    text = str(content or "").strip()
    return text or None


async def diagnose_stuck(page: Page, action: str, error: Exception) -> dict[str, Any]:
    """动作卡住/报错时：截图 + 转成文字 + 页面状态摘要，返回给上层模型自纠错。"""
    state = await _collect_page_state(page)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    safe_action = "".join(
        char if char.isalnum() or char in "-_." else "_" for char in action
    )
    image_bytes: bytes | None = None
    screenshot_path: str | None = None
    try:
        image_bytes = await page.screenshot(type="png", full_page=False)
        target_dir = Path("artifacts") / "stuck"
        target_dir.mkdir(parents=True, exist_ok=True)
        target = target_dir / f"{stamp}-{safe_action}.png"
        target.write_bytes(image_bytes)
        screenshot_path = str(target.resolve())
    except PlaywrightError:
        image_bytes = None

    screenshot_text: str | None = None
    source = "dom_fallback"
    vision_error: str | None = None
    if image_bytes is not None:
        try:
            screenshot_text = await _caption_with_vision(
                image_bytes, action, str(error)
            )
            if screenshot_text:
                source = "vision_model"
        except Exception as exc:  # noqa: BLE001 - 视觉模型失败时降级
            vision_error = str(exc)[:300]

    if not screenshot_text:
        dom_summary = _format_dom_summary(state)
        if vision_error:
            screenshot_text = (
                "视觉模型调用失败，以下为截图对应的页面 DOM 文本摘要：\n"
                + dom_summary
                + f"\n（视觉模型错误：{vision_error}）"
            )
        else:
            screenshot_text = (
                "未配置视觉模型，以下为截图对应的页面 DOM 文本摘要：\n" + dom_summary
            )
        source = "dom_fallback"

    has_dialog = bool(state.get("dialogs"))
    return {
        "stuck": True,
        "action": action,
        "error": str(error),
        "url": state.get("url", ""),
        "title": state.get("title", ""),
        "visible_dialogs": state.get("dialogs") or [],
        "has_unexpected_dialog": has_dialog,
        "toasts": state.get("toasts") or [],
        "form_errors": state.get("errors") or [],
        "visible_buttons": state.get("buttons") or [],
        "body_text_excerpt": state.get("body_text") or "",
        "screenshot_path": screenshot_path,
        "screenshot_text": screenshot_text,
        "screenshot_text_source": source,
        "guidance": (
            "工具已卡住并返回页面截图文字。若原因是参数/输入校验或格式问题，请根据 "
            "screenshot_text / form_errors 修正参数后重试；若原因是出现未预期弹窗、"
            "页面流程改版或找不到预期控件（截图/页面文本显示流程与预期不一致），"
            "说明自动化脚本需要更新 Playwright 逻辑，请停止重试并如实告诉用户无法自动完成及原因，"
            "不要反复重试或编造成功。"
        ),
    }
