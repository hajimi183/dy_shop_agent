"""抖音商城热销商品差评采集与 SQLite 缓存（支持多商家）。

优先查询 SQLite 缓存；没有缓存或 force_refresh=True 时调用
deploy/douyin_mall_reviews.py（ADB 操作手机）按销量排序采集前 N 家商家 /
商品、每家前 M 条差评，并连同商家名称写入数据库。
"""

from __future__ import annotations

import csv
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[3] / ".env")

DEFAULT_SHOPS = 3
DEFAULT_PER_SHOP = 10
MAX_SHOPS = 10
MAX_PER_SHOP = 30
MAX_TOTAL_REVIEWS = 100
PRODUCT_SCOPE = (
    f"抖音商城按关键词搜索并按销量排序，取前 {DEFAULT_SHOPS} 个商家/商品，"
    f"每个采集前 {DEFAULT_PER_SHOP} 条差评"
)
DEFAULT_OUTPUT_RELATIVE = Path(".ecom_agent") / "douyin_reviews"
DEFAULT_DB_RELATIVE = Path(".ecom_agent") / "reviews.sqlite3"
_ADB_LOCK = threading.Lock()

_SCHEMA_STATEMENTS = (
    """
    CREATE TABLE IF NOT EXISTS review_searches (
        user_id TEXT NOT NULL DEFAULT '1',
        keyword TEXT NOT NULL,
        product_scope TEXT,
        product_title TEXT,
        requested_count INTEGER,
        collected_count INTEGER,
        csv_path TEXT,
        source TEXT,
        collected_at TEXT,
        requested_shops INTEGER NOT NULL DEFAULT 1,
        reviews_per_shop INTEGER NOT NULL DEFAULT 10,
        collected_shops INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY (user_id, keyword)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS negative_reviews (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id TEXT NOT NULL DEFAULT '1',
        keyword TEXT NOT NULL,
        idx INTEGER,
        username TEXT,
        review_time TEXT,
        spec TEXT,
        content TEXT NOT NULL,
        views TEXT,
        useful TEXT,
        collected_at TEXT,
        shop_name TEXT NOT NULL DEFAULT '',
        shop_rank INTEGER NOT NULL DEFAULT 1,
        product_title TEXT NOT NULL DEFAULT ''
    )
    """,
)

_INDEX_STATEMENTS = (
    (
        "CREATE INDEX IF NOT EXISTS idx_negative_reviews_user_keyword "
        "ON negative_reviews(user_id, keyword)"
    ),
    (
        "CREATE INDEX IF NOT EXISTS idx_negative_reviews_keyword_shop "
        "ON negative_reviews(keyword, shop_rank, idx)"
    ),
)

# 兼容旧库：为已有表补齐多商家字段
_EXTRA_COLUMNS: dict[str, dict[str, str]] = {
    "negative_reviews": {
        "user_id": "TEXT NOT NULL DEFAULT '1'",
        "shop_name": "TEXT NOT NULL DEFAULT ''",
        "shop_rank": "INTEGER NOT NULL DEFAULT 1",
        "product_title": "TEXT NOT NULL DEFAULT ''",
    },
}

# 老数据（没有 user_id 字段）默认归属管理员账号 ID
LEGACY_USER_ID = "1"


class ReviewCollectionError(RuntimeError):
    """ADB 差评采集失败。"""


class ReviewDatabaseError(ReviewCollectionError):
    """SQLite 连接或读写失败。"""


def _product_scope(shops: int, per_shop: int) -> str:
    return (
        f"抖音商城按关键词搜索并按销量排序，取前 {shops} 个商家/商品，"
        f"每个采集前 {per_shop} 条差评"
    )


def _normalize_keyword(keyword: str) -> str:
    text = str(keyword or "").strip()
    if not text:
        raise ValueError("关键词不能为空")
    if len(text) > 50:
        raise ValueError("关键词过长，最多 50 个字符")
    if re.search(r'[\\/:*?"<>|\r\n]', text):
        raise ValueError('关键词不能包含 \\ / : * ? " < > | 等文件名特殊字符')
    return text


def _normalize_counts(shops: Any, per_shop: Any) -> tuple[int, int]:
    try:
        shops_int = int(shops)
        per_shop_int = int(per_shop)
    except (TypeError, ValueError) as exc:
        raise ValueError("shops 和 per_shop 必须是整数") from exc
    if shops_int < 1 or shops_int > MAX_SHOPS:
        raise ValueError(f"shops 必须在 1~{MAX_SHOPS} 之间（按销量取前几家商家/商品）")
    if per_shop_int < 1 or per_shop_int > MAX_PER_SHOP:
        raise ValueError(f"per_shop 必须在 1~{MAX_PER_SHOP} 之间（每家商家采集的差评条数）")
    if shops_int * per_shop_int > MAX_TOTAL_REVIEWS:
        raise ValueError(f"shops × per_shop 不能超过 {MAX_TOTAL_REVIEWS} 条，避免采集过久")
    return shops_int, per_shop_int


def _database_path() -> Path:
    """SQLite 文件路径：可用 DOUYIN_REVIEWS_SQLITE_PATH 指定，默认 ~/.ecom_agent/reviews.sqlite3。"""
    env = os.getenv("DOUYIN_REVIEWS_SQLITE_PATH") or os.getenv("REVIEWS_SQLITE_PATH")
    if env:
        path = Path(env).expanduser()
        if not path.is_absolute():
            path = Path(__file__).resolve().parents[3] / path
        return path
    raw_url = os.getenv("DOUYIN_REVIEWS_DATABASE_URL") or ""
    if raw_url.startswith("sqlite:///"):
        return Path(raw_url[len("sqlite:///") :]).expanduser()
    return Path.home() / DEFAULT_DB_RELATIVE


def _sql(statement: str) -> str:
    """把 SQL 里的 %s 占位符转换成 SQLite 的 ? 占位符。"""
    return statement.replace("%s", "?")


class _SQLiteCursor:
    """让 sqlite3 游标兼容原有 psycopg 风格的调用方式。"""

    def __init__(self, cursor: sqlite3.Cursor) -> None:
        self._cursor = cursor

    def fetchone(self) -> dict[str, Any] | None:
        row = self._cursor.fetchone()
        return dict(row) if row is not None else None

    def fetchall(self) -> list[dict[str, Any]]:
        return [dict(row) for row in self._cursor.fetchall()]

    def executemany(self, statement: str, params_seq: Any) -> "_SQLiteCursor":
        self._cursor.executemany(_sql(statement), params_seq)
        return self

    def close(self) -> None:
        self._cursor.close()

    def __enter__(self) -> "_SQLiteCursor":
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()


class _SQLiteConnection:
    """SQLite 连接的薄封装：返回 dict 行、支持 contextmanager 风格使用。"""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def execute(self, statement: str, params: Any = ()) -> _SQLiteCursor:
        return _SQLiteCursor(self._conn.execute(_sql(statement), params))

    def cursor(self) -> _SQLiteCursor:
        return _SQLiteCursor(self._conn.cursor())

    def commit(self) -> None:
        self._conn.commit()

    def rollback(self) -> None:
        self._conn.rollback()

    def close(self) -> None:
        self._conn.close()


def _ensure_schema(conn: _SQLiteConnection) -> None:
    for statement in _SCHEMA_STATEMENTS:
        conn.execute(statement)
    search_cols = {
        str(row.get("name") or "")
        for row in conn.execute("PRAGMA table_info(review_searches)").fetchall()
    }
    if "user_id" not in search_cols:
        # 旧库迁移：review_searches 主键从 keyword 改为 (user_id, keyword)，历史数据归管理员
        conn.execute(
            """
            CREATE TABLE review_searches_migrated (
                user_id TEXT NOT NULL DEFAULT '1',
                keyword TEXT NOT NULL,
                product_scope TEXT,
                product_title TEXT,
                requested_count INTEGER,
                collected_count INTEGER,
                csv_path TEXT,
                source TEXT,
                collected_at TEXT,
                requested_shops INTEGER NOT NULL DEFAULT 1,
                reviews_per_shop INTEGER NOT NULL DEFAULT 10,
                collected_shops INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (user_id, keyword)
            )
            """
        )
        conn.execute(
            f"""
            INSERT INTO review_searches_migrated
                (user_id, keyword, product_scope, product_title, requested_count,
                 collected_count, csv_path, source, collected_at,
                 requested_shops, reviews_per_shop, collected_shops)
            SELECT %s, keyword, product_scope, product_title, requested_count,
                   collected_count, csv_path, source, collected_at,
                   COALESCE(requested_shops, 1), COALESCE(reviews_per_shop, 10),
                   COALESCE(collected_shops, 0)
            FROM review_searches
            """.replace("%s", "'1'"),
        )
        conn.execute("DROP TABLE review_searches")
        conn.execute("ALTER TABLE review_searches_migrated RENAME TO review_searches")
    for table, columns in _EXTRA_COLUMNS.items():
        existing = {
            str(row.get("name") or "")
            for row in conn.execute(f"PRAGMA table_info({table})").fetchall()
        }
        for name, ddl in columns.items():
            if name not in existing:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}")
    for statement in _INDEX_STATEMENTS:
        conn.execute(statement)
    conn.commit()


@contextmanager
def _connect() -> Iterator[_SQLiteConnection]:
    path = _database_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        raw = sqlite3.connect(str(path), timeout=10)
        raw.row_factory = lambda cursor, row: {
            column[0]: row[index] for index, column in enumerate(cursor.description)
        }
        conn = _SQLiteConnection(raw)
    except (OSError, sqlite3.Error) as exc:
        raise ReviewDatabaseError(f"打开 SQLite 数据库失败：{str(exc).strip()}") from exc
    try:
        _ensure_schema(conn)
        yield conn
        conn.commit()
    except sqlite3.Error as exc:
        conn.rollback()
        raise ReviewDatabaseError(f"SQLite 操作失败：{str(exc).strip()}") from exc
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


def _csv_path(keyword: str, shops: int, per_shop: int) -> Path:
    return (
        _output_dir()
        / f"抖音商城_{keyword}_前{shops}家_每家{per_shop}条差评.csv"
    )


def parse_reviews_csv(path: Path) -> list[dict[str, Any]]:
    """解析 douyin_mall_reviews.py 导出的 CSV，兼容新旧两种表头。"""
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
            raw_rank = str(
                row.get("商品排名") or row.get("商家排名") or row.get("排名") or "1"
            ).strip()
            try:
                shop_rank = max(1, int(raw_rank))
            except ValueError:
                shop_rank = 1
            reviews.append(
                {
                    "index": index,
                    "shop_rank": shop_rank,
                    "shop_name": str(
                        row.get("商家名称") or row.get("商家") or row.get("店铺名称") or ""
                    ).strip(),
                    "product_title": str(row.get("商品标题") or "").strip(),
                    "user": str(row.get("用户名") or "").strip(),
                    "time": str(row.get("时间") or "").strip(),
                    "spec": str(row.get("已购规格") or "").strip(),
                    "content": content,
                    "views": str(row.get("浏览") or "").strip(),
                    "useful": str(row.get("有用") or "").strip(),
                }
            )
    return reviews


def _shops_summary(reviews: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """按商家排名汇总商家名称、商品标题与差评条数。"""
    groups: dict[int, dict[str, Any]] = {}
    ordered = sorted(
        reviews,
        key=lambda item: (int(item.get("shop_rank") or 1), int(item.get("index") or 0)),
    )
    for item in ordered:
        rank = int(item.get("shop_rank") or 1)
        shop_name = str(item.get("shop_name") or "").strip()
        product_title = str(item.get("product_title") or "").strip()
        group = groups.get(rank)
        if group is None:
            group = {
                "shop_rank": rank,
                "shop_name": shop_name,
                "product_title": product_title,
                "review_count": 0,
            }
            groups[rank] = group
        else:
            if not group["shop_name"] and shop_name:
                group["shop_name"] = shop_name
            if not group["product_title"] and product_title:
                group["product_title"] = product_title
        group["review_count"] += 1
    return [groups[rank] for rank in sorted(groups)]


def _row_to_review(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "index": int(row.get("idx") or 0),
        "shop_rank": int(row.get("shop_rank") or 1),
        "shop_name": str(row.get("shop_name") or ""),
        "product_title": str(row.get("product_title") or ""),
        "user": str(row.get("username") or ""),
        "time": str(row.get("review_time") or ""),
        "spec": str(row.get("spec") or ""),
        "content": str(row.get("content") or ""),
        "views": str(row.get("views") or ""),
        "useful": str(row.get("useful") or ""),
    }


def _save_reviews(
    *,
    user_id: str,
    keyword: str,
    shops: int,
    per_shop: int,
    product_scope: str,
    reviews: list[dict[str, Any]],
    csv_path: str,
    source: str,
    collected_at: str | None = None,
) -> None:
    timestamp = collected_at or datetime.now().astimezone().isoformat(timespec="seconds")
    summary = _shops_summary(reviews)
    collected_shops = len(summary)
    names = [str(item.get("shop_name") or item.get("product_title") or "") for item in summary]
    meta_title = "、".join(dict.fromkeys(name for name in names if name))[:200]
    with _connect() as conn:
        conn.execute(
            "DELETE FROM negative_reviews WHERE user_id = %s AND keyword = %s",
            (user_id, keyword),
        )
        with conn.cursor() as cur:
            cur.executemany(
                """
                INSERT INTO negative_reviews
                    (user_id, keyword, shop_rank, shop_name, product_title, idx, username,
                     review_time, spec, content, views, useful, collected_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                [
                    (
                        user_id,
                        keyword,
                        int(item.get("shop_rank") or 1),
                        str(item.get("shop_name") or ""),
                        str(item.get("product_title") or ""),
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
                (user_id, keyword, product_scope, product_title, requested_count,
                 collected_count, csv_path, source, collected_at,
                 requested_shops, reviews_per_shop, collected_shops)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (user_id, keyword) DO UPDATE SET
                product_scope = EXCLUDED.product_scope,
                product_title = EXCLUDED.product_title,
                requested_count = EXCLUDED.requested_count,
                collected_count = EXCLUDED.collected_count,
                csv_path = EXCLUDED.csv_path,
                source = EXCLUDED.source,
                collected_at = EXCLUDED.collected_at,
                requested_shops = EXCLUDED.requested_shops,
                reviews_per_shop = EXCLUDED.reviews_per_shop,
                collected_shops = EXCLUDED.collected_shops
            """,
            (
                user_id,
                keyword,
                product_scope,
                meta_title,
                int(shops) * int(per_shop),
                len(reviews),
                csv_path,
                source,
                timestamp,
                int(shops),
                int(per_shop),
                collected_shops,
            ),
        )


def _get_cached(
    user_id: str, keyword: str, shops: int, per_shop: int
) -> tuple[dict[str, Any], list[dict[str, Any]], int, int] | None:
    with _connect() as conn:
        meta = conn.execute(
            "SELECT * FROM review_searches WHERE user_id = %s AND keyword = %s",
            (user_id, keyword),
        ).fetchone()
        if meta is None:
            return None
        rows = conn.execute(
            """
            SELECT idx, username, review_time, spec, content, views, useful,
                   shop_name, shop_rank, product_title
            FROM negative_reviews
            WHERE user_id = %s AND keyword = %s
            ORDER BY shop_rank, idx, id
            """,
            (user_id, keyword),
        ).fetchall()
        if not rows:
            return None
        total = len(rows)
        all_ranks = sorted({int(row.get("shop_rank") or 1) for row in rows})
        selected_ranks = set(all_ranks[:shops])
        selected_counts: dict[int, int] = {}
        reviews: list[dict[str, Any]] = []
        for row in rows:
            rank = int(row.get("shop_rank") or 1)
            if rank not in selected_ranks:
                continue
            if selected_counts.get(rank, 0) >= per_shop:
                continue
            selected_counts[rank] = selected_counts.get(rank, 0) + 1
            reviews.append(_row_to_review(row))
        return dict(meta), reviews, total, len(all_ranks)


def list_cached_searches(user_id: str) -> list[dict[str, Any]]:
    """列出当前用户已缓存的全部关键词及其采集信息。"""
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
                s.requested_shops,
                s.reviews_per_shop,
                s.collected_shops,
                (SELECT COUNT(*) FROM negative_reviews r
                 WHERE r.user_id = s.user_id AND r.keyword = s.keyword)
                    AS review_count,
                (SELECT COUNT(DISTINCT COALESCE(r.shop_rank, 1))
                 FROM negative_reviews r
                 WHERE r.user_id = s.user_id AND r.keyword = s.keyword)
                    AS shop_count
            FROM review_searches AS s
            WHERE s.user_id = %s
            ORDER BY s.collected_at DESC, s.keyword
            """,
            (user_id,),
        ).fetchall()
        return [dict(row) for row in rows]


def get_stored_reviews(
    user_id: str,
    keyword: str = "",
    limit: int = 200,
    offset: int = 0,
    shop_name: str = "",
) -> dict[str, Any]:
    """只读查询当前用户的差评（用于页面回显，不触发 ADB 采集）。"""
    limit = max(1, min(int(limit), 500))
    offset = max(0, int(offset))
    norm_keyword = str(keyword or "").strip()
    shop_filter = str(shop_name or "").strip()
    with _connect() as conn:
        if not norm_keyword:
            latest = conn.execute(
                "SELECT keyword FROM review_searches WHERE user_id = %s "
                "ORDER BY collected_at DESC, keyword LIMIT 1",
                (user_id,),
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
                    "shops": [],
                }
            norm_keyword = str(latest["keyword"])
        meta = conn.execute(
            "SELECT * FROM review_searches WHERE user_id = %s AND keyword = %s",
            (user_id, norm_keyword),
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
                "shops": [],
            }

        where = "user_id = %s AND keyword = %s"
        params: list[Any] = [user_id, norm_keyword]
        if shop_filter:
            where += " AND shop_name = %s"
            params.append(shop_filter)

        count_row = conn.execute(
            f"SELECT COUNT(*) AS total FROM negative_reviews WHERE {where}",
            tuple(params),
        ).fetchone()
        total = int(count_row["total"]) if count_row else 0
        rows = conn.execute(
            f"""
            SELECT idx, username, review_time, spec, content, views, useful,
                   shop_name, shop_rank, product_title
            FROM negative_reviews
            WHERE {where}
            ORDER BY shop_rank, idx, id
            LIMIT %s OFFSET %s
            """,
            (*params, limit, offset),
        ).fetchall()
        reviews = [_row_to_review(row) for row in rows]

        shop_rows = conn.execute(
            """
            SELECT
                COALESCE(shop_rank, 1) AS shop_rank,
                COALESCE(shop_name, '') AS shop_name,
                COALESCE(product_title, '') AS product_title,
                COUNT(*) AS review_count
            FROM negative_reviews
            WHERE user_id = %s AND keyword = %s
            GROUP BY COALESCE(shop_rank, 1), COALESCE(shop_name, ''), COALESCE(product_title, '')
            ORDER BY 1, 2
            """,
            (user_id, norm_keyword),
        ).fetchall()
        shops = [dict(row) for row in shop_rows]

        meta_out = dict(meta)
        meta_out["review_count"] = total
        meta_out["shop_count"] = len(shops)
        return {
            "ok": True,
            "keyword": norm_keyword,
            "found": True,
            "meta": meta_out,
            "total": total,
            "limit": limit,
            "offset": offset,
            "reviews": reviews,
            "shops": shops,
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


def _adb_timeout(shops: int, per_shop: int) -> int:
    estimate = 180 + shops * 90 + shops * per_shop * 5
    return max(600, min(1800, estimate))


def collect_via_adb(
    keyword: str, shops: int, per_shop: int
) -> tuple[list[dict[str, Any]], Path, str]:
    """调用 ADB 脚本采集差评，返回 (reviews, csv_path, 日志尾部)。"""
    script = review_script_path()
    if not script.exists():
        raise ReviewCollectionError(f"ADB 差评脚本不存在：{script}")

    csv_path = _csv_path(keyword, shops, per_shop)
    if csv_path.exists():
        csv_path.unlink()

    timeout_seconds = _adb_timeout(shops, per_shop)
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
                [
                    sys.executable,
                    str(script),
                    keyword,
                    "--shops",
                    str(shops),
                    "--per-shop",
                    str(per_shop),
                ],
                cwd=str(script.parent),
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout_seconds,
            )
        except subprocess.TimeoutExpired as exc:
            raise ReviewCollectionError(
                f"ADB 差评采集超时（{timeout_seconds} 秒），请检查手机是否卡在弹窗/加载页后重试"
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
    shops: int = DEFAULT_SHOPS,
    per_shop: int = DEFAULT_PER_SHOP,
    force_refresh: bool = False,
    *,
    user_id: str = LEGACY_USER_ID,
) -> dict[str, Any]:
    """读取差评：优先 SQLite 缓存，没有缓存或强制刷新时走 ADB 多商家采集并写入缓存。"""
    norm_keyword = _normalize_keyword(keyword)
    shops, per_shop = _normalize_counts(shops, per_shop)
    scope = _product_scope(shops, per_shop)
    requested_total = shops * per_shop

    if not force_refresh:
        cached = _get_cached(user_id, norm_keyword, shops, per_shop)
        if cached is not None:
            meta, reviews, total, total_shops = cached
            summary = _shops_summary(reviews)
            missing_shop_name = any(not item.get("shop_name") for item in reviews)
            partial = len(reviews) < requested_total
            cache_note = (
                f"命中 SQLite 缓存，直接返回 {len(reviews)} 条差评"
                f"（数据库共 {total} 条、{total_shops} 家商家）；未再次运行 ADB 脚本。"
                "如需最新数据可传 force_refresh=true"
            )
            if missing_shop_name:
                cache_note += "；存在未记录商家名称的历史缓存数据，可传 force_refresh=true 按商家重新采集"
            if partial:
                cache_note += (
                    f"；本次请求前 {shops} 家 × 每家 {per_shop} 条，"
                    f"当前缓存返回 {len(reviews)} 条"
                )
            return {
                "ok": True,
                "keyword": norm_keyword,
                "shops": shops,
                "per_shop": per_shop,
                "product_scope": meta.get("product_scope") or scope,
                "product_title": meta.get("product_title") or "",
                "requested_count": requested_total,
                "count": len(reviews),
                "cached_count": total,
                "shop_count": len(summary),
                "shops_detail": summary,
                "from_cache": True,
                "cache_hit": True,
                "partial_cache": partial,
                "missing_shop_name": missing_shop_name,
                "cache_note": cache_note,
                "collected_at": meta.get("collected_at") or "",
                "source": meta.get("source") or "sqlite",
                "reviews": reviews,
                "csv_path": meta.get("csv_path") or "",
            }

    reviews, csv_path, _ = collect_via_adb(norm_keyword, shops, per_shop)
    collected_at = datetime.now().astimezone().isoformat(timespec="seconds")
    _save_reviews(
        user_id=user_id,
        keyword=norm_keyword,
        shops=shops,
        per_shop=per_shop,
        product_scope=scope,
        reviews=reviews,
        csv_path=str(csv_path),
        source="adb_script",
        collected_at=collected_at,
    )
    summary = _shops_summary(reviews)
    return {
        "ok": True,
        "keyword": norm_keyword,
        "shops": shops,
        "per_shop": per_shop,
        "product_scope": scope,
        "product_title": "",
        "requested_count": requested_total,
        "count": len(reviews),
        "cached_count": len(reviews),
        "shop_count": len(summary),
        "shops_detail": summary,
        "from_cache": False,
        "cache_hit": False,
        "partial_cache": False,
        "missing_shop_name": any(not item.get("shop_name") for item in reviews),
        "cache_note": (
            "本次通过 ADB 脚本按销量前 N 家商家重新采集，并已连同商家名称写入 "
            "SQLite 数据库缓存；下次相同关键词会直接读数据库"
        ),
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
    user_id: str = LEGACY_USER_ID,
) -> dict[str, Any]:
    """把已经采集好的 CSV 导入 SQLite 作为初始缓存（不连接手机）。"""
    norm_keyword = _normalize_keyword(keyword)
    path = Path(csv_path).expanduser()
    if not path.exists():
        raise ReviewCollectionError(f"CSV 文件不存在：{path}")
    reviews = parse_reviews_csv(path)
    if not reviews:
        raise ReviewCollectionError(f"CSV 中没有有效差评：{path}")
    if product_title:
        for item in reviews:
            if not item.get("product_title"):
                item["product_title"] = product_title
    summary = _shops_summary(reviews)
    shops = len(summary) or 1
    per_shop = max(int(item["review_count"]) for item in summary) if summary else len(reviews)
    mtime = datetime.fromtimestamp(path.stat().st_mtime).astimezone().isoformat(
        timespec="seconds"
    )
    _save_reviews(
        user_id=user_id,
        keyword=norm_keyword,
        shops=shops,
        per_shop=per_shop,
        product_scope=_product_scope(shops, per_shop),
        reviews=reviews,
        csv_path=str(path),
        source=source,
        collected_at=mtime,
    )
    return {
        "ok": True,
        "keyword": norm_keyword,
        "count": len(reviews),
        "shops": shops,
        "per_shop": per_shop,
        "shop_count": len(summary),
        "shops_detail": summary,
        "collected_at": mtime,
        "source": source,
        "csv_path": str(path),
        "database": "sqlite",
    }
