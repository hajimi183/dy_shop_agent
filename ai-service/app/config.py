import os
from dataclasses import dataclass, field


def _bool(name: str, default: bool) -> bool:
    return os.getenv(name, str(default)).lower() in ("1", "true", "yes", "on")


@dataclass
class Settings:
    java_api_base: str = field(default_factory=lambda: os.getenv("JAVA_API_BASE", "http://127.0.0.1:18080"))
    ai_mock: bool = field(default_factory=lambda: _bool("AI_MOCK_MODE", True))
    openai_api_key: str = field(default_factory=lambda: os.getenv("OPENAI_API_KEY", ""))
    openai_base_url: str = field(default_factory=lambda: os.getenv("OPENAI_BASE_URL", ""))
    # 模型分层路由：主AI用最强模型，写代码/跑测试用便宜一档，运营员工与文本用更便宜的模型
    model_plan: str = field(default_factory=lambda: os.getenv("AI_MODEL_PLAN", "gpt-4o"))
    model_code: str = field(default_factory=lambda: os.getenv("AI_MODEL_CODE", "gpt-4o-mini"))
    model_ops: str = field(default_factory=lambda: os.getenv("AI_MODEL_OPS", "gpt-4o-mini"))
    model_text: str = field(default_factory=lambda: os.getenv("AI_MODEL_TEXT", "gpt-4o-mini"))
    daily_budget: float = field(default_factory=lambda: float(os.getenv("AI_DAILY_BUDGET", "50")))
    auto_schedule: bool = field(default_factory=lambda: _bool("AI_AUTO_SCHEDULE", True))
    db_path: str = field(default_factory=lambda: os.getenv(
        "AI_DB_PATH",
        os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "ai.db"),
    ))


settings = Settings()
