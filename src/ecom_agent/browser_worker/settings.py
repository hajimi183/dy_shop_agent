from pathlib import Path

from ecom_agent.config.base_settings import BaseSettingsWithEnv


class WorkerSettings(BaseSettingsWithEnv):
    host: str = "127.0.0.1"
    port: int = 8931
    home_url: str = "https://fxg.jinritemai.com/"
    create_url: str = "https://fxg.jinritemai.com/ffa/g/create"
    draft_url: str = "https://fxg.jinritemai.com/ffa/g/draft"
    product_list_url: str = "https://fxg.jinritemai.com/ffa/g/list"
    all_list_url: str = "https://fxg.jinritemai.com/ffa/g/list?tab=all"
    pending_review_list_url: str = (
        "https://fxg.jinritemai.com/ffa/g/list?sov_goodsType=0&tab=releaseRecord_in_progress"
    )
    rejected_list_url: str = (
        "https://fxg.jinritemai.com/ffa/g/list?tab=releaseRecord_fail"
    )
    banned_list_url: str = (
        "https://fxg.jinritemai.com/ffa/g/list?sov_draft_status=0&sov_goodsType=0&tab=forbidden"
    )
    profile_dir: Path = Path.home() / ".ecom_agent" / "browser-profile"
    qr_image_path: Path = Path("artifacts") / "login-qr.png"
    channel: str | None = "msedge"
    headless: bool = False
    timeout_ms: int = 30_000
    slow_mo_ms: int = 0

    model_config = {
        "env_prefix": "BROWSER_WORKER_",
        "env_file": ".env",
        "extra": "ignore",
    }


worker_settings = WorkerSettings()
