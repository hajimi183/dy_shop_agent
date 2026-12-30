"""直接调用 happywan 图生视频模型：一段文本 + 一张照片 → 一段视频。"""

import asyncio
import hashlib
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from time import monotonic, sleep
from typing import Any
from urllib.parse import urlparse

import oss2
import requests
from langchain_core.tools import tool
from pydantic import BaseModel, Field, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[3]
ENV_FILE = PROJECT_ROOT / ".env"

I2V_PATH = "/api/v1/services/aigc/video-generation/video-synthesis"
TASK_PATH = "/api/v1/tasks/{task_id}"
FAILED_TASK_STATUSES = {"FAILED", "CANCELED", "UNKNOWN"}
HAPPYWAN_MODEL = "happywan"


class HappyWanSettings(BaseSettings):
    """happywan 调用配置：复用项目 .env 中的 DASHSCOPE_* 项。"""

    api_key: str = Field(min_length=1, repr=False)
    maas_host: str = Field(default="dashscope.aliyuncs.com", min_length=1)
    i2v_resolution: str = Field(default="1080P", min_length=1)
    i2v_duration: int = Field(default=5, ge=2, le=45)
    request_timeout_seconds: int = Field(default=180, ge=1, le=600)
    download_timeout_seconds: int = Field(default=120, ge=1, le=600)
    task_poll_interval_seconds: int = Field(default=5, ge=1, le=60)
    task_poll_timeout_seconds: int = Field(default=900, ge=60, le=7200)

    model_config = SettingsConfigDict(
        env_file=ENV_FILE,
        env_file_encoding="utf-8",
        env_prefix="DASHSCOPE_",
        extra="ignore",
        str_strip_whitespace=True,
    )


class HappyWanOssSettings(BaseSettings):
    """本地照片上传 OSS 换取可访问 URL，复用 Worker 已配置的 OSS 密钥。"""

    endpoint: str | None = None
    bucket: str | None = None
    access_key_id: str | None = None
    access_key_secret: str | None = None

    model_config = SettingsConfigDict(
        env_file=ENV_FILE,
        env_file_encoding="utf-8",
        env_prefix="BROWSER_WORKER_OSS_",
        extra="ignore",
        str_strip_whitespace=True,
    )

    @property
    def ready(self) -> bool:
        return bool(
            self.endpoint
            and self.bucket
            and self.access_key_id
            and self.access_key_secret
        )


class HappyWanOutputSettings(BaseSettings):
    """生成视频上传 OSS 后的链接有效期配置。"""

    video_url_expires_seconds: int = Field(default=604800, ge=60, le=604800)

    model_config = SettingsConfigDict(
        env_file=ENV_FILE,
        env_file_encoding="utf-8",
        env_prefix="HAPPYWAN_",
        extra="ignore",
        str_strip_whitespace=True,
    )


def _load_settings() -> HappyWanSettings:
    try:
        return HappyWanSettings()
    except ValidationError as error:
        names = {
            f"DASHSCOPE_{str(item['loc'][0]).upper()}"
            for item in error.errors()
            if item["loc"]
        }
        raise RuntimeError(
            "百炼服务配置不完整或格式错误，请检查："
            + "、".join(sorted(names))
        ) from error


@dataclass(frozen=True)
class VideoResult:
    video_bytes: bytes
    request_id: str


def _result_url(value: object, what: str) -> str:
    """只允许下载阿里云结果域名下的临时文件。"""
    if not isinstance(value, str) or not value:
        raise RuntimeError(f"{what}任务没有返回结果下载地址。")
    parsed = urlparse(value)
    hostname = (parsed.hostname or "").lower()
    if (
        parsed.scheme not in {"http", "https"}
        or not hostname.endswith(".aliyuncs.com")
        or parsed.username is not None
        or parsed.password is not None
    ):
        raise RuntimeError(f"{what}任务返回了不允许的下载地址。")
    return value


def _error_summary(payload: object) -> str:
    if not isinstance(payload, dict):
        return "响应不是 JSON 对象"
    code = payload.get("code") or "unknown"
    message = payload.get("message") or "未返回错误说明"
    request_id = payload.get("request_id") or "unknown"
    return f"code={code}, message={message}, request_id={request_id}"


def _image_mime(data: bytes, path: Path) -> tuple[str, str]:
    if data.startswith(b"\x89PNG"):
        return ".png", "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp", "image/webp"
    if data.startswith(b"\xff\xd8"):
        return ".jpg", "image/jpeg"
    suffix = path.suffix.lower() or ".jpg"
    mime = {".png": "image/png", ".webp": "image/webp"}.get(suffix, "image/jpeg")
    return suffix, mime


def _upload_to_oss(
    data: bytes,
    key: str,
    content_type: str,
    expires_seconds: int,
) -> str:
    settings = HappyWanOssSettings()
    if not settings.ready:
        raise RuntimeError(
            "未配置 BROWSER_WORKER_OSS_*，无法上传到阿里云 OSS；"
            "请在 .env 配齐 OSS 配置后重试。"
        )
    endpoint = settings.endpoint or ""
    if not endpoint.lower().startswith(("http://", "https://")):
        endpoint = f"https://{endpoint}"
    auth = oss2.Auth(settings.access_key_id, settings.access_key_secret)
    bucket = oss2.Bucket(auth, endpoint, settings.bucket)
    bucket.put_object(key, data, headers={"Content-Type": content_type})
    return bucket.sign_url("GET", key, expires_seconds, slash_safe=True)


def _upload_image_to_oss(data: bytes, path: Path) -> str:
    suffix, content_type = _image_mime(data, path)
    key = f"happywan/inputs/{hashlib.md5(data).hexdigest()}{suffix}"
    return _upload_to_oss(data, key, content_type, 3600)


def _resolve_image_url(image: str) -> str:
    """把用户给的照片转成 happywan 可访问的 URL。"""
    value = image.strip().strip('"').strip("'")
    if not value:
        raise ValueError("照片不能为空：请传本地图片路径或图片 URL。")
    if value.startswith(("http://", "https://", "data:image/")):
        return value
    path = Path(value).expanduser()
    if not path.is_absolute() and not path.exists():
        path = PROJECT_ROOT / path
    if not path.is_file():
        raise ValueError(f"照片文件不存在：{value}")
    data = path.read_bytes()
    if not data:
        raise ValueError(f"照片文件为空：{value}")
    if len(data) > 20 * 1024 * 1024:
        raise ValueError("照片文件超过 20MB，请压缩后再试。")
    return _upload_image_to_oss(data, path)


def _generate_happywan_video(
    prompt: str,
    image: str,
    duration: int | None = None,
) -> dict[str, Any]:
    normalized = (prompt or "").strip()
    if not normalized:
        raise ValueError("文本描述不能为空。")
    settings = _load_settings()
    selected_duration = duration or settings.i2v_duration
    if not 2 <= selected_duration <= 45:
        raise ValueError("视频时长必须在 2~45 秒之间。")

    image_url = _resolve_image_url(image)
    host = f"https://{settings.maas_host}"
    session = requests.Session()
    headers = {
        "Authorization": f"Bearer {settings.api_key}",
        "Content-Type": "application/json",
    }
    try:
        response = session.post(
            f"{host}{I2V_PATH}",
            headers={**headers, "X-DashScope-Async": "enable"},
            json={
                "model": HAPPYWAN_MODEL,
                "input": {
                    "prompt": normalized,
                    "media": [{"type": "first_frame", "url": image_url}],
                },
                "parameters": {
                    "reference_task_type": "auto",
                    "resolution": settings.i2v_resolution,
                    "ratio": "adaptive",
                    "duration": selected_duration,
                    "audio": True,
                },
            },
            timeout=settings.request_timeout_seconds,
        )
        try:
            body = response.json()
        except ValueError as error:
            raise RuntimeError(
                f"happywan 服务返回了非 JSON 响应（HTTP {response.status_code}）。"
            ) from error
        if response.status_code != 200:
            raise RuntimeError(f"创建 happywan 任务失败：{_error_summary(body)}")
        output = body.get("output")
        task_id = output.get("task_id") if isinstance(output, dict) else None
        if not task_id:
            raise RuntimeError(f"创建 happywan 任务失败：{_error_summary(body)}")

        deadline = monotonic() + settings.task_poll_timeout_seconds
        final_body: dict[str, Any] = {}
        while monotonic() < deadline:
            try:
                poll = session.get(
                    f"{host}{TASK_PATH.format(task_id=task_id)}",
                    headers={"Authorization": f"Bearer {settings.api_key}"},
                    timeout=settings.request_timeout_seconds,
                )
                poll_body = poll.json()
            except (requests.RequestException, ValueError) as error:
                raise RuntimeError(
                    f"查询 happywan 任务失败：{type(error).__name__}"
                ) from error
            if poll.status_code != 200:
                raise RuntimeError(
                    f"查询 happywan 任务失败：{_error_summary(poll_body)}"
                )
            poll_output = poll_body.get("output")
            if isinstance(poll_output, dict):
                status = str(poll_output.get("task_status") or "")
                if status == "SUCCEEDED":
                    final_body = poll_body
                    break
                if status in FAILED_TASK_STATUSES:
                    message = poll_output.get("message") or "任务失败，未返回原因。"
                    raise RuntimeError(
                        "happywan 任务失败："
                        f"{message}（request_id={poll_body.get('request_id', 'unknown')}）"
                    )
            sleep(settings.task_poll_interval_seconds)
        else:
            raise RuntimeError("happywan 任务超时未完成。")

        final_output = final_body.get("output")
        source_video_url = _result_url(
            final_output.get("video_url") if isinstance(final_output, dict) else None,
            "happywan",
        )
        download = session.get(
            source_video_url, timeout=settings.download_timeout_seconds
        )
        if download.status_code != 200 or len(download.content) < 10_000:
            raise RuntimeError(f"下载 happywan 视频失败（HTTP {download.status_code}）。")
    except requests.RequestException as error:
        raise RuntimeError(f"连接 happywan 服务失败：{type(error).__name__}") from error
    finally:
        session.close()

    # 视频只保存在内存中并直接上传到 OSS，不在本机磁盘落文件
    expires = HappyWanOutputSettings().video_url_expires_seconds
    safe_task = re.sub(r"[^A-Za-z0-9_-]", "", str(task_id))[:40]
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    object_key = f"happywan/videos/{stamp}-{safe_task}.mp4"
    output_url = _upload_to_oss(
        download.content, object_key, "video/mp4", expires
    )
    return {
        "model": HAPPYWAN_MODEL,
        "duration": selected_duration,
        "resolution": settings.i2v_resolution,
        "request_id": str(final_body.get("request_id") or "unknown"),
        "video_url": output_url,
        "object_key": object_key,
        "expires_in": expires,
    }


class HappyWanVideoInput(BaseModel):
    prompt: str = Field(
        min_length=1,
        description="视频文本描述：画面内容、人物动作、镜头运动、台词或氛围",
    )
    image: str = Field(
        min_length=1,
        description="一张照片：本地图片绝对路径，或可公开访问的图片 URL",
    )
    duration: int | None = Field(
        default=None,
        ge=2,
        le=45,
        description="视频时长（秒），范围 2~45，省略时使用默认值",
    )


@tool("happywan_generate_video", args_schema=HappyWanVideoInput)
async def happywan_generate_video(
    prompt: str,
    image: str,
    duration: int | None = None,
) -> dict[str, Any]:
    """直接调用 happywan 图生视频模型：传入一段文本和一张照片生成视频。happywan 支持原生音频/人声对白（已开启 audio=true），画面比例跟随输入照片。生成完成后自动上传到阿里云 OSS，不在本地保存文件，返回可访问的 OSS 视频链接（video_url）与对象键。不做剧本、分镜等中间步骤。"""
    try:
        result = await asyncio.to_thread(
            _generate_happywan_video, prompt, image, duration
        )
    except Exception as exc:  # noqa: BLE001 - 明确把失败原因返回给 Agent
        return {"ok": False, "model": HAPPYWAN_MODEL, "error": str(exc)}
    return {"ok": True, **result}
