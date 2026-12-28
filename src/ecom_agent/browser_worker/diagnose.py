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

VISION_PROMPT = """我在通过 Playwright 自动操作抖店后台浏览器。页面要填的数据和点击顺序都是脚本里写死的，如果遇到格式不对、平台校验报错、弹窗或者页面流程变化，脚本就会卡住或点击失败。
现在出问题了，我的 Playwright 流程卡在这里了，你帮我看下问题出在哪、为什么卡住。
当前执行动作：{action}
Playwright 报错：{error}
截图说明：{focus_desc}
页面 DOM 辅助信息（整页范围，可能比截图更全）：
{dom_state}

请用中文简洁回答，只依据截图和辅助信息，不要编造；如果截图与 DOM 辅助信息矛盾，请指出：
1. 当前页面停在哪一步、处于什么状态（例如商品材料页、商品信息表单、订单发货弹窗、登录页等）；
2. 是否有弹窗、Toast、表单校验错误或其它异常提示，有的话请原样引用关键文字；
3. 判断卡住原因属于哪类：输入数据/格式不符合要求、未登录/验证码、页面还在加载、出现意外弹窗阻挡、还是页面流程改版（脚本选择器/步骤与当前页面对不上）；
4. 处理建议：如果是参数或格式问题，明确说明要改哪个字段、应该改成什么格式；如果是意外弹窗、流程改版或脚本问题，明确说明 Playwright 脚本无法靠改参数解决，需要人工修改自动化逻辑。"""

FOCUS_FAILURE_JS = """() => {
    const compact = el => (el.innerText || '').replace(/\\s+/g, ' ').trim();
    const visible = el => {
        const rect = el.getBoundingClientRect();
        const style = getComputedStyle(el);
        return rect.width > 0 && rect.height > 0
            && style.display !== 'none'
            && style.visibility !== 'hidden'
            && style.opacity !== '0';
    };
    const inViewport = el => {
        const rect = el.getBoundingClientRect();
        return rect.bottom > 0 && rect.top < window.innerHeight
            && rect.right > 0 && rect.left < window.innerWidth;
    };
    const errorEls = Array.from(
        document.querySelectorAll('.ecom-g-form-item-explain-error, [class*="explain-error"]')
    ).filter(visible).filter(el => compact(el).length > 0);
    const offscreenError = errorEls.find(el => !inViewport(el));
    if (offscreenError) {
        offscreenError.scrollIntoView({ block: 'center', inline: 'center' });
        return { kind: 'form_error', text: compact(offscreenError).slice(0, 120) };
    }
    const toastEls = Array.from(
        document.querySelectorAll(
            '.ecom-g-message, .ecom-g-message-notice-content, '
            + '.ecom-g-notification, [class*="toast"], '
            + '[class*="Toast"], [role=alert]'
        )
    ).filter(visible).filter(el => compact(el).length > 0);
    const offscreenToast = toastEls.find(el => !inViewport(el));
    if (offscreenToast) {
        offscreenToast.scrollIntoView({ block: 'center', inline: 'center' });
        return { kind: 'toast', text: compact(offscreenToast).slice(0, 120) };
    }
    const dialogs = Array.from(
        document.querySelectorAll('[role=dialog], [class*=modal], [class*=Modal]')
    ).filter(visible).filter(el => {
        const rect = el.getBoundingClientRect();
        return rect.width >= 120 && rect.height >= 60;
    });
    if (dialogs.length) {
        return { kind: 'dialog', text: compact(dialogs[0]).slice(0, 120) };
    }
    if (errorEls.length) {
        return { kind: 'form_error', text: compact(errorEls[0]).slice(0, 120) };
    }
    if (toastEls.length) {
        return { kind: 'toast', text: compact(toastEls[0]).slice(0, 120) };
    }
    return { kind: 'current_viewport', text: '' };
}"""

FOCUS_DESCRIPTIONS = {
    "form_error": "已滚动到表单校验错误位置截图",
    "toast": "已滚动到页面提示位置截图",
    "dialog": "页面存在弹窗，按当前视口截图",
    "current_viewport": "按报错时滚动位置截取当前视口",
}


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


async def _focus_failure_area(page: Page) -> dict[str, str]:
    """截图前把视口带到失败相关位置：弹窗不滚动，错误/提示若在视口外则滚到可见。"""
    try:
        result = await page.evaluate(FOCUS_FAILURE_JS)
    except PlaywrightError:
        return {"kind": "current_viewport", "text": ""}
    if not isinstance(result, dict):
        return {"kind": "current_viewport", "text": ""}
    kind = str(result.get("kind") or "current_viewport")
    return {"kind": kind, "text": str(result.get("text") or "")}


async def _caption_with_vision(
    image_bytes: bytes,
    action: str,
    error: str,
    dom_state: str,
    focus: dict[str, str],
) -> str | None:
    api_key, base_url, model = resolve_vision_config()
    if not api_key or not base_url or not model:
        return None
    data_url = "data:image/png;base64," + base64.b64encode(image_bytes).decode("ascii")
    focus_kind = focus.get("kind") or "current_viewport"
    focus_desc = FOCUS_DESCRIPTIONS.get(focus_kind, FOCUS_DESCRIPTIONS["current_viewport"])
    if focus.get("text"):
        focus_desc += f"（定位元素：{focus['text']}）"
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
                        "text": VISION_PROMPT.format(
                            action=action,
                            error=error,
                            focus_desc=focus_desc,
                            dom_state=dom_state[:1800],
                        ),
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
    """动作卡住/报错时：定位失败区域截图 + 转成文字 + 页面状态摘要，返回给上层模型自纠错。"""
    state = await _collect_page_state(page)
    dom_summary = _format_dom_summary(state)
    focus = await _focus_failure_area(page)
    try:
        viewport = await page.evaluate(
            "() => ({ width: window.innerWidth, height: window.innerHeight, "
            "scroll_y: Math.round(window.scrollY), "
            "page_height: Math.max(document.body.scrollHeight, document.documentElement.scrollHeight) })"
        )
    except PlaywrightError:
        viewport = {}
    if focus.get("kind") in {"form_error", "toast"}:
        try:
            await page.wait_for_timeout(350)
        except PlaywrightError:
            pass
    stamp = time.strftime("%Y%m%d-%H%M%S")
    millis = int(time.time() * 1000) % 1000
    safe_action = "".join(
        char if char.isalnum() or char in "-_." else "_" for char in action
    )
    image_bytes: bytes | None = None
    screenshot_path: str | None = None
    try:
        image_bytes = await page.screenshot(type="png", full_page=False)
        target_dir = Path("artifacts") / "stuck"
        target_dir.mkdir(parents=True, exist_ok=True)
        target = target_dir / f"{stamp}-{millis:03d}-{safe_action}.png"
        if image_bytes:
            target.write_bytes(image_bytes)
            screenshot_path = str(target.resolve())
    except Exception:  # noqa: BLE001 - 截图/写盘失败降级为 DOM 摘要
        image_bytes = None

    screenshot_text: str | None = None
    source = "dom_fallback"
    vision_error: str | None = None
    if image_bytes is not None:
        try:
            screenshot_text = await _caption_with_vision(
                image_bytes, action, str(error), dom_summary, focus
            )
            if screenshot_text:
                source = "vision_model"
        except Exception as exc:  # noqa: BLE001 - 视觉模型失败时降级
            vision_error = str(exc)[:300]

    if not screenshot_text:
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
        "screenshot_scope": "viewport",
        "screenshot_focus": focus.get("kind") or "current_viewport",
        "page_viewport": viewport,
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
