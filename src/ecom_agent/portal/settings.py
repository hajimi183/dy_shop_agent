from pydantic_settings import BaseSettings, SettingsConfigDict


class PortalSettings(BaseSettings):
    host: str = "127.0.0.1"
    port: int = 8933
    # 复用现有 PostgreSQL；未单独配置时回退到 DOUYIN_REVIEWS_DATABASE_URL
    database_url: str = ""
    # 浏览器上下文加密密钥；未配置时无法读写 browser_states
    state_secret: str = ""
    admin_username: str = "admin"
    admin_password: str = ""
    # 登录 JWT 有效期（天）
    token_ttl_days: int = 7
    cors_origins: str = "http://127.0.0.1:5173,http://localhost:5173"
    # 绑定用浏览器：默认有头启动（无头模式更容易被平台风控导致扫码不生效）
    browser_channel: str = "msedge"
    bind_headless: bool = False
    bind_timeout_seconds: int = 300

    model_config = SettingsConfigDict(
        env_prefix="PORTAL_",
        env_file=".env",
        extra="ignore",
    )


portal_settings = PortalSettings()
