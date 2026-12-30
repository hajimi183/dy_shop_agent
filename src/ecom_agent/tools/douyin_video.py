from typing import Any, Literal

from langchain_core.tools import tool
from pydantic import BaseModel, Field

from ecom_agent.browser.client import run_action

DEFAULT_SHOP_ID = "default"


class DouyinCreatorLoginInput(BaseModel):
    shop_id: str = Field(
        default=DEFAULT_SHOP_ID, description="店铺 ID，可省略，默认当前店铺"
    )


class DouyinVideoUploadInput(BaseModel):
    """把视频上传到抖音创作者中心并发布；关键参数会先触发人工确认弹窗。"""

    shop_id: str = Field(
        default=DEFAULT_SHOP_ID, description="店铺 ID，可省略，默认当前店铺"
    )
    title: str = Field(description="作品标题，最多 30 个字符")
    video_url: str | None = Field(
        default=None,
        description=(
            "视频链接（http/https），优先使用：video_agent 生成视频返回的 OSS video_url，"
            "或用户提供的视频链接；线上部署必须用视频链接，禁止向用户索要本地文件路径"
        ),
    )
    file_path: str | None = Field(
        default=None,
        description=(
            "服务器本地视频路径（仅兼容旧调用/服务器已有文件的场景，可选）；"
            "不要要求用户提供其个人电脑上的本地路径"
        ),
    )
    description: str | None = Field(
        default=None, description="作品简介/正文描述，可选"
    )
    tags: list[str] = Field(
        default_factory=list,
        description='话题标签列表，不需要带 #，例如 ["AI短剧", "好物推荐"]',
    )
    publish_strategy: Literal["immediate", "scheduled"] = Field(
        default="immediate",
        description="发布策略：immediate 立即发布；scheduled 定时发布",
    )
    publish_time: str | None = Field(
        default=None,
        description="定时发布时间，格式 YYYY-MM-DD HH:MM；仅 publish_strategy=scheduled 时必填",
    )
    declaration: str | None = Field(
        default="内容由AI生成",
        description="自主声明类型，默认「内容由AI生成」；传空字符串表示不设置声明",
    )
    hint: str | None = Field(
        default=None,
        description=(
            "给人工确认弹窗的动态提示，例如上次平台校验报错或最新要求；"
            "会展示给用户，用户填写的值会覆盖模型参数"
        ),
    )
    field_hints: dict[str, str] | None = Field(
        default=None,
        description=(
            "按字段给出的动态要求，例如 {'title': '不超过 30 个字符'}，"
            "会显示在人工确认弹窗对应字段的说明中"
        ),
    )
    confirm: bool = Field(
        default=False, description="明确确认发布视频时必须为 true（人工确认后自动置 true）"
    )


@tool("douyin_creator_login", args_schema=DouyinCreatorLoginInput)
async def douyin_creator_login(shop_id: str = DEFAULT_SHOP_ID) -> dict[str, Any]:
    """获取抖音创作者中心登录二维码地址；上传视频前未登录或登录过期时用它扫码登录服务器浏览器。"""
    return await run_action(shop_id=shop_id, action="douyin.login", payload={})


@tool("douyin_video_upload", args_schema=DouyinVideoUploadInput)
async def douyin_video_upload(
    title: str,
    video_url: str | None = None,
    file_path: str | None = None,
    description: str | None = None,
    tags: list[str] | None = None,
    publish_strategy: Literal["immediate", "scheduled"] = "immediate",
    publish_time: str | None = None,
    declaration: str | None = "内容由AI生成",
    confirm: bool = False,
    hint: str | None = None,
    field_hints: dict[str, str] | None = None,
    shop_id: str = DEFAULT_SHOP_ID,
) -> dict[str, Any]:
    """把视频上传到抖音创作者中心并发布（高风险写操作，必须 confirm=true，会先触发人工确认弹窗）：打开创作者中心上传页 → 获取视频（优先下载 video_url 指向的远程视频，线上环境用 video_agent 生成的 OSS 链接；兼容服务器已有 file_path）→ 填写作品标题、正文描述与话题标签 → 设置自主声明（默认 内容由AI生成）→ 按策略立即发布或定时发布 → 点击发布并等待跳转到作品管理页确认。未登录时会返回 login_required，需先扫码登录创作者中心。发布成功后同一浏览器仍保留抖店登录态，可直接继续抖店商品操作。返回 status（completed 成功确认 / failed 失败 / unverified 未确认）、verified、title、url、message。注意：线上部署不要向用户索要其电脑上的本地视频路径，应使用 video_url。"""
    payload: dict[str, Any] = {
        "title": title,
        "tags": list(tags or []),
        "publish_strategy": publish_strategy,
        "confirm": confirm,
    }
    optional_fields = {
        "video_url": video_url,
        "file_path": file_path,
        "description": description,
        "publish_time": publish_time,
        "declaration": declaration,
    }
    for key, value in optional_fields.items():
        if value is not None:
            payload[key] = value
    return await run_action(shop_id=shop_id, action="douyin.upload_video", payload=payload)
