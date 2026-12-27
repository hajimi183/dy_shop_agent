from ecom_agent.config.base_settings import BaseSettingsWithEnv
from ecom_agent.config.openai_settings import openai_settings


class VisionSettings(BaseSettingsWithEnv):
    """卡住截图转文字所需的视觉模型配置（可选，未配置时降级为页面 DOM 文本摘要）。"""

    api_key: str | None = None
    base_url: str | None = None
    model: str | None = None
    timeout_ms: int = 60_000

    model_config = {
        "env_prefix": "VISION_",
        "env_file": ".env",
        "extra": "ignore",
    }


vision_settings = VisionSettings()


def resolve_vision_config() -> tuple[str | None, str, str | None]:
    """返回 (api_key, base_url, model)；未配置视觉模型时 model 为 None。"""
    api_key = vision_settings.api_key or openai_settings.api_key
    base_url = (vision_settings.base_url or openai_settings.base_url or "").rstrip("/")
    model = vision_settings.model
    if not model:
        candidate = openai_settings.default_model or ""
        lowered = candidate.lower()
        if any(
            keyword in lowered
            for keyword in ("vl", "vision", "gpt-4o", "gpt-4.1", "claude", "gemini", "omni")
        ):
            model = candidate
    return api_key, base_url, model
