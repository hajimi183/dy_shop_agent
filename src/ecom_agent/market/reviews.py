"""抖音商城热销商品差评采集与 PostgreSQL 缓存。

优先查询 PostgreSQL 缓存；没有缓存或 force_refresh=True 时调用
deploy/douyin_mall_reviews.py（ADB 操作手机）采集并写回数据库。
"""

from __future__ import annotations

import csv
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

import psycopg
from dotenv import load_dotenv
from psycopg.rows import dict_row

load_dotenv(Path(__file__).resolve().parents[3] / ".env")

PRODUCT_SCOPE = "抖音商城按关键词搜索并选择销量排序后的第 1 个商品"
DEFAULT_OUTPUT_RELATIVE = Path(".ecom_agent") / "douyin_reviews"
_ADB_LOCK = threading.Lock()

_SCHEMA_STATEMENTS = (
    """
    CREATE TABLE IF NOT EXISTS review_searches (
        keyword TEXT PRIMARY KEY,
        product_scope TEXT,
        product_title TEXT,
        requested_count INTEGER,
        collected_count INTEGER,
        csv_path TEXT,
        source TEXT,
        collected_at TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS negative_reviews (
        id BIGSERIAL PRIMARY KEY,
        keyword TEXT NOT NULL,
        idx INTEGER,
        username TEXT,
        review_time TEXT,
        spec TEXT,
        content TEXT NOT NULL,
        views TEXT,
        useful TEXT,
        collected_at TEXT
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_negative_reviews_keyword ON negative_reviews(keyword)",
)


class ReviewCollectionError(RuntimeError):
    """ADB 差评采集失败。"""


class ReviewDatabaseError(ReviewCollectionError):
    """PostgreSQL 连接或读写失败。"""


def _normalize_keyword(keyword: str) -> str:
    text = str(keyword or "").strip()
    if not text:
        raise ValueError("关键词不能为空")
    if len(text) > 50:
        raise ValueError("关键词过长，最多 50 个字符")
    if re.search(r'[\\/:*?"<>|\r\n]', text):
        raise ValueError('关键词不能包含 \\ / : * ? " < > | 等文件名特殊字符')
    return text


def _database_url() -> str:
    url = os.getenv("DOUYIN_REVIEWS_DATABASE_URL") or os.getenv("REVIEWS_DATABASE_URL")
    if not url:
        raise ReviewDatabaseError(
            "未配置 PostgreSQL：请在 .env 中设置 DOUYIN_REVIEWS_DATABASE_URL="
            "postgresql://用户:密码@主机:5432/数据库名"
        )
    return url


def _ensure_schema(conn: psycopg.Connection[Any]) -> None:
    for statement in _SCHEMA_STATEMENTS:
        conn.execute(statement)
    conn.commit()


@contextmanager
def _connect() -> Iterator[psycopg.Connection[Any]]:
    try:
        conn = psycopg.connect(
            _database_url(),
            row_factory=dict_row,  # pyright: ignore[reportArgumentType]
            connect_timeout=5,
        )
    except psycopg.Error as exc:
        raise ReviewDatabaseError(f"连接 PostgreSQL 失败：{str(exc).strip()}") from exc
    try:
        _ensure_schema(conn)
        yield conn
        conn.commit()
    except psycopg.Error as exc:
        conn.rollback()
        raise ReviewDatabaseError(f"PostgreSQL 操作失败：{str(exc).strip()}") from exc
    finally:
        conn.close()


def _output_dir() -> Path:
    env = os.getenv("DOUYIN_REVIEW_OUTPUT_DIR")
    if env:
        path = Path(env).expanduser()
    else:
        path = Path.home() / DEFAULT_OUTPUT_RELATIVE
    path.mkdir(parents=True, exist_ok=True)
    return path


def review_script_path() -> Path:
    env = os.getenv("DOUYIN_REVIEWS_SCRIPT")
    if env:
        return Path(env).expanduser()
    return Path(__file__).resolve().parents[3] / "deploy" / "douyin_mall_reviews.py"


def _csv_path(keyword: str, count: int) -> Path:
    return _output_dir() / f"抖音商城_{keyword}_差评_{count}条.csv"


def parse_reviews_csv(path: Path) -> list[dict[str, Any]]:
    """解析 douyin_mall_reviews.py 导出的 CSV，统一字段名。"""
    reviews: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        for row_no, row in enumerate(reader, 1):
            content = str(row.get("评价内容") or "").strip()
            if not content:
                continue
            raw_index = str(row.get("序号") or "").strip()
            try:
                index = int(raw_index)
            except ValueError:
                index = row_no
            reviews.append(
                {
                    "index": index,
                    "user": str(row.get("用户名") or "").strip(),
                    "time": str(row.get("时间") or "").strip(),
                    "spec": str(row.get("已购规格") or "").strip(),
                    "content": content,
                    "views": str(row.get("浏览") or "").strip(),
                    "useful": str(row.get("有用") or "").strip(),
                }
            )
    return reviews


def _save_reviews(
    *,
    keyword: str,
    product_scope: str,
    product_title: str,
    reviews: list[dict[str, Any]],
    requested_count: int,
    csv_path: str,
    source: str,
    collected_at: str | None = None,
) -> None:
    timestamp = collected_at or datetime.now().astimezone().isoformat(timespec="seconds")
    with _connect() as conn:
        conn.execute("DELETE FROM negative_reviews WHERE keyword = %s", (keyword,))
        with conn.cursor() as cur:
            cur.executemany(
                """
                INSERT INTO negative_reviews
                    (keyword, idx, username, review_time, spec, content, views, useful, collected_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                [
                    (
                        keyword,
                        int(item.get("index") or position),
                        str(item.get("user") or ""),
                        str(item.get("time") or ""),
                        str(item.get("spec") or ""),
                        str(item.get("content") or ""),
                        str(item.get("views") or ""),
                        str(item.get("useful") or ""),
                        timestamp,
                    )
                    for position, item in enumerate(reviews, 1)
                ],
            )
        conn.execute(
            """
            INSERT INTO review_searches
                (keyword, product_scope, product_title, requested_count,
                 collected_count, csv_path, source, collected_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (keyword) DO UPDATE SET
                product_scope = EXCLUDED.product_scope,
                product_title = EXCLUDED.product_title,
                requested_count = EXCLUDED.requested_count,
                collected_count = EXCLUDED.collected_count,
                csv_path = EXCLUDED.csv_path,
                source = EXCLUDED.source,
                collected_at = EXCLUDED.collected_at
            """,
            (
                keyword,
                product_scope,
                product_title,
                int(requested_count),
                len(reviews),
                csv_path,
                source,
                timestamp,
            ),
        )


def _get_cached(
    keyword: str, limit: int
) -> tuple[dict[str, Any], list[dict[str, Any]], int] | None:
    with _connect() as conn:
        meta = conn.execute(
            "SELECT * FROM review_searches WHERE keyword = %s", (keyword,)
        ).fetchone()
        if meta is None:
            return None
        count_row = conn.execute(
            "SELECT COUNT(*) AS total FROM negative_reviews WHERE keyword = %s",
            (keyword,),
        ).fetchone()
        total = int(count_row["total"]) if count_row else 0
        if total == 0:
            return None
        rows = conn.execute(
            """
            SELECT idx, username, review_time, spec, content, views, useful
            FROM negative_reviews
            WHERE keyword = %s
            ORDER BY idx, id
            LIMIT %s
            """,
            (keyword, limit),
        ).fetchall()
        reviews = [
            {
                "index": int(row["idx"] or 0),
                "user": str(row["username"] or ""),
                "time": str(row["review_time"] or ""),
                "spec": str(row["spec"] or ""),
                "content": str(row["content"] or ""),
                "views": str(row["views"] or ""),
                "useful": str(row["useful"] or ""),
            }
            for row in rows
        ]
        return dict(meta), reviews, total


def list_cached_searches() -> list[dict[str, Any]]:
    """列出数据库中已缓存的全部关键词及其采集信息。"""
    with _connect() as conn:
        rows = conn.execute(
            """
            SELECT
                s.keyword,
                s.product_scope,
                s.product_title,
                s.requested_count,
                s.collected_count,
                s.csv_path,
                s.source,
                s.collected_at,
                COUNT(r.id)::int AS review_count
            FROM review_searches AS s
            LEFT JOIN negative_reviews AS r ON r.keyword = s.keyword
            GROUP BY
                s.keyword, s.product_scope, s.product_title, s.requested_count,
                s.collected_count, s.csv_path, s.source, s.collected_at
            ORDER BY s.collected_at DESC, s.keyword
            """
        ).fetchall()
        return [dict(row) for row in rows]


def get_stored_reviews(
    keyword: str = "",
    limit: int = 200,
    offset: int = 0,
) -> dict[str, Any]:
    """只读查询数据库中的差评（用于页面回显，不触发 ADB 采集）。"""
    limit = max(1, min(int(limit), 500))
    offset = max(0, int(offset))
    norm_keyword = str(keyword or "").strip()
    with _connect() as conn:
        if not norm_keyword:
            latest = conn.execute(
                "SELECT keyword FROM review_searches ORDER BY collected_at DESC, keyword LIMIT 1"
            ).fetchone()
            if latest is None:
                return {
                    "ok": True,
                    "keyword": "",
                    "found": False,
                    "meta": None,
                    "total": 0,
                    "limit": limit,
                    "offset": offset,
                    "reviews": [],
                }
            norm_keyword = str(latest["keyword"])
        meta = conn.execute(
            "SELECT * FROM review_searches WHERE keyword = %s", (norm_keyword,)
        ).fetchone()
        if meta is None:
            return {
                "ok": True,
                "keyword": norm_keyword,
                "found": False,
                "meta": None,
                "total": 0,
                "limit": limit,
                "offset": offset,
                "reviews": [],
            }
        count_row = conn.execute(
            "SELECT COUNT(*) AS total FROM negative_reviews WHERE keyword = %s",
            (norm_keyword,),
        ).fetchone()
        total = int(count_row["total"]) if count_row else 0
        rows = conn.execute(
            """
            SELECT idx, username, review_time, spec, content, views, useful
            FROM negative_reviews
            WHERE keyword = %s
            ORDER BY idx, id
            LIMIT %s OFFSET %s
            """,
            (norm_keyword, limit, offset),
        ).fetchall()
        reviews = [
            {
                "index": int(row["idx"] or 0),
                "user": str(row["username"] or ""),
                "time": str(row["review_time"] or ""),
                "spec": str(row["spec"] or ""),
                "content": str(row["content"] or ""),
                "views": str(row["views"] or ""),
                "useful": str(row["useful"] or ""),
            }
            for row in rows
        ]
        meta_out = dict(meta)
        meta_out["review_count"] = total
        return {
            "ok": True,
            "keyword": norm_keyword,
            "found": True,
            "meta": meta_out,
            "total": total,
            "limit": limit,
            "offset": offset,
            "reviews": reviews,
        }


def _adb_command() -> str:
    adb = shutil.which("adb")
    if not adb:
        raise ReviewCollectionError(
            "未找到 adb 命令：请安装 Android Platform Tools 并把 adb 加入系统 PATH"
        )
    return adb


def _ensure_device_ready(adb: str) -> None:
    try:
        proc = subprocess.run(
            [adb, "devices"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise ReviewCollectionError(f"执行 adb devices 失败：{exc}") from exc

    lines = [
        line.strip()
        for line in (proc.stdout or "").splitlines()
        if line.strip()
        and not line.strip().startswith("List of devices")
        and not line.strip().startswith("*")
    ]
    ready: list[str] = []
    blocked: list[str] = []
    for line in lines:
        parts = line.split()
        if len(parts) >= 2 and parts[1] == "device":
            ready.append(parts[0])
        elif len(parts) >= 2:
            blocked.append(line)
    if not ready:
        detail = f"（当前状态：{'；'.join(blocked[:3])}）" if blocked else "（adb devices 为空）"
        raise ReviewCollectionError(
            "未检测到可用的安卓设备"
            + detail
            + "。请用 USB 连接手机、开启 USB 调试、在手机上允许调试并解锁屏幕后重试"
        )


def collect_via_adb(keyword: str, count: int) -> tuple[list[dict[str, Any]], Path, str]:
    """调用现有 ADB 脚本采集差评，返回 (reviews, csv_path, 日志尾部)。"""
    script = review_script_path()
    if not script.exists():
        raise ReviewCollectionError(f"ADB 差评脚本不存在：{script}")

    csv_path = _csv_path(keyword, count)
    if csv_path.exists():
        csv_path.unlink()

    with _ADB_LOCK:
        adb = _adb_command()
        _ensure_device_ready(adb)
        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUTF8"] = "1"
        env["DOUYIN_REVIEW_OUTPUT_DIR"] = str(csv_path.parent)
        started = time.monotonic()
        try:
            proc = subprocess.run(
                [sys.executable, str(script), keyword, str(count)],
                cwd=str(script.parent),
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=600,
            )
        except subprocess.TimeoutExpired as exc:
            raise ReviewCollectionError(
                "ADB 差评采集超时（600 秒），请检查手机是否卡在弹窗/加载页后重试"
            ) from exc
        except OSError as exc:
            raise ReviewCollectionError(f"启动 ADB 差评脚本失败：{exc}") from exc

        log_text = "\n".join(
            part for part in ((proc.stdout or "").strip(), (proc.stderr or "").strip()) if part
        )
        log_tail = log_text[-500:]
        if proc.returncode != 0:
            raise ReviewCollectionError(
                f"ADB 差评脚本执行失败（退出码 {proc.returncode}，"
                f"耗时 {time.monotonic() - started:.0f}s）：{log_tail or '无输出'}"
            )
        if not csv_path.exists():
            raise ReviewCollectionError(
                f"ADB 差评脚本已结束但未找到导出 CSV：{csv_path}；日志：{log_tail or '无输出'}"
            )
        reviews = parse_reviews_csv(csv_path)
        if not reviews:
            raise ReviewCollectionError("ADB 脚本执行完成但没有解析到有效差评")
        return reviews, csv_path, log_tail


def get_negative_reviews(
    keyword: str,
    count: int = 10,
    force_refresh: bool = False,
) -> dict[str, Any]:
    """读取差评：优先 PostgreSQL 缓存，没有缓存或强制刷新时走 ADB 脚本并写入缓存。"""
    norm_keyword = _normalize_keyword(keyword)
    try:
        limit = int(count)
    except (TypeError, ValueError) as exc:
        raise ValueError("count 必须是整数") from exc
    if limit < 1 or limit > 30:
        raise ValueError("count 必须在 1~30 之间")

    if not force_refresh:
        cached = _get_cached(norm_keyword, limit)
        if cached is not None:
            meta, reviews, total = cached
            partial = total < limit
            cache_note = (
                f"命中 PostgreSQL 缓存，直接返回 {len(reviews)} 条差评（数据库共 {total} 条）；"
                "未再次运行 ADB 脚本。如需最新数据可传 force_refresh=true"
            )
            if partial:
                cache_note += f"；本次请求 {limit} 条，但缓存只有 {total} 条"
            return {
                "ok": True,
                "keyword": norm_keyword,
                "product_scope": meta.get("product_scope") or PRODUCT_SCOPE,
                "product_title": meta.get("product_title") or "",
                "requested_count": limit,
                "count": len(reviews),
                "cached_count": total,
                "from_cache": True,
                "cache_hit": True,
                "partial_cache": partial,
                "cache_note": cache_note,
                "collected_at": meta.get("collected_at") or "",
                "source": meta.get("source") or "postgresql",
                "reviews": reviews,
                "csv_path": meta.get("csv_path") or "",
            }

    reviews, csv_path, _ = collect_via_adb(norm_keyword, limit)
    collected_at = datetime.now().astimezone().isoformat(timespec="seconds")
    _save_reviews(
        keyword=norm_keyword,
        product_scope=PRODUCT_SCOPE,
        product_title="",
        reviews=reviews,
        requested_count=limit,
        csv_path=str(csv_path),
        source="adb_script",
        collected_at=collected_at,
    )
    return {
        "ok": True,
        "keyword": norm_keyword,
        "product_scope": PRODUCT_SCOPE,
        "product_title": "",
        "requested_count": limit,
        "count": len(reviews),
        "cached_count": len(reviews),
        "from_cache": False,
        "cache_hit": False,
        "partial_cache": False,
        "cache_note": "本次通过 ADB 脚本重新采集，并已写入 PostgreSQL 数据库缓存；下次相同关键词会直接读数据库",
        "collected_at": collected_at,
        "source": "adb_script",
        "reviews": reviews,
        "csv_path": str(csv_path),
    }


def import_existing_csv(
    keyword: str,
    csv_path: Path,
    *,
    product_title: str = "",
    source: str = "imported_existing_csv",
) -> dict[str, Any]:
    """把已经采集好的 CSV 导入 PostgreSQL 作为初始缓存（不连接手机）。"""
    norm_keyword = _normalize_keyword(keyword)
    path = Path(csv_path).expanduser()
    if not path.exists():
        raise ReviewCollectionError(f"CSV 文件不存在：{path}")
    reviews = parse_reviews_csv(path)
    if not reviews:
        raise ReviewCollectionError(f"CSV 中没有有效差评：{path}")
    mtime = datetime.fromtimestamp(path.stat().st_mtime).astimezone().isoformat(
        timespec="seconds"
    )
    _save_reviews(
        keyword=norm_keyword,
        product_scope=PRODUCT_SCOPE,
        product_title=product_title,
        reviews=reviews,
        requested_count=len(reviews),
        csv_path=str(path),
        source=source,
        collected_at=mtime,
    )
    return {
        "ok": True,
        "keyword": norm_keyword,
        "count": len(reviews),
        "collected_at": mtime,
        "source": source,
        "csv_path": str(path),
        "database": "postgresql",
    }
