#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""优书遗存 · 本地只读阅读器服务

运行时除 zstandard（解压压缩归档）外仅使用 Python 标准库。默认启动后交给系统默认浏览器打开阅读页面，同时监听
127.0.0.1 的临时本地端口；压缩数据库首次启动解压到本地缓存，再以 immutable / query_only 模式只读访问。
页面左下角「退出阅读器」或关闭最后一个阅读页面，都会结束本地服务。
"""
from __future__ import annotations

import gzip
import hashlib
import json
import math
import mimetypes
import os
import random
import select
import shutil
import socket
import subprocess
import sys
import threading
import time
import traceback
import urllib.parse
import webbrowser
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable, Iterator

try:
    import zstandard as zstd
except Exception:  # pragma: no cover - 仅在压缩库缺失时触发
    zstd = None

APP_NAME = "优书遗存"
APP_VERSION = "1.4.0"
HERE = Path(__file__).resolve().parent
PROJECT_ROOT = HERE.parent
BEIJING_TZ = timezone(timedelta(hours=8))
MAX_SQLITE_INT = (1 << 62) - 1

BOOK_COLUMNS = (
    "bookId", "status", "tags", "score", "scorerCount", "title",
    "countWord", "author", "cover", "updateAt", "caseId",
)
COMMENT_COLUMNS = (
    "_id", "bookId", "createrId", "content", "createdAt", "essence", "inReview",
    "jurisdiction", "praiseCount", "replyCount", "score", "shielded", "tags",
    "updateAt", "voting", "collected", "replyable",
)
USER_COLUMNS = ("id", "avatarId", "userName")
BOOK_STATS_COLUMNS = (
    "comment_count", "avg_comment_score", "positive_rate", "c0", "c1", "c2",
    "c3", "c4", "c5", "distinct_users", "first_comment_at", "last_comment_at",
    "praise_sum", "reply_sum", "long_count",
)
USER_STATS_COLUMNS = (
    "comment_count", "avg_comment_score", "positive_rate", "c0", "c1", "c2",
    "c3", "c4", "c5", "distinct_books", "first_comment_at", "last_comment_at",
    "praise_received", "reply_received", "long_count",
)


class ApiError(Exception):
    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status = status


# --------------------------------------------------------------------------- utils
def split_tags(raw: Any) -> list[str]:
    return [x.strip() for x in str(raw or "").split(",") if x.strip()]


def like_pattern(text: str) -> str:
    return "%" + text.replace("!", "!!").replace("%", "!%").replace("_", "!_") + "%"


def first(qs: dict[str, list[str]], key: str, default: str = "") -> str:
    vals = qs.get(key)
    if not vals:
        return default
    return vals[0].strip()


def first_raw(qs: dict[str, list[str]], key: str, default: str = "") -> str:
    vals = qs.get(key)
    if not vals:
        return default
    return vals[0]


def opt_int(qs: dict[str, list[str]], key: str, default: int | None = None,
            lo: int | None = None, hi: int | None = None) -> int | None:
    raw = first(qs, key)
    if raw == "":
        return default
    try:
        val = int(raw)
    except ValueError:
        raise ApiError(f"参数 {key} 应为整数")
    max_hi = MAX_SQLITE_INT if hi is None else min(hi, MAX_SQLITE_INT)
    if lo is not None and val < lo:
        raise ApiError(f"参数 {key} 应不小于 {lo}")
    if val > max_hi:
        raise ApiError(f"参数 {key} 应不大于 {max_hi}")
    return val


def opt_float(qs: dict[str, list[str]], key: str, default: float | None = None,
              lo: float | None = None, hi: float | None = None) -> float | None:
    raw = first(qs, key)
    if raw == "":
        return default
    try:
        val = float(raw)
    except ValueError:
        raise ApiError(f"参数 {key} 应为数字")
    if not math.isfinite(val):
        raise ApiError(f"参数 {key} 应为有效数字")
    if lo is not None and val < lo:
        raise ApiError(f"参数 {key} 应不小于 {lo}")
    if hi is not None and val > hi:
        raise ApiError(f"参数 {key} 应不大于 {hi}")
    return val


def page_args(qs: dict[str, list[str]], default_size: int = 24,
              max_size: int = 100) -> tuple[int, int, int]:
    page = opt_int(qs, "page", 1, lo=1, hi=10_000_000) or 1
    page_size = opt_int(qs, "page_size", default_size, lo=1, hi=max_size) or default_size
    return page, page_size, (page - 1) * page_size


def parse_date_beijing(raw: str, key: str) -> datetime:
    """将日期字符串解析为 UTC datetime；无时区的日期按北京时间（UTC+8）自然日处理。"""
    raw = raw.strip()
    try:
        if len(raw) == 10:
            d = datetime.strptime(raw, "%Y-%m-%d").replace(tzinfo=BEIJING_TZ)
            return d.astimezone(timezone.utc)
        d = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if d.tzinfo is None:
            d = d.replace(tzinfo=BEIJING_TZ)
        return d.astimezone(timezone.utc)
    except ValueError:
        raise ApiError(f"参数 {key} 的日期格式应为 YYYY-MM-DD")


def row_dict(row: Any | None) -> dict[str, Any] | None:
    return dict(row) if row is not None else None


def pretty_title(book: dict[str, Any]) -> str:
    return book.get("title") or "（无书名）"


ZSTD_MAGIC = bytes.fromhex('28b52ffd')
SQLITE_HEADER = b'SQLite format 3' + bytes.fromhex('00')


def _sha256_file(path: Path, chunk_size: int = 8 * 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(chunk_size), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _looks_like_zstd(path: Path) -> bool:
    if path.suffix.lower() == ".zst":
        return True
    try:
        with open(path, "rb") as fh:
            return fh.read(4) == ZSTD_MAGIC
    except OSError:
        return False


def _runtime_cache_dir() -> Path:
    """返回解压缓存目录：默认就在主程序所在目录，不再落到 C 盘用户目录。

    打包版（单文件 / 目录版）取 exe 所在目录；源码运行取项目根目录。
    仅当显式设置 YOUSHU_CACHE_DIR 时才放到其他目录。
    """
    override = os.environ.get("YOUSHU_CACHE_DIR", "").strip()
    if override:
        target = Path(override).expanduser()
        try:
            target.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise RuntimeError(f"无法创建缓存目录 {target}: {exc}") from exc
        return target
    if getattr(sys, "frozen", False):
        target = Path(sys.executable).resolve().parent
    else:
        target = PROJECT_ROOT
    if not target.is_dir():
        raise RuntimeError(f"主程序缓存目录不存在: {target}")
    return target


def _cache_is_usable(path: Path, expected_bytes: int | None) -> bool:
    try:
        if not path.exists() or path.stat().st_size <= 0:
            return False
        if expected_bytes is not None and path.stat().st_size != expected_bytes:
            return False
        with open(path, "rb") as fh:
            return fh.read(16) == SQLITE_HEADER
    except OSError:
        return False


def _materialize_archive(source: Path, meta: dict[str, Any]) -> Path:
    """把 zstd 数据库流式解压到主程序所在目录；按压缩文件 SHA 区分版本并校验解压结果。"""
    if zstd is None:
        raise RuntimeError("数据库是 zstd 压缩格式，但当前环境缺少 zstandard 模块")
    compressed_bytes = source.stat().st_size
    compressed_sha = _sha256_file(source)
    archive = meta.get("archive") or {}
    meta_matches = (
        archive.get("packaged_sha256") == compressed_sha
        and archive.get("packaged_bytes") == compressed_bytes
    )
    expected_sha = archive.get("sqlite_sha256") if meta_matches else None
    expected_bytes = archive.get("sqlite_bytes") if meta_matches else None
    base_name = source.name[:-4] if source.name.lower().endswith(".zst") else source.name + ".sqlite"
    target = _runtime_cache_dir() / f"{base_name}.{compressed_sha[:16]}.sqlite"
    if _cache_is_usable(target, expected_bytes):
        log_launch_note(f"archive: reuse cache {target}")
        return target

    tmp = target.with_name(f"{target.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    if tmp.exists():
        tmp.unlink()
    digest = hashlib.sha256()
    total = 0
    started = time.time()
    try:
        with open(source, "rb") as fin, open(tmp, "wb") as fout:
            dctx = zstd.ZstdDecompressor()
            with dctx.stream_reader(fin, read_across_frames=True) as reader:
                while True:
                    chunk = reader.read(8 * 1024 * 1024)
                    if not chunk:
                        break
                    fout.write(chunk)
                    digest.update(chunk)
                    total += len(chunk)
            fout.flush()
        if expected_bytes is not None and total != expected_bytes:
            raise RuntimeError(f"解压后的数据库大小不符: {total} != {expected_bytes}")
        if expected_sha is not None and digest.hexdigest() != expected_sha:
            raise RuntimeError("解压后的数据库 SHA256 与 archive_meta.json 不符")
        with open(tmp, "rb") as fh:
            if fh.read(16) != SQLITE_HEADER:
                raise RuntimeError("解压结果不是有效的 SQLite 数据库")
        try:
            os.replace(tmp, target)
        except OSError:
            # 另一实例可能同时写好并占用了同一个缓存文件；校验通过即可复用。
            if not _cache_is_usable(target, expected_bytes):
                raise
        try:
            log_launch_note(
                f"archive: decompressed {source.name} -> {target} "
                f"in {time.time() - started:.2f}s ({total} bytes)"
            )
        except Exception:
            pass
        return target
    except BaseException:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise


class Archive:
    def __init__(self, db_path: Path, meta_path: Path) -> None:
        source = Path(db_path).resolve()
        self.meta_path = Path(meta_path).resolve()
        if not source.exists():
            raise FileNotFoundError(f"找不到数据库: {source}")
        with open(self.meta_path, "r", encoding="utf-8") as f:
            self.meta: dict[str, Any] = json.load(f)
        self.source_path = source
        self.db_path = _materialize_archive(source, self.meta) if _looks_like_zstd(source) else source
        self.uri = self.db_path.as_uri() + "?mode=ro&immutable=1"
        self.summary: dict[str, Any] = self.meta["summary"]
        self._local = threading.local()
        self._comment_score_counts: dict[int, int] = {
            int(item["score"]): int(item["count"])
            for item in (self.meta.get("charts") or {}).get("comment_score_distribution") or []
        }
        # 原始 users 表缺少 id 索引；启动时一次性加载 8.1 万条映射至内存，消除全站 JOIN 扫描瓶颈。
        self._users: dict[int, tuple[str, str]] = {}
        self._users_search: list[tuple[int, str]] = []
        with self.connect() as conn:
            for uid, avatar_id, user_name in conn.execute("SELECT id, avatarId, userName FROM users"):
                uid_int = int(uid)
                uname = "" if user_name is None else str(user_name)
                avid = "" if avatar_id is None else str(avatar_id)
                self._users[uid_int] = (uname, avid)
                self._users_search.append((uid_int, uname.lower()))

    def _get_conn(self) -> Any:
        import sqlite3

        conn = getattr(self._local, "conn", None)
        if conn is None:
            conn = sqlite3.connect(self.uri, uri=True, timeout=10.0)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA query_only=ON")
            conn.execute("PRAGMA cache_size=-65536")
            conn.execute("PRAGMA temp_store=MEMORY")
            conn.execute("PRAGMA mmap_size=268435456")
            self._local.conn = conn
        return conn

    @contextmanager
    def connect(self) -> Iterator[Any]:
        yield self._get_conn()

    def _user_info(self, uid: int) -> tuple[str, str]:
        return self._users.get(uid, ("", ""))

    def _find_user_ids(self, query: str) -> list[int]:
        needle = query.lower()
        return [uid for uid, lower_name in self._users_search if needle in lower_name]

    # ------------------------------------------------------------------ books
    def list_books(self, qs: dict[str, list[str]]) -> dict[str, Any]:
        where: list[str] = []
        params: list[Any] = []
        join_params: list[Any] = []
        joins = ""
        needs_stats_filter = False

        tags_list: list[str] = []
        tag = first(qs, "tag")
        if tag:
            tags_list.append(tag)
        extra_tags = first(qs, "tags")
        if extra_tags:
            for piece in extra_tags.split(","):
                piece = piece.strip()
                if piece and piece not in tags_list:
                    tags_list.append(piece)
        if len(tags_list) > 5:
            raise ApiError("最多同时按 5 个标签交叉筛选")
        for idx, tval in enumerate(tags_list):
            alias = f"bt{idx}"
            joins += f" JOIN book_tags {alias} ON {alias}.book_id = b.bookId AND {alias}.tag = ?"
            join_params.append(tval)

        q = first(qs, "q")
        if q:
            pat = like_pattern(q)
            where.append("(b.title LIKE ? ESCAPE '!' OR COALESCE(b.author,'') LIKE ? ESCAPE '!' OR COALESCE(b.tags,'') LIKE ? ESCAPE '!')")
            params.extend([pat, pat, pat])

        title = first(qs, "title")
        if title:
            where.append("b.title LIKE ? ESCAPE '!'")
            params.append(like_pattern(title))

        author = first(qs, "author")
        if author:
            where.append("b.author LIKE ? ESCAPE '!'")
            params.append(like_pattern(author))

        author_exact = first_raw(qs, "author_exact")
        if author_exact.strip():
            where.append("b.author = ?")
            params.append(author_exact)

        if first(qs, "rated_only") in ("1", "true", "yes"):
            where.append("b.score > 0")

        score_min = opt_float(qs, "score_min", None, 0, 10)
        score_max = opt_float(qs, "score_max", None, 0, 10)
        if score_min is not None and score_max is not None and score_min > score_max:
            raise ApiError("站点评分下限不能大于上限")
        if score_min is not None:
            where.append("b.score >= ? AND b.score > 0")
            params.append(score_min)
        if score_max is not None:
            where.append("b.score > 0 AND b.score <= ?")
            params.append(score_max)

        for key, op, expr, uses_stats in (
            ("scorers_min", ">=", "b.scorerCount", False),
            ("scorers_max", "<=", "b.scorerCount", False),
            ("words_min", ">=", "b.countWord", False),
            ("comments_min", ">=", "COALESCE(s.comment_count, 0)", True),
            ("comments_max", "<=", "COALESCE(s.comment_count, 0)", True),
        ):
            val = opt_int(qs, key, None, lo=0)
            if val is not None:
                if key == "comments_min" and val > 0:
                    where.append("s.comment_count >= ?")
                    needs_stats_filter = True
                else:
                    where.append(f"{expr} {op} ?")
                    if uses_stats:
                        needs_stats_filter = True
                params.append(val)

        avg_min = opt_float(qs, "avg_min", None, 0, 5)
        avg_max = opt_float(qs, "avg_max", None, 0, 5)
        if avg_min is not None and avg_max is not None and avg_min > avg_max:
            raise ApiError("书评均分下限不能大于上限")
        if avg_min is not None:
            where.append("s.avg_comment_score >= ?")
            params.append(avg_min)
            needs_stats_filter = True
        if avg_max is not None:
            where.append("s.avg_comment_score <= ?")
            params.append(avg_max)
            needs_stats_filter = True

        words_max = opt_int(qs, "words_max", None, lo=0)
        if words_max is not None:
            where.append("b.countWord IS NOT NULL AND b.countWord >= 0 AND b.countWord <= ?")
            params.append(words_max)

        status = opt_int(qs, "status", None, 0, 99)
        if status is not None:
            where.append("b.status = ?")
            params.append(status)

        sort = first(qs, "sort", "score")
        allowed = {"score", "scorers", "words", "updated", "comments", "avg_comment", "positive", "title"}
        if sort not in allowed:
            raise ApiError("不支持的排序方式")
        order = first(qs, "order", "asc" if sort == "title" else "desc").lower()
        if order not in ("asc", "desc"):
            raise ApiError("排序方向应为 asc 或 desc")
        d = "ASC" if order == "asc" else "DESC"
        if sort == "score":
            # books.score 非负且未评分为 0：DESC 直接命中 idx_books_score，避免全表 TEMP B-TREE。
            if order == "desc":
                order_sql = "b.score DESC, b.scorerCount DESC, b.bookId ASC"
            else:
                order_sql = "(b.score > 0) DESC, b.score ASC, b.scorerCount DESC, b.bookId ASC"
        elif sort == "scorers":
            order_sql = f"b.scorerCount {d}, b.bookId ASC"
        elif sort == "words":
            if order == "desc":
                order_sql = "b.countWord DESC, b.scorerCount DESC, b.bookId ASC"
            else:
                order_sql = "COALESCE(b.countWord, 0) ASC, b.scorerCount DESC, b.bookId ASC"
        elif sort == "updated":
            order_sql = f"b.updateAt {d}, b.bookId ASC"
        elif sort == "comments":
            order_sql = f"(s.comment_count IS NOT NULL) DESC, COALESCE(s.comment_count, 0) {d}, b.scorerCount DESC, b.bookId ASC"
        elif sort == "avg_comment":
            order_sql = f"(s.avg_comment_score IS NOT NULL) DESC, s.avg_comment_score {d}, COALESCE(s.comment_count, 0) DESC, b.bookId ASC"
        elif sort == "positive":
            order_sql = f"(s.positive_rate IS NOT NULL) DESC, s.positive_rate {d}, COALESCE(s.comment_count, 0) DESC, b.bookId ASC"
        else:
            order_sql = f"b.title COLLATE NOCASE {d}, b.bookId ASC"

        page, page_size, offset = page_args(qs, 24, 100)
        where_sql = (" WHERE " + " AND ".join(where)) if where else ""
        from_sql = (
            "FROM books b" + joins + " LEFT JOIN book_stats s ON s.book_id = b.bookId"
        )
        select_cols = """b.bookId, b.status, b.tags, b.score, b.scorerCount, b.title,
                         b.countWord, b.author, b.cover, b.updateAt, b.caseId,
                         COALESCE(s.comment_count, 0) AS comment_count,
                         s.avg_comment_score, s.positive_rate, s.last_comment_at,
                         COALESCE(s.distinct_users, 0) AS distinct_users"""
        with self.connect() as conn:
            if not where and not joins:
                total = int(self.summary["total_books"])
            else:
                count_from = from_sql if needs_stats_filter else ("FROM books b" + joins)
                total = int(conn.execute(
                    f"SELECT COUNT(*) {count_from}{where_sql}", join_params + params
                ).fetchone()[0])

            # 走 book_stats 索引快路径：无筛选按书评数/书评均分降序且页码在有书评作品范围内（0.2ms vs 500ms）
            commented_total = int(self.summary.get("commented_books") or 0)
            if (not where and not joins and order == "desc"
                    and sort in ("comments", "avg_comment")
                    and offset + page_size <= commented_total):
                fast_order = "s.comment_count DESC" if sort == "comments" else "s.avg_comment_score DESC"
                rows = conn.execute(
                    f"""SELECT {select_cols}
                        FROM book_stats s
                        CROSS JOIN books b ON b.bookId = s.book_id
                        ORDER BY {fast_order}
                        LIMIT ? OFFSET ?""",
                    [page_size, offset],
                ).fetchall()
            else:
                rows = conn.execute(
                    f"""SELECT {select_cols}
                        {from_sql}{where_sql}
                        ORDER BY {order_sql}
                        LIMIT ? OFFSET ?""",
                    join_params + params + [page_size, offset],
                ).fetchall()
        items = []
        for row in rows:
            item = dict(row)
            item["tags_list"] = split_tags(item.get("tags"))
            items.append(item)
        pages = max(1, (total + page_size - 1) // page_size)
        return {
            "items": items, "total": total, "page": page, "page_size": page_size,
            "pages": pages, "sort": sort, "order": order,
        }

    def _book_stats(self, conn: Any, book_id: int) -> dict[str, Any] | None:
        row = conn.execute("SELECT * FROM book_stats WHERE book_id = ?", (book_id,)).fetchone()
        return row_dict(row)

    def _book_bundle(self, conn: Any, book_id: int) -> dict[str, Any] | None:
        row = conn.execute("SELECT * FROM books WHERE bookId = ?", (book_id,)).fetchone()
        if row is None:
            return None
        book = dict(row)
        stats = self._book_stats(conn, book_id)
        author_row = conn.execute("SELECT * FROM author_stats WHERE author = ?", (book.get("author") or "",)).fetchone()
        return {
            "book": book,
            "tags_list": split_tags(book.get("tags")),
            "stats": stats,
            "author_stats": row_dict(author_row),
        }

    def book_detail(self, book_id: int) -> dict[str, Any]:
        with self.connect() as conn:
            bundle = self._book_bundle(conn, book_id)
            if bundle is None:
                raise ApiError("没有找到这本书", 404)
            book = bundle["book"]
            author = book.get("author") or ""
            author_works = []
            if author.strip():
                rows = conn.execute(
                    """SELECT b.bookId, b.title, b.author, b.score, b.scorerCount, b.countWord, b.status,
                              COALESCE(s.comment_count, 0) AS comment_count, s.avg_comment_score
                       FROM books b LEFT JOIN book_stats s ON s.book_id = b.bookId
                       WHERE b.author = ? AND b.bookId <> ?
                       ORDER BY b.score DESC, b.scorerCount DESC, b.bookId ASC
                       LIMIT 8""",
                    (author, book_id),
                ).fetchall()
                author_works = [dict(r) for r in rows]
            related = []
            tag = bundle["tags_list"][0] if bundle["tags_list"] else ""
            if tag:
                rows = conn.execute(
                    """SELECT b.bookId, b.title, b.author, b.score, b.scorerCount, b.countWord, b.status,
                              b.tags, COALESCE(s.comment_count, 0) AS comment_count, s.avg_comment_score
                       FROM book_tags bt
                       JOIN books b ON b.bookId = bt.book_id
                       LEFT JOIN book_stats s ON s.book_id = b.bookId
                       WHERE bt.tag = ? AND b.bookId <> ?
                       ORDER BY (b.score > 0) DESC, COALESCE(s.comment_count, 0) DESC, b.scorerCount DESC, b.bookId ASC
                       LIMIT 8""",
                    (tag, book_id),
                ).fetchall()
                for r in rows:
                    d = dict(r)
                    d["tags_list"] = split_tags(d.pop("tags", ""))
                    related.append(d)
            yearly_rows = []
            if bundle.get("stats") and int(bundle["stats"].get("comment_count") or 0) > 0:
                yearly_rows = conn.execute(
                    """SELECT strftime('%Y', created_ts + 28800, 'unixepoch') AS y,
                              COUNT(*) AS c,
                              ROUND(AVG(CASE WHEN score > 0 THEN score END), 2) AS avg_s
                       FROM comments
                       WHERE bookId = ?
                       GROUP BY y ORDER BY y""",
                    (book_id,),
                ).fetchall()
        bundle["author_works"] = author_works
        bundle["related"] = related
        bundle["related_tag"] = tag
        bundle["yearly"] = [{"year": r["y"], "count": r["c"], "avg_score": r["avg_s"]} for r in yearly_rows]
        return bundle

    # ------------------------------------------------------------------ comments
    def list_comments(self, qs: dict[str, list[str]], forced_book_id: int | None = None,
                      forced_user_id: int | None = None) -> dict[str, Any]:
        where: list[str] = []
        params: list[Any] = []

        book_id = forced_book_id if forced_book_id is not None else opt_int(qs, "book_id", None, lo=0)
        user_id = forced_user_id if forced_user_id is not None else opt_int(qs, "user_id", None, lo=0)
        if book_id is not None:
            where.append("c.bookId = ?")
            params.append(book_id)
        if user_id is not None:
            where.append("c.createrId = ?")
            params.append(user_id)

        book_title = "" if forced_book_id is not None else first(qs, "book_title")
        if book_title:
            where.append("c.bookId IN (SELECT bookId FROM books WHERE title LIKE ? ESCAPE '!')")
            params.append(like_pattern(book_title))

        reader = "" if forced_user_id is not None else first(qs, "reader")
        empty_short_circuit = False
        if reader:
            matched_uids = self._find_user_ids(reader)
            if not matched_uids:
                empty_short_circuit = True
            elif len(matched_uids) <= 500:
                placeholders = ",".join("?" for _ in matched_uids)
                where.append(f"c.createrId IN ({placeholders})")
                params.extend(matched_uids)
            else:
                where.append("c.createrId IN (SELECT id FROM users WHERE userName LIKE ? ESCAPE '!')")
                params.append(like_pattern(reader))

        score = opt_int(qs, "score", None, 0, 5)
        if score is not None:
            where.append("c.score = ?")
            params.append(score)

        q = first(qs, "q")
        if q:
            where.append("c.content LIKE ? ESCAPE '!'")
            params.append(like_pattern(q))

        len_min = opt_int(qs, "len_min", None, lo=0)
        len_max = opt_int(qs, "len_max", None, lo=0)
        if len_min is not None and len_max is not None and len_min > len_max:
            raise ApiError("正文字符数下限不能大于上限")
        if len_min is not None:
            where.append("length(c.content) >= ?")
            params.append(len_min)
        if len_max is not None:
            where.append("length(c.content) <= ?")
            params.append(len_max)

        praise_min = opt_int(qs, "praise_min", None, lo=0)
        if praise_min is not None:
            where.append("c.praiseCount >= ?")
            params.append(praise_min)

        date_from = first(qs, "date_from")
        d_from: datetime | None = None
        if date_from:
            d_from = parse_date_beijing(date_from, "date_from")
            where.append("c.created_ts >= ?")
            params.append(int(d_from.timestamp()))
        date_to = first(qs, "date_to")
        if date_to:
            d_to_start = parse_date_beijing(date_to, "date_to")
            if d_from is not None and d_from > d_to_start:
                raise ApiError("开始日期不能晚于结束日期")
            d_to_end = d_to_start + timedelta(days=1)
            where.append("c.created_ts < ?")
            params.append(int(d_to_end.timestamp()))

        sort = first(qs, "sort", "newest")
        local = (book_id is not None) or (user_id is not None)
        scoped_for_praise = local or bool(book_title) or bool(reader) or (praise_min is not None and praise_min >= 10)
        if sort in ("praise", "replies") and not scoped_for_praise:
            sort = "newest"
        orders = {
            "newest": "c.created_ts DESC",
            "oldest": "c.created_ts ASC",
            "score_desc": "c.score DESC, c.created_ts DESC",
            "score_asc": "c.score ASC, c.created_ts DESC",
            "praise": "c.praiseCount DESC, c.replyCount DESC, c.created_ts DESC",
            "replies": "c.replyCount DESC, c.praiseCount DESC, c.created_ts DESC",
        }
        if sort not in orders:
            raise ApiError("不支持的评论排序方式")

        page, page_size, offset = page_args(qs, 25, 100)
        if empty_short_circuit:
            return {"items": [], "total": 0, "page": page, "page_size": page_size, "pages": 1, "sort": sort}

        where_sql = (" WHERE " + " AND ".join(where)) if where else ""
        with self.connect() as conn:
            if not where:
                total = int(self.summary["total_comments"])
            elif len(where) == 1 and score is not None and score in self._comment_score_counts:
                total = self._comment_score_counts[score]
            else:
                total = int(conn.execute(
                    f"SELECT COUNT(*) FROM comments c{where_sql}", params
                ).fetchone()[0])
            rows = conn.execute(
                f"""SELECT c._id, c.bookId, c.createrId, c.content, c.createdAt, c.essence,
                           c.inReview, c.jurisdiction, c.praiseCount, c.replyCount, c.score,
                           c.shielded, c.tags, c.updateAt, c.voting, c.collected, c.replyable,
                           b.title AS bookTitle, b.author AS bookAuthor
                    FROM comments c
                    LEFT JOIN books b ON b.bookId = c.bookId
                    {where_sql}
                    ORDER BY {orders[sort]}
                    LIMIT ? OFFSET ?""",
                params + [page_size, offset],
            ).fetchall()
            book_info = None
            if book_id is not None and forced_book_id is None:
                brow = conn.execute("SELECT bookId, title, author FROM books WHERE bookId = ?", (book_id,)).fetchone()
                if brow is not None:
                    book_info = dict(brow)

        items = []
        for r in rows:
            item = dict(r)
            uname, avid = self._user_info(int(item["createrId"]))
            item["userName"] = uname or None
            item["userAvatarId"] = avid or None
            items.append(item)
        pages = max(1, (total + page_size - 1) // page_size)
        out: dict[str, Any] = {
            "items": items, "total": total, "page": page, "page_size": page_size,
            "pages": pages, "sort": sort,
        }
        if book_info is not None:
            out["book_info"] = book_info
        return out

    # ------------------------------------------------------------------ users
    def list_users(self, qs: dict[str, list[str]]) -> dict[str, Any]:
        where: list[str] = []
        params: list[Any] = []
        q = first(qs, "q")
        page, page_size, offset = page_args(qs, 24, 100)
        if q:
            matched_uids = self._find_user_ids(q)
            if not matched_uids:
                return {"items": [], "total": 0, "page": page, "page_size": page_size, "pages": 1, "sort": first(qs, "sort", "comments")}
            if len(matched_uids) <= 500:
                placeholders = ",".join("?" for _ in matched_uids)
                where.append(f"s.user_id IN ({placeholders})")
                params.extend(matched_uids)
            else:
                where.append("s.user_id IN (SELECT id FROM users WHERE userName LIKE ? ESCAPE '!')")
                params.append(like_pattern(q))

        min_comments = opt_int(qs, "min_comments", None, lo=0)
        if min_comments is not None and min_comments > 0:
            where.append("s.comment_count >= ?")
            params.append(min_comments)

        sort = first(qs, "sort", "comments")
        allowed = {"comments", "avg", "positive", "praise", "books", "last", "first", "long", "replies"}
        if sort not in allowed:
            raise ApiError("不支持的读者排序方式")

        # user_stats 覆盖全部 81,511 位读者，直接扫描索引（88ms -> 0.8ms）
        order_map = {
            "comments": "s.comment_count DESC, s.praise_received DESC, s.user_id ASC",
            "avg": "s.avg_comment_score DESC, s.comment_count DESC, s.user_id ASC",
            "positive": "s.positive_rate DESC, s.comment_count DESC, s.user_id ASC",
            "praise": "s.praise_received DESC, s.comment_count DESC, s.user_id ASC",
            "books": "s.distinct_books DESC, s.comment_count DESC, s.user_id ASC",
            "long": "s.long_count DESC, s.comment_count DESC, s.user_id ASC",
            "replies": "s.reply_received DESC, s.comment_count DESC, s.user_id ASC",
            "first": "s.first_comment_at ASC, s.user_id ASC",
            "last": "s.last_comment_at DESC, s.user_id ASC",
        }
        # 单列索引快路径（避免多列次级排序打断索引覆盖扫描）
        fast_index_order = {
            "comments": "s.comment_count DESC",
            "avg": "s.avg_comment_score DESC",
            "praise": "s.praise_received DESC",
            "last": "s.last_comment_at DESC",
        }
        order_sql = fast_index_order[sort] if (not where and sort in fast_index_order) else order_map[sort]
        where_sql = (" WHERE " + " AND ".join(where)) if where else ""
        with self.connect() as conn:
            if not where:
                total = int(self.summary["total_users"])
            else:
                total = int(conn.execute(
                    f"SELECT COUNT(*) FROM user_stats s{where_sql}", params
                ).fetchone()[0])
            rows = conn.execute(
                f"""SELECT s.user_id AS id,
                           s.comment_count, s.avg_comment_score, s.positive_rate,
                           s.c0, s.c1, s.c2, s.c3, s.c4, s.c5,
                           s.distinct_books, s.first_comment_at, s.last_comment_at,
                           s.praise_received, s.reply_received, s.long_count
                    FROM user_stats s
                    {where_sql}
                    ORDER BY {order_sql}
                    LIMIT ? OFFSET ?""",
                params + [page_size, offset],
            ).fetchall()
        items = []
        for r in rows:
            item = dict(r)
            uname, avid = self._user_info(int(item["id"]))
            item["userName"] = uname or None
            item["avatarId"] = avid or None
            items.append(item)
        pages = max(1, (total + page_size - 1) // page_size)
        return {
            "items": items, "total": total, "page": page, "page_size": page_size,
            "pages": pages, "sort": sort,
        }

    def _user_bundle(self, conn: Any, user_id: int) -> dict[str, Any] | None:
        if user_id not in self._users:
            return None
        uname, avid = self._users[user_id]
        srow = conn.execute("SELECT * FROM user_stats WHERE user_id = ?", (user_id,)).fetchone()
        return {
            "user": {"id": user_id, "avatarId": avid or None, "userName": uname or None},
            "stats": row_dict(srow),
        }

    def user_detail(self, user_id: int) -> dict[str, Any]:
        with self.connect() as conn:
            bundle = self._user_bundle(conn, user_id)
            if bundle is None:
                raise ApiError("没有找到这位读者", 404)
            yearly_rows = conn.execute(
                """SELECT strftime('%Y', created_ts + 28800, 'unixepoch') AS y,
                          COUNT(*) AS c,
                          ROUND(AVG(CASE WHEN score > 0 THEN score END), 2) AS avg_s
                   FROM comments WHERE createrId = ?
                   GROUP BY y ORDER BY y""",
                (user_id,),
            ).fetchall()
            favorite_authors = conn.execute(
                """SELECT b.author, COUNT(*) AS c
                   FROM comments c JOIN books b ON b.bookId = c.bookId
                   WHERE c.createrId = ? AND TRIM(COALESCE(b.author, '')) <> ''
                   GROUP BY b.author ORDER BY c DESC, b.author LIMIT 8""",
                (user_id,),
            ).fetchall()
            tag_counter: Counter[str] = Counter()
            for (raw_tags,) in conn.execute(
                "SELECT b.tags FROM comments c JOIN books b ON b.bookId = c.bookId WHERE c.createrId = ?",
                (user_id,),
            ):
                if raw_tags:
                    for t in raw_tags.split(","):
                        t = t.strip()
                        if t:
                            tag_counter[t] += 1
        bundle["yearly"] = [{"year": r["y"], "count": r["c"], "avg_score": r["avg_s"]} for r in yearly_rows]
        bundle["favorite_authors"] = [{"author": r["author"], "count": r["c"]} for r in favorite_authors]
        bundle["favorite_tags"] = [{"tag": t, "count": cnt} for t, cnt in tag_counter.most_common(12)]
        return bundle

    # ------------------------------------------------------------------ tags
    def list_tags(self, qs: dict[str, list[str]]) -> dict[str, Any]:
        if first(qs, "all") in ("1", "true", "yes"):
            with self.connect() as conn:
                names = [r[0] for r in conn.execute("SELECT tag FROM tag_stats ORDER BY tag COLLATE NOCASE")]
            return {"items": [{"tag": n} for n in names]}
        where: list[str] = []
        params: list[Any] = []
        q = first(qs, "q")
        if q:
            where.append("tag LIKE ? ESCAPE '!'")
            params.append(like_pattern(q))
        min_books = opt_int(qs, "min_books", None, lo=1)
        if min_books is not None:
            where.append("book_count >= ?")
            params.append(min_books)
        sort = first(qs, "sort", "count")
        orders = {
            "count": "book_count DESC, total_comments DESC, tag ASC",
            "avg": "(rated_count > 0) DESC, avg_score DESC, book_count DESC, tag ASC",
            "scorers": "total_scorers DESC, book_count DESC, tag ASC",
            "comments": "total_comments DESC, book_count DESC, tag ASC",
            "avg_comments": "avg_comments DESC, book_count DESC, tag ASC",
            "name": "tag COLLATE NOCASE ASC",
        }
        if sort not in orders:
            raise ApiError("不支持的标签排序方式")
        where_sql = (" WHERE " + " AND ".join(where)) if where else ""
        page, page_size, offset = page_args(qs, 36, 200)
        with self.connect() as conn:
            if not where:
                total = int(self.summary["total_tags"])
            else:
                total = int(conn.execute(
                    f"SELECT COUNT(*) FROM tag_stats{where_sql}", params
                ).fetchone()[0])
            rows = conn.execute(
                f"""SELECT tag, book_count, rated_count, avg_score, avg_scorers, total_scorers,
                           total_words, total_comments, avg_comments, book_avg_comment_score
                    FROM tag_stats{where_sql}
                    ORDER BY {orders[sort]} LIMIT ? OFFSET ?""",
                params + [page_size, offset],
            ).fetchall()
        pages = max(1, (total + page_size - 1) // page_size)
        return {
            "items": [dict(r) for r in rows], "total": total, "page": page,
            "page_size": page_size, "pages": pages, "sort": sort,
        }

    # ------------------------------------------------------------------ authors
    def list_authors(self, qs: dict[str, list[str]]) -> dict[str, Any]:
        where: list[str] = []
        params: list[Any] = []
        min_books = opt_int(qs, "min_books", 1, lo=1, hi=1000) or 1
        # author_stats 中所有作者均满足 book_count >= 1，仅在 >1 时加条件以保留索引排序路径
        if min_books > 1:
            where.append("book_count >= ?")
            params.append(min_books)
        q = first(qs, "q")
        if q:
            where.append("author LIKE ? ESCAPE '!'")
            params.append(like_pattern(q))
        sort = first(qs, "sort", "comments")
        orders = {
            "comments": "total_comments DESC, total_scorers DESC, book_count DESC, author ASC",
            "books": "book_count DESC, total_scorers DESC, author ASC",
            "avg": "(rated_count > 0) DESC, avg_score DESC, rated_count DESC, author ASC",
            "scorers": "total_scorers DESC, total_comments DESC, author ASC",
            "words": "total_words DESC, book_count DESC, author ASC",
            "name": "author COLLATE NOCASE ASC",
        }
        fast_orders = {
            "comments": "total_comments DESC",
            "books": "book_count DESC",
            "avg": "avg_score DESC",
            "scorers": "total_scorers DESC",
        }
        if sort not in orders:
            raise ApiError("不支持的作者排序方式")
        order_sql = fast_orders[sort] if (not where and sort in fast_orders) else orders[sort]
        where_sql = (" WHERE " + " AND ".join(where)) if where else ""
        page, page_size, offset = page_args(qs, 30, 100)
        with self.connect() as conn:
            if not where:
                total = int(self.summary["total_authors"])
            else:
                total = int(conn.execute(
                    f"SELECT COUNT(*) FROM author_stats{where_sql}", params
                ).fetchone()[0])
            rows = conn.execute(
                f"""SELECT author, book_count, rated_count, avg_score, total_scorers,
                           total_comments, total_words, max_score
                    FROM author_stats{where_sql}
                    ORDER BY {order_sql} LIMIT ? OFFSET ?""",
                params + [page_size, offset],
            ).fetchall()
        pages = max(1, (total + page_size - 1) // page_size)
        return {
            "items": [dict(r) for r in rows], "total": total, "page": page,
            "page_size": page_size, "pages": pages, "sort": sort,
            "min_books": min_books,
        }

    # ------------------------------------------------------------------ compare
    def _ids(self, qs: dict[str, list[str]], limit: int = 6) -> list[int]:
        raw = first(qs, "ids")
        if not raw:
            return []
        ids: list[int] = []
        for piece in raw.split(","):
            piece = piece.strip()
            if not piece:
                continue
            try:
                v = int(piece)
            except ValueError:
                raise ApiError("ids 应为逗号分隔的整数")
            if v < 0 or v > MAX_SQLITE_INT:
                raise ApiError("id 超出有效范围")
            if v not in ids:
                ids.append(v)
        if len(ids) > limit:
            raise ApiError(f"一次最多查询 {limit} 项")
        return ids

    def compare_books(self, qs: dict[str, list[str]]) -> dict[str, Any]:
        ids = self._ids(qs, limit=6)
        with self.connect() as conn:
            items = []
            for bid in ids:
                bundle = self._book_bundle(conn, bid)
                if bundle is not None:
                    items.append(bundle)
            shared = None
            for it in items:
                cur = set(it["tags_list"])
                shared = cur if shared is None else (shared & cur)
            common_readers_count = 0
            if len(items) >= 2:
                reader_sets = []
                for it in items:
                    bid = int(it["book"]["bookId"])
                    reader_sets.append({
                        int(r[0]) for r in conn.execute("SELECT createrId FROM comments WHERE bookId = ?", (bid,))
                    })
                common = set.intersection(*reader_sets) if reader_sets else set()
                common_readers_count = len(common)
        return {
            "items": items,
            "shared_tags": sorted(shared or []),
            "common_readers_count": common_readers_count,
        }

    def compare_users(self, qs: dict[str, list[str]]) -> dict[str, Any]:
        ids = self._ids(qs, limit=6)
        with self.connect() as conn:
            items = []
            for uid in ids:
                bundle = self._user_bundle(conn, uid)
                if bundle is not None:
                    items.append(bundle)
            common_books: list[dict[str, Any]] = []
            common_books_total = 0
            taste_agreement: float | None = None
            if len(items) >= 2:
                uids = [int(it["user"]["id"]) for it in items]
                per_user: dict[int, dict[int, int]] = {}
                for uid in uids:
                    scores_map: dict[int, int] = {}
                    for bid, sc in conn.execute("SELECT bookId, score FROM comments WHERE createrId = ?", (uid,)):
                        scores_map[int(bid)] = int(sc)
                    per_user[uid] = scores_map
                common_ids = set.intersection(*(set(per_user[u].keys()) for u in uids))
                common_books_total = len(common_ids)
                if common_ids:
                    # 统计口味契合度：共同评论作品中所有读者分差 <= 1 的比例
                    agree = 0
                    rated_common = 0
                    for bid in common_ids:
                        vals = [per_user[u][bid] for u in uids if per_user[u][bid] > 0]
                        if len(vals) == len(uids):
                            rated_common += 1
                            if max(vals) - min(vals) <= 1:
                                agree += 1
                    if rated_common > 0:
                        taste_agreement = round(agree / rated_common, 4)
                    # 取评分人数最高的前 12 部共同作品
                    sample_ids = list(common_ids)[:400]
                    ph = ",".join("?" for _ in sample_ids)
                    brows = conn.execute(
                        f"SELECT bookId, title, author, score, scorerCount FROM books WHERE bookId IN ({ph}) ORDER BY scorerCount DESC, score DESC LIMIT 12",
                        sample_ids,
                    ).fetchall()
                    for brow in brows:
                        bid = int(brow["bookId"])
                        common_books.append({
                            "bookId": bid,
                            "title": brow["title"],
                            "author": brow["author"],
                            "score": brow["score"],
                            "scores": {str(u): per_user[u][bid] for u in uids},
                        })
        return {
            "items": items,
            "common_books_total": common_books_total,
            "common_books": common_books,
            "taste_agreement": taste_agreement,
        }

    # ------------------------------------------------------------------ discover / suggest / batch
    def suggest(self, qs: dict[str, list[str]]) -> dict[str, Any]:
        q = first(qs, "q")
        if not q:
            return {"books": [], "authors": [], "users": [], "tags": []}
        pat = like_pattern(q)
        with self.connect() as conn:
            books = [dict(r) for r in conn.execute(
                """SELECT b.bookId, b.title, b.author, b.score, COALESCE(s.comment_count, 0) AS comment_count
                   FROM books b LEFT JOIN book_stats s ON s.book_id = b.bookId
                   WHERE b.title LIKE ? ESCAPE '!'
                   ORDER BY b.score DESC, b.scorerCount DESC
                   LIMIT 5""",
                (pat,),
            )]
            authors = [dict(r) for r in conn.execute(
                """SELECT author, book_count, avg_score, total_comments
                   FROM author_stats
                   WHERE author LIKE ? ESCAPE '!'
                   ORDER BY total_comments DESC
                   LIMIT 3""",
                (pat,),
            )]
            tags = [dict(r) for r in conn.execute(
                """SELECT tag, book_count, avg_score
                   FROM tag_stats
                   WHERE tag LIKE ? ESCAPE '!'
                   ORDER BY book_count DESC
                   LIMIT 4""",
                (pat,),
            )]
            matched_uids = self._find_user_ids(q)
            users = []
            if matched_uids:
                sample = matched_uids[:200]
                ph = ",".join("?" for _ in sample)
                for r in conn.execute(
                    f"""SELECT user_id AS id, comment_count, avg_comment_score
                        FROM user_stats WHERE user_id IN ({ph})
                        ORDER BY comment_count DESC LIMIT 3""",
                    sample,
                ):
                    item = dict(r)
                    uname, _ = self._user_info(int(item["id"]))
                    item["userName"] = uname
                    users.append(item)
        return {"books": books, "authors": authors, "users": users, "tags": tags}

    def random_book(self, qs: dict[str, list[str]]) -> dict[str, Any]:
        mode = first(qs, "mode", "classic")
        tag = first(qs, "tag")
        with self.connect() as conn:
            where = ["b.title IS NOT NULL AND TRIM(b.title) <> ''"]
            params: list[Any] = []
            joins = "JOIN book_stats s ON s.book_id = b.bookId"
            if tag:
                joins = "JOIN book_tags bt ON bt.book_id = b.bookId AND bt.tag = ? " + joins
                params.append(tag)
            if mode == "gem":
                # 冷门遗珠：高评分但评论数适中
                where.append("b.score >= 7.5 AND s.comment_count BETWEEN 10 AND 120 AND s.distinct_users >= 8")
            elif mode == "controversial":
                # 争议之作：好评与差评均超 25%，讨论度高
                where.append("s.comment_count >= 100 AND s.distinct_users >= 50 AND (s.c1 + s.c2) * 1.0 / s.comment_count >= 0.25 AND (s.c4 + s.c5) * 1.0 / s.comment_count >= 0.25")
            elif mode == "any":
                where.append("s.comment_count >= 5")
            else:
                # 经典佳作：高口碑、高讨论
                where.append("b.score >= 7.5 AND s.comment_count >= 80 AND s.distinct_users >= 40")
            where_sql = " WHERE " + " AND ".join(where)
            id_rows = conn.execute(
                f"SELECT b.bookId FROM books b {joins}{where_sql}", params
            ).fetchall()
            if not id_rows and tag:
                # 放宽标签内门槛
                id_rows = conn.execute(
                    """SELECT b.bookId FROM book_tags bt
                       JOIN books b ON b.bookId = bt.book_id
                       JOIN book_stats s ON s.book_id = b.bookId
                       WHERE bt.tag = ? AND s.comment_count >= 3""",
                    (tag,),
                ).fetchall()
            if not id_rows:
                raise ApiError("没有找到可推荐的随机作品", 404)
            chosen_id = int(random.choice(id_rows)[0])
            bundle = self._book_bundle(conn, chosen_id)
            top_comment = None
            crow = conn.execute(
                """SELECT _id, bookId, createrId, content, createdAt, praiseCount, replyCount, score
                   FROM comments
                   WHERE bookId = ? AND length(content) >= 40
                   ORDER BY praiseCount DESC, length(content) DESC
                   LIMIT 1""",
                (chosen_id,),
            ).fetchone()
            if crow is None:
                crow = conn.execute(
                    """SELECT _id, bookId, createrId, content, createdAt, praiseCount, replyCount, score
                       FROM comments WHERE bookId = ?
                       ORDER BY praiseCount DESC LIMIT 1""",
                    (chosen_id,),
                ).fetchone()
            if crow is not None:
                top_comment = dict(crow)
                uname, _ = self._user_info(int(top_comment["createrId"]))
                top_comment["userName"] = uname or None
        return {"mode": mode, "pool_size": len(id_rows), "bundle": bundle, "top_comment": top_comment}

    def batch_books(self, qs: dict[str, list[str]]) -> dict[str, Any]:
        ids = self._ids(qs, limit=60)
        if not ids:
            return {"items": []}
        ph = ",".join("?" for _ in ids)
        with self.connect() as conn:
            rows = conn.execute(
                f"""SELECT b.bookId, b.status, b.tags, b.score, b.scorerCount, b.title,
                           b.countWord, b.author, b.cover, b.updateAt, b.caseId,
                           COALESCE(s.comment_count, 0) AS comment_count,
                           s.avg_comment_score, s.positive_rate, s.last_comment_at,
                           COALESCE(s.distinct_users, 0) AS distinct_users
                    FROM books b LEFT JOIN book_stats s ON s.book_id = b.bookId
                    WHERE b.bookId IN ({ph})""",
                ids,
            ).fetchall()
        by_id = {}
        for r in rows:
            it = dict(r)
            it["tags_list"] = split_tags(it.get("tags"))
            by_id[int(it["bookId"])] = it
        return {"items": [by_id[i] for i in ids if i in by_id]}

    def batch_users(self, qs: dict[str, list[str]]) -> dict[str, Any]:
        ids = self._ids(qs, limit=60)
        if not ids:
            return {"items": []}
        ph = ",".join("?" for _ in ids)
        with self.connect() as conn:
            rows = conn.execute(
                f"""SELECT user_id AS id, comment_count, avg_comment_score, positive_rate,
                           c0, c1, c2, c3, c4, c5, distinct_books, first_comment_at, last_comment_at,
                           praise_received, reply_received, long_count
                    FROM user_stats WHERE user_id IN ({ph})""",
                ids,
            ).fetchall()
        by_id = {}
        for r in rows:
            it = dict(r)
            uid = int(it["id"])
            uname, avid = self._user_info(uid)
            it["userName"] = uname or None
            it["avatarId"] = avid or None
            by_id[uid] = it
        return {"items": [by_id[i] for i in ids if i in by_id]}

    def batch_comments(self, qs: dict[str, list[str]]) -> dict[str, Any]:
        raw = first(qs, "ids")
        if not raw:
            return {"items": []}
        cids: list[str] = []
        for piece in raw.split(","):
            piece = piece.strip()
            if piece and len(piece) <= 64 and piece not in cids:
                cids.append(piece)
        if len(cids) > 60:
            raise ApiError("一次最多查询 60 条书评")
        if not cids:
            return {"items": []}
        ph = ",".join("?" for _ in cids)
        with self.connect() as conn:
            rows = conn.execute(
                f"""SELECT c._id, c.bookId, c.createrId, c.content, c.createdAt, c.essence,
                           c.inReview, c.jurisdiction, c.praiseCount, c.replyCount, c.score,
                           c.shielded, c.tags, c.updateAt, c.voting, c.collected, c.replyable,
                           b.title AS bookTitle, b.author AS bookAuthor
                    FROM comments c LEFT JOIN books b ON b.bookId = c.bookId
                    WHERE c._id IN ({ph})""",
                cids,
            ).fetchall()
        by_id = {}
        for r in rows:
            it = dict(r)
            uname, avid = self._user_info(int(it["createrId"]))
            it["userName"] = uname or None
            it["userAvatarId"] = avid or None
            by_id[str(it["_id"])] = it
        return {"items": [by_id[cid] for cid in cids if cid in by_id]}

    # ------------------------------------------------------------------ dispatch
    def dispatch(self, path: str, qs: dict[str, list[str]]) -> Any:
        if path == "/api/meta":
            return self.meta
        if path == "/api/health":
            return {"ok": True, "app": APP_NAME, "version": APP_VERSION, "db_bytes": self.db_path.stat().st_size}
        if path == "/api/suggest":
            return self.suggest(qs)
        if path == "/api/random":
            return self.random_book(qs)
        if path == "/api/books/batch":
            return self.batch_books(qs)
        if path == "/api/users/batch":
            return self.batch_users(qs)
        if path == "/api/comments/batch":
            return self.batch_comments(qs)
        if path == "/api/books":
            return self.list_books(qs)
        if path.startswith("/api/books/") and path.endswith("/comments"):
            mid = path[len("/api/books/"):-len("/comments")].strip("/")
            if not mid.isdigit():
                raise ApiError("书籍 ID 应为整数", 404)
            return self.list_comments(qs, forced_book_id=int(mid))
        if path.startswith("/api/books/"):
            mid = path[len("/api/books/"):].strip("/")
            if not mid.isdigit():
                raise ApiError("书籍 ID 应为整数", 404)
            return self.book_detail(int(mid))
        if path == "/api/comments":
            return self.list_comments(qs)
        if path == "/api/users":
            return self.list_users(qs)
        if path.startswith("/api/users/") and path.endswith("/comments"):
            uid = path[len("/api/users/"):-len("/comments")].strip("/")
            if not uid.isdigit():
                raise ApiError("读者 ID 应为整数", 404)
            return self.list_comments(qs, forced_user_id=int(uid))
        if path.startswith("/api/users/"):
            uid = path[len("/api/users/"):].strip("/")
            if not uid.isdigit():
                raise ApiError("读者 ID 应为整数", 404)
            return self.user_detail(int(uid))
        if path == "/api/tags":
            return self.list_tags(qs)
        if path == "/api/authors":
            return self.list_authors(qs)
        if path == "/api/compare/books":
            return self.compare_books(qs)
        if path == "/api/compare/users":
            return self.compare_users(qs)
        raise ApiError("接口不存在", 404)


# --------------------------------------------------------------------------- HTTP
class PresenceManager:
    """跟踪阅读页面持有的 SSE 连接；最后一个页面断开后关闭本地服务。"""

    def __init__(self, enabled: bool = True, *, grace: float = 2.0,
                 startup_timeout: float = 30.0,
                 on_shutdown: Callable[[], None] | None = None) -> None:
        self.enabled = enabled
        self._grace = grace
        self._startup_timeout = startup_timeout
        self._on_shutdown = on_shutdown or (lambda: os._exit(0))
        self._lock = threading.Lock()
        self._connections: dict[int, str] = {}
        self._next_id = 0
        self._ever_connected = False
        self._closing = False
        self._close_timer: threading.Timer | None = None
        self._startup_timer: threading.Timer | None = None

    @property
    def closing(self) -> bool:
        return self._closing

    def arm_startup_timeout(self) -> None:
        """自动打开浏览器时兜底：若 30 秒内没有任何阅读页面连入，退出服务。"""
        if not self.enabled:
            return
        with self._lock:
            if self._ever_connected or self._connections or self._closing or self._startup_timer is not None:
                return
            timer = threading.Timer(self._startup_timeout, self._on_startup_timeout)
            timer.daemon = True
            self._startup_timer = timer
            timer.start()

    def register(self, client_id: str) -> int | None:
        if not self.enabled:
            return None
        with self._lock:
            if self._closing:
                return None
            if self._startup_timer is not None:
                self._startup_timer.cancel()
                self._startup_timer = None
            if self._close_timer is not None:
                self._close_timer.cancel()
                self._close_timer = None
            self._ever_connected = True
            self._next_id += 1
            self._connections[self._next_id] = client_id
            return self._next_id

    def unregister(self, conn_id: int | None) -> None:
        if conn_id is None:
            return
        with self._lock:
            self._connections.pop(conn_id, None)
            if (not self.enabled or self._closing or self._connections
                    or self._close_timer is not None):
                return
            timer = threading.Timer(self._grace, self._on_empty_timeout)
            timer.daemon = True
            self._close_timer = timer
            timer.start()

    def begin_shutdown(self) -> None:
        with self._lock:
            self._closing = True
            for timer in (self._startup_timer, self._close_timer):
                if timer is not None:
                    timer.cancel()
            self._startup_timer = None
            self._close_timer = None

    def _on_startup_timeout(self) -> None:
        with self._lock:
            self._startup_timer = None
            if self._ever_connected or self._connections or self._closing:
                return
            self._closing = True
            self._on_shutdown()

    def _on_empty_timeout(self) -> None:
        with self._lock:
            self._close_timer = None
            if self._closing or self._connections:
                return
            self._closing = True
            self._on_shutdown()


class ReaderHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 64

    def __init__(self, addr: tuple[str, int], archive: Archive, web_dir: Path, *,
                 auto_exit: bool = True,
                 on_shutdown: Callable[[], None] | None = None) -> None:
        super().__init__(addr, ReaderHandler)
        self.archive = archive
        self.web_dir = web_dir.resolve()
        self.presence = PresenceManager(enabled=auto_exit, on_shutdown=on_shutdown)


class ReaderHandler(BaseHTTPRequestHandler):
    server_version = "YouShuYiCun/1.4"
    protocol_version = "HTTP/1.1"
    _LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1", "[::1]"})

    def log_message(self, fmt: str, *args: Any) -> None:  # keep console quiet
        if getattr(self.server, "verbose", False) and sys.stderr is not None:
            try:
                sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))
            except Exception:
                pass

    def _is_loopback_host(self, raw_host: str) -> bool:
        host = (raw_host or "").strip().lower()
        if not host:
            return True
        if host.startswith("["):
            end = host.find("]")
            if end < 0:
                return False
            hostname = host[: end + 1]
        else:
            hostname = host.split(":", 1)[0]
        return hostname in self._LOOPBACK_HOSTS

    def _is_same_origin_post(self) -> bool:
        if not self._is_loopback_host(self.headers.get("Host", "")):
            return False
        sfs = (self.headers.get("Sec-Fetch-Site") or "").strip().lower()
        if sfs and sfs not in ("same-origin", "none"):
            return False
        origin = (self.headers.get("Origin") or "").strip()
        if origin:
            if origin.lower() == "null":
                return False
            parsed = urllib.parse.urlsplit(origin)
            if parsed.scheme not in ("http", "https"):
                return False
            if not self._is_loopback_host(parsed.netloc):
                return False
            actual_port = self.server.server_address[1]
            if parsed.port is not None and parsed.port != actual_port:
                return False
        referer = (self.headers.get("Referer") or "").strip()
        if referer:
            parsed = urllib.parse.urlsplit(referer)
            if not self._is_loopback_host(parsed.netloc):
                return False
        return True

    def _send_bytes(self, status: int, body: bytes, content_type: str,
                    extra: dict[str, str] | None = None,
                    compressible: bool = True) -> None:
        headers = dict(extra or {})
        if (compressible and len(body) >= 1024
                and "gzip" in (self.headers.get("Accept-Encoding") or "").lower()
                and "Content-Encoding" not in headers):
            body = gzip.compress(body, compresslevel=5)
            headers["Content-Encoding"] = "gzip"
            existing_vary = headers.get("Vary", "")
            headers["Vary"] = f"{existing_vary}, Accept-Encoding" if existing_vary else "Accept-Encoding"
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        for k, v in headers.items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass

    def _send_json(self, obj: Any, status: int = 200) -> None:
        body = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self._send_bytes(status, body, "application/json; charset=utf-8",
                         {"Cache-Control": "no-store"})

    def _send_static(self, path: str) -> None:
        web_dir = self.server.web_dir  # type: ignore[attr-defined]
        rel = "index.html" if path in ("", "/") else path.lstrip("/")
        try:
            target = (web_dir / rel).resolve()
            target.relative_to(web_dir)
        except (ValueError, OSError):
            raise ApiError("路径无效", 404)
        if not target.is_file():
            raise ApiError("文件不存在", 404)
        ctype, _ = mimetypes.guess_type(target.name)
        if target.suffix == ".js":
            ctype = "text/javascript"
        elif target.suffix == ".css":
            ctype = "text/css"
        elif target.suffix == ".html":
            ctype = "text/html"
        elif target.suffix == ".svg":
            ctype = "image/svg+xml"
        elif target.suffix == ".ico":
            ctype = "image/x-icon"
        elif not ctype:
            ctype = "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript", "application/json", "image/svg+xml"):
            ctype += "; charset=utf-8"
        body = target.read_bytes()
        headers = {"Cache-Control": "no-cache" if target.suffix in (".html", ".js", ".css") else "public, max-age=3600"}
        if target.suffix == ".html":
            headers["Content-Security-Policy"] = (
                "default-src 'self'; img-src 'self' data:; "
                "style-src 'self' 'unsafe-inline'; script-src 'self'; "
                "object-src 'none'; base-uri 'none'; frame-ancestors 'none'"
            )
            headers["X-Frame-Options"] = "DENY"
        self._send_bytes(200, body, ctype, headers)

    def _serve_presence(self, qs: dict[str, list[str]]) -> None:
        """SSE 长连接：页面打开期间保持，页面关闭后由内核关闭连接。"""
        presence: PresenceManager = self.server.presence
        if not presence.enabled:
            self._send_bytes(204, b"", "text/plain; charset=utf-8", {"Cache-Control": "no-store"}, compressible=False)
            return
        client_id = (qs.get("id") or [""])[0][:128]
        if not client_id:
            self._send_json({"error": "缺少客户端标识"}, 400)
            return
        conn_id = presence.register(client_id)
        if conn_id is None:
            self._send_json({"error": "阅读器正在退出"}, 503)
            return
        self.close_connection = True
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Accel-Buffering", "no")
            self.end_headers()
            self.wfile.write(b"retry: 1000\n\n: connected\n\n")
            self.wfile.flush()
            last_ping = time.monotonic()
            while not presence.closing:
                try:
                    readable, _, _ = select.select([self.connection], [], [], 0.25)
                except (OSError, ValueError):
                    break
                if readable:
                    try:
                        data = self.connection.recv(1024)
                    except (OSError, ValueError):
                        break
                    if not data:
                        break
                if time.monotonic() - last_ping >= 10.0:
                    self.wfile.write(b": ping\n\n")
                    self.wfile.flush()
                    last_ping = time.monotonic()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError, ValueError):
            pass
        finally:
            presence.unregister(conn_id)

    def do_GET(self) -> None:  # noqa: N802
        if not self._is_loopback_host(self.headers.get("Host", "")):
            self._send_json({"error": "仅允许本机回环地址访问"}, 403)
            return
        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path
        try:
            if path == "/api/presence":
                qs = urllib.parse.parse_qs(parsed.query, keep_blank_values=True)
                self._serve_presence(qs)
                return
            if path.startswith("/api/"):
                qs = urllib.parse.parse_qs(parsed.query, keep_blank_values=True)
                result = self.server.archive.dispatch(path, qs)  # type: ignore[attr-defined]
                self._send_json(result)
            else:
                self._send_static(path)
        except ApiError as e:
            if path.startswith("/api/"):
                self._send_json({"error": e.message}, e.status)
            else:
                self._send_bytes(e.status, e.message.encode("utf-8"), "text/plain; charset=utf-8")
        except Exception:
            log_exception()
            if path.startswith("/api/"):
                self._send_json({"error": "读取数据时发生内部错误，请查看运行日志"}, 500)
            else:
                self._send_bytes(500, b"Internal Server Error", "text/plain; charset=utf-8")

    def do_POST(self) -> None:  # noqa: N802
        if not self._is_same_origin_post():
            self._send_json({"error": "拒绝跨站或非本机来源请求"}, 403)
            return
        parsed = urllib.parse.urlsplit(self.path)
        if parsed.path != "/api/shutdown":
            self._send_json({"error": "接口不存在"}, 404)
            return
        # 消费请求体避免 HTTP/1.1 管线残留
        try:
            clen = int(self.headers.get("Content-Length") or "0")
            if 0 < clen <= 65536:
                self.rfile.read(clen)
        except Exception:
            pass
        self.server.presence.begin_shutdown()
        self._send_json({"ok": True, "message": "阅读器正在退出，可以关闭此页面"})
        try:
            self.wfile.flush()
        except Exception:
            pass
        # 打包版由 PyInstaller 父进程等待子进程结束后清理 _MEI 临时目录；目录版/源码模式直接退出。
        threading.Timer(0.3, lambda: os._exit(0)).start()

    def do_HEAD(self) -> None:  # noqa: N802
        self.do_GET()


# --------------------------------------------------------------------------- launcher
def app_log_path() -> Path:
    """窗口模式没有控制台；启动与运行异常落盘到用户目录，便于排查。"""
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
    if not base:
        base = str(Path.home())
    return Path(base) / APP_NAME / "logs" / "app.log"


def log_exception() -> None:
    message = traceback.format_exc()
    try:
        target = app_log_path()
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("a", encoding="utf-8") as fh:
            stamp = datetime.now().isoformat(timespec="seconds")
            fh.write(f"[{stamp}]\n{message}\n")
    except Exception:
        pass
    if sys.stderr is not None:
        try:
            sys.stderr.write(message)
            sys.stderr.flush()
        except Exception:
            pass


def resource_paths() -> tuple[Path, Path]:
    if getattr(sys, "frozen", False):
        base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
        return base / "web", base / "data"
    return HERE / "web", PROJECT_ROOT / "data"


def show_error(message: str) -> None:
    if os.name == "nt":
        try:
            import ctypes

            ctypes.windll.user32.MessageBoxW(0, message, APP_NAME, 0x10)
            return
        except Exception:
            pass
    if sys.stderr is not None:
        try:
            print(message, file=sys.stderr)
        except Exception:
            pass


def log_launch_note(message: str) -> None:
    """记录浏览器启动路径；窗口模式下排查启动问题用，失败时回退到程序目录。"""
    stamp = datetime.now().isoformat(timespec="seconds")
    line = f"[{stamp}] {message}\n"
    for target in (
        app_log_path(),
        Path(sys.executable).resolve().parent / "logs" / "launch.log" if getattr(sys, "frozen", False) else None,
    ):
        if target is None:
            continue
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("a", encoding="utf-8") as fh:
                fh.write(line)
            return
        except Exception:
            continue


def open_browser_window(url: str) -> None:
    """交给系统默认浏览器打开；由 Shell 启动可避开打包进程直接拉起浏览器的受限环境问题。"""
    log_launch_note(f"open_browser: url={url} via default browser")
    try:
        opened = webbrowser.open(url)
        log_launch_note(f"webbrowser.open -> {opened}")
        if opened:
            return None
    except Exception as exc:
        log_launch_note(f"webbrowser.open failed: {exc!r}\n{traceback.format_exc()}")
    try:
        os.startfile(url)  # type: ignore[attr-defined]
        log_launch_note("os.startfile(url) dispatched")
    except Exception as exc:
        log_launch_note(f"os.startfile failed: {exc!r}\n{traceback.format_exc()}")
    return None


def pick_port(host: str, preferred: int) -> int:
    if preferred:
        return preferred
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind((host, 0))
        return int(s.getsockname()[1])


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(prog=APP_NAME, description="优书遗存 · 本地只读阅读器")
    parser.add_argument("--port", type=int, default=0, help="监听端口（默认自动选择空闲端口）")
    parser.add_argument("--host", default="127.0.0.1", help="监听地址，默认仅本机")
    parser.add_argument("--no-browser", action="store_true", help="只启动本地服务，不打开窗口")
    parser.add_argument("--stay-alive", action="store_true", help="页面关闭后保持服务运行（开发/自动化用）")
    parser.add_argument("--db", default="", help="指定数据库路径（开发用）")
    parser.add_argument("--meta", default="", help="指定元数据 JSON 路径（开发用）")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args(argv)

    web_dir, data_dir = resource_paths()
    if args.db:
        db_path = Path(args.db)
    else:
        compressed = data_dir / "yousuu_reader.sqlite.zst"
        plain = data_dir / "yousuu_reader.sqlite"
        db_path = compressed if compressed.exists() else plain
    meta_path = Path(args.meta) if args.meta else data_dir / "archive_meta.json"
    try:
        archive = Archive(db_path, meta_path)
        port = pick_port(args.host, args.port)
        httpd = ReaderHTTPServer((args.host, port), archive, web_dir,
                                 auto_exit=not args.stay_alive,
                                 on_shutdown=lambda: os._exit(0))
        httpd.verbose = args.verbose  # type: ignore[attr-defined]
        actual_port = httpd.server_address[1]
        url = f"http://127.0.0.1:{actual_port}/"
        if sys.stdout is not None:
            print(f"{APP_NAME} 已启动: {url}", flush=True)
        thread = threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.25}, daemon=True)
        thread.start()

        if not args.no_browser:
            httpd.presence.arm_startup_timeout()
            open_browser_window(url)
        try:
            while True:
                time.sleep(0.5)
        except KeyboardInterrupt:
            pass
        httpd.shutdown()
        httpd.server_close()
        return 0
    except Exception as e:  # pragma: no cover - launcher path
        log_exception()
        show_error(
            f"{APP_NAME} 启动失败：\n{e}\n\n"
            "请确认 data 目录中的数据库与 archive_meta.json 完整，且主程序所在目录可写。\n"
            f"详细日志：{app_log_path()}"
        )
        return 1


if __name__ == "__main__":
    sys.exit(main())
