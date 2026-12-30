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
    selling_list_url: str = (
        "https://fxg.jinritemai.com/ffa/g/list?sov_goodsType=0&sov_offline_type=&tab=onSale"
    )
    sold_out_list_url: str = (
        "https://fxg.jinritemai.com/ffa/g/list?sov_draft_status=0&sov_goodsType=0&tab=sellOut"
    )
    off_shelf_list_url: str = "https://fxg.jinritemai.com/ffa/g/list?tab=offline"
    pending_review_list_url: str = (
        "https://fxg.jinritemai.com/ffa/g/list?sov_goodsType=0&tab=releaseRecord_in_progress"
    )
    rejected_list_url: str = (
        "https://fxg.jinritemai.com/ffa/g/list?tab=releaseRecord_fail"
    )
    banned_list_url: str = (
        "https://fxg.jinritemai.com/ffa/g/list?sov_draft_status=0&sov_goodsType=0&tab=forbidden"
    )
    passed_list_url: str = (
        "https://fxg.jinritemai.com/ffa/g/list?sov_goodsType=0&tab=releaseRecord_success"
    )
    order_list_url: str = "https://fxg.jinritemai.com/ffa/morder/order/list"
    order_detail_url: str = "https://fxg.jinritemai.com/ffa/morder/order/detail"
    aftersale_list_url: str = (
        "https://fxg.jinritemai.com/ffa/merchant-aftersale-workbench/aftersale/list"
    )
    aftersale_detail_url: str = (
        "https://fxg.jinritemai.com/ffa/maftersale/aftersale/detail-v3"
    )
    coupon_list_url: str = "https://fxg.jinritemai.com/ffa/marketing/coupon/home?tab=manage"
    alliance_url: str = "https://fxg.jinritemai.com/ffa/buyin/shop_smallshop"
    im_workspace_url: str = "https://im.jinritemai.com/pc_seller_v2/main/workspace"
    im_knowledge_base_url: str = (
        "https://im.jinritemai.com/pc_seller_v2/main/intelligent/subApp/knowledge-base"
    )
    im_knowledge_doc_url: str = (
        "https://im.jinritemai.com/pc_seller_v2/main/intelligent/subApp/knowledge-base/document-management"
    )
    douyin_upload_url: str = "https://creator.douyin.com/creator-micro/content/upload"
    douyin_manage_url: str = "https://creator.douyin.com/creator-micro/content/manage"
    profile_dir: Path = Path.home() / ".ecom_agent" / "browser-profile"
    qr_image_path: Path = Path("artifacts") / "login-qr.png"
    douyin_qr_image_path: Path = Path("artifacts") / "douyin-creator-login-qr.png"
    # 登录二维码上传到阿里云 OSS；未配置时退回本地 file:// 地址（仅本机可用）
    oss_endpoint: str | None = None
    oss_bucket: str | None = None
    oss_access_key_id: str | None = None
    oss_access_key_secret: str | None = None
    oss_qr_object_key: str = "login-qr/latest.png"
    oss_douyin_qr_object_key: str = "login-qr/douyin-creator.png"
    oss_qr_url_expires_seconds: int = 600
    channel: str | None = "msedge"
    headless: bool = False
    timeout_ms: int = 30_000
    slow_mo_ms: int = 0
    action_timeout_seconds: int = 150
    # 视频上传与发布可能等待上传完成/平台转码，单独放宽超时
    douyin_upload_timeout_seconds: int = 600

    model_config = {
        "env_prefix": "BROWSER_WORKER_",
        "env_file": ".env",
        "extra": "ignore",
    }


worker_settings = WorkerSettings()
