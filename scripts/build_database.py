#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""优书遗存 · 数据层构建脚本

读取原始公开归档 yousuu.sqlite（始终保持只读、不修改），复制一份到本项目
data/yousuu_reader.sqlite，在副本中补充查询索引与派生统计表，随后无损压缩为
data/yousuu_reader.sqlite.zst，并生成 data/archive_meta.json 供阅读器首页及筛选面板使用。

原始三张表 books / comments / users 的每一个字段、每一行都会原样保留。
新增内容：
  - comments.created_ts：由 createdAt 派生的 UTC Unix 秒时间戳（仅用于索引）
  - idx_*：查询索引
  - book_stats / user_stats / tag_stats / author_stats / book_tags：派生汇总表
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sqlite3
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT.parent / "20261228-优书网GitHub遗迹" / "yousuu.sqlite"
OUT = ROOT / "data" / "yousuu_reader.sqlite"
OUT_ZST = ROOT / "data" / "yousuu_reader.sqlite.zst"
TMP = ROOT / "data" / "yousuu_reader.building.sqlite"
META = ROOT / "data" / "archive_meta.json"
DEFAULT_ZSTD_LEVEL = 12

ORIGINAL_SHA256 = "6c7bc6671a4600582eeb1db3c428cb0a4fa09443dd4ec56b3945a88c1a290a8f"
ORIGINAL_BYTES = 693817344

T0 = time.time()


def log(msg: str) -> None:
    print(f"[{time.time() - T0:7.1f}s] {msg}", flush=True)


def file_info(path: Path) -> dict:
    h = hashlib.sha256()
    size = 0
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(4 * 1024 * 1024), b""):
            h.update(chunk)
            size += len(chunk)
    return {"bytes": size, "sha256": h.hexdigest()}


def compress_zstd(src: Path, dst: Path, level: int) -> dict:
    """单线程流式 zstd 无损压缩；先写 .building，成功后原子替换。"""
    try:
        import zstandard as zstd
    except ImportError as exc:
        raise RuntimeError("缺少 zstandard，请先运行 python -m pip install zstandard") from exc
    tmp = dst.with_name(dst.name + ".building")
    if tmp.exists():
        tmp.unlink()
    log(f"开始: zstd 压缩 {src.name} -> {dst.name}（level {level}）")
    started = time.time()
    try:
        cctx = zstd.ZstdCompressor(level=level, write_checksum=True, write_content_size=True)
        with open(src, "rb") as fin, open(tmp, "wb") as fout:
            with cctx.stream_writer(fout, closefd=False) as writer:
                while True:
                    buf = fin.read(8 * 1024 * 1024)
                    if not buf:
                        break
                    writer.write(buf)
        os.replace(tmp, dst)
    except BaseException:
        if tmp.exists():
            tmp.unlink()
        raise
    info = file_info(dst)
    info["elapsed"] = time.time() - started
    log(
        f"完成: zstd 压缩 ({info['elapsed']:.1f}s, {info['bytes']} bytes / "
        f"{info['bytes'] / 1048576:.1f} MiB, {info['bytes'] / src.stat().st_size * 100:.1f}%)"
    )
    return info


def verify_zstd(dst: Path, expected: dict) -> None:
    """流式解压一遍并核对大小与 SHA256；顺带验证帧校验和。"""
    import zstandard as zstd

    log(f"开始: 解压校验 {dst.name}")
    started = time.time()
    digest = hashlib.sha256()
    size = 0
    with open(dst, "rb") as fin:
        dctx = zstd.ZstdDecompressor()
        with dctx.stream_reader(fin, read_across_frames=True) as reader:
            while True:
                buf = reader.read(16 * 1024 * 1024)
                if not buf:
                    break
                digest.update(buf)
                size += len(buf)
    if size != expected["bytes"] or digest.hexdigest() != expected["sha256"]:
        raise RuntimeError(
            f"zstd 解压校验失败: 得到 {size} bytes / {digest.hexdigest()}，"
            f"期望 {expected['bytes']} bytes / {expected['sha256']}"
        )
    log(f"完成: 解压校验 ({time.time() - started:.1f}s, {size} bytes, SHA256 一致)")


def compress_and_verify(src: Path, dst: Path, level: int, raw_info: dict) -> dict:
    comp = compress_zstd(src, dst, level)
    verify_zstd(dst, raw_info)
    comp["file"] = dst.name
    comp["compression"] = {
        "format": "zstd",
        "level": level,
        "file": dst.name,
        "bytes": comp["bytes"],
        "sha256": comp["sha256"],
        "uncompressed_bytes": raw_info["bytes"],
        "uncompressed_sha256": raw_info["sha256"],
        "ratio": round(comp["bytes"] / raw_info["bytes"], 4),
    }
    return comp


def apply_archive_compression(meta: dict, out_info: dict, comp_info: dict) -> None:
    archive = meta.setdefault("archive", {})
    archive.update({
        "packaged_file": comp_info["file"],
        "packaged_bytes": comp_info["bytes"],
        "packaged_sha256": comp_info["sha256"],
        "sqlite_file": OUT.name,
        "sqlite_bytes": out_info["bytes"],
        "sqlite_sha256": out_info["sha256"],
        "compression": comp_info["compression"],
        "note": (
            "原始三张表的每一行、每一个字段都原样保留；仅在打包副本中增加了只读查询索引、"
            "comments.created_ts 派生列与 book_stats / user_stats / tag_stats / author_stats / book_tags 派生汇总表。"
            "为减小分发体积，打包库以 zstd 无损压缩保存，阅读器首次启动时解压到本地缓存并核对大小与 SHA256。"
        ),
    })


def step(conn: sqlite3.Connection, label: str, sql: str) -> None:
    log(f"开始: {label}")
    t = time.time()
    conn.executescript(sql)
    log(f"完成: {label} ({time.time() - t:.1f}s, 文件 {OUT_STAT().st_size / 1048576:.1f} MiB)")


def OUT_STAT():
    return TMP.stat()


def main() -> int:
    parser = argparse.ArgumentParser(description="优书遗存数据库构建（含 zstd 压缩与元数据）")
    parser.add_argument("--keep-raw", action="store_true", help="压缩后保留未压缩的 data/yousuu_reader.sqlite")
    parser.add_argument("--compress-only", action="store_true", help="不重建数据库，只压缩现有 data/yousuu_reader.sqlite 并更新 meta")
    parser.add_argument("--level", type=int, default=DEFAULT_ZSTD_LEVEL, help=f"zstd 压缩级别（默认 {DEFAULT_ZSTD_LEVEL}）")
    args = parser.parse_args()
    if not 1 <= args.level <= 22:
        print("zstd 压缩级别应在 1–22 之间", file=sys.stderr)
        return 2
    if args.compress_only:
        if not OUT.exists():
            print(f"找不到未压缩数据库: {OUT}", file=sys.stderr)
            return 2
        if not META.exists():
            print(f"找不到元数据: {META}", file=sys.stderr)
            return 2
        out_info = file_info(OUT)
        log(f"未压缩库: {out_info['bytes']} bytes / {out_info['bytes'] / 1048576:.1f} MiB / sha256 {out_info['sha256']}")
        comp_info = compress_and_verify(OUT, OUT_ZST, args.level, out_info)
        meta = json.loads(META.read_text(encoding="utf-8"))
        apply_archive_compression(meta, out_info, comp_info)
        app_meta = meta.setdefault("app", {})
        app_meta["version"] = "1.1.0"
        app_meta["build_time"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        META.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        log(f"archive_meta.json 已更新 ({META.stat().st_size} bytes)")
        if not args.keep_raw:
            OUT.unlink()
            log("已移除未压缩数据库（如需保留请加 --keep-raw）")
        log("压缩流程完成")
        return 0
    if not SRC.exists():
        print(f"找不到原始数据库: {SRC}", file=sys.stderr)
        return 2
    OUT.parent.mkdir(parents=True, exist_ok=True)
    for p in (TMP, Path(str(TMP) + "-journal"), Path(str(TMP) + "-wal"), Path(str(TMP) + "-shm")):
        if p.exists():
            p.unlink()

    log(f"复制原始库 {SRC} -> {TMP.name}")
    t = time.time()
    with open(SRC, "rb") as fin, open(TMP, "wb") as fout:
        while True:
            buf = fin.read(16 * 1024 * 1024)
            if not buf:
                break
            fout.write(buf)
    log(f"复制完成 ({time.time() - t:.1f}s, {TMP.stat().st_size / 1048576:.1f} MiB)")

    conn = sqlite3.connect(str(TMP))
    conn.execute("PRAGMA journal_mode=OFF")
    conn.execute("PRAGMA synchronous=OFF")
    conn.execute("PRAGMA cache_size=-262144")
    conn.execute("PRAGMA temp_store=MEMORY")
    conn.execute("PRAGMA locking_mode=EXCLUSIVE")
    conn.execute("PRAGMA page_size=4096")

    # ------------------------------------------------------------------ columns
    cols = [r[1] for r in conn.execute("PRAGMA table_info(comments)")]
    if "created_ts" not in cols:
        step(conn, "comments 增加派生列 created_ts", "ALTER TABLE comments ADD COLUMN created_ts INTEGER;")
    log("开始: 回填 created_ts")
    t = time.time()
    conn.execute("BEGIN")
    conn.execute("UPDATE comments SET created_ts = CAST(strftime('%s', createdAt) AS INTEGER)")
    conn.commit()
    bad = conn.execute("SELECT COUNT(*) FROM comments WHERE created_ts IS NULL").fetchone()[0]
    log(f"完成: 回填 created_ts ({time.time() - t:.1f}s, NULL={bad})")
    if bad:
        raise RuntimeError("created_ts 回填存在 NULL")

    # ------------------------------------------------------------------ indexes
    t = time.time()
    log("开始: comments 索引组（book / user / time / score）")
    conn.executescript(
        """
        CREATE INDEX IF NOT EXISTS idx_comments_book_created ON comments(bookId, created_ts DESC);
        CREATE INDEX IF NOT EXISTS idx_comments_user_created ON comments(createrId, created_ts DESC);
        CREATE INDEX IF NOT EXISTS idx_comments_created ON comments(created_ts DESC);
        CREATE INDEX IF NOT EXISTS idx_comments_score_created ON comments(score, created_ts DESC);
        -- 单书/单读者评论按赞数或回复数排序（避免每次都对数万行 TEMP B-TREE）
        CREATE INDEX IF NOT EXISTS idx_comments_book_praise ON comments(bookId, praiseCount DESC, replyCount DESC, created_ts DESC);
        CREATE INDEX IF NOT EXISTS idx_comments_book_replies ON comments(bookId, replyCount DESC, praiseCount DESC, created_ts DESC);
        CREATE INDEX IF NOT EXISTS idx_comments_user_praise ON comments(createrId, praiseCount DESC, replyCount DESC, created_ts DESC);
        CREATE INDEX IF NOT EXISTS idx_comments_user_replies ON comments(createrId, replyCount DESC, praiseCount DESC, created_ts DESC);
        """
    )
    log(f"完成: comments 索引组 ({time.time() - t:.1f}s, 文件 {TMP.stat().st_size / 1048576:.1f} MiB)")

    t = time.time()
    log("开始: books 排序索引组")
    conn.executescript(
        """
        CREATE INDEX IF NOT EXISTS idx_books_score ON books(score DESC, scorerCount DESC);
        CREATE INDEX IF NOT EXISTS idx_books_scorers ON books(scorerCount DESC);
        CREATE INDEX IF NOT EXISTS idx_books_words ON books(countWord DESC);
        CREATE INDEX IF NOT EXISTS idx_books_updated ON books(updateAt DESC);
        CREATE INDEX IF NOT EXISTS idx_books_title ON books(title COLLATE NOCASE);
        CREATE INDEX IF NOT EXISTS idx_books_author ON books(author);
        """
    )
    log(f"完成: books 排序索引组 ({time.time() - t:.1f}s, 文件 {TMP.stat().st_size / 1048576:.1f} MiB)")

    # ------------------------------------------------------------------ derived tables
    conn.executescript(
        """
        DROP TABLE IF EXISTS book_stats;
        CREATE TABLE book_stats (
            book_id INTEGER PRIMARY KEY,
            comment_count INTEGER NOT NULL,
            avg_comment_score REAL,
            positive_rate REAL,
            c0 INTEGER, c1 INTEGER, c2 INTEGER, c3 INTEGER, c4 INTEGER, c5 INTEGER,
            distinct_users INTEGER,
            first_comment_at TEXT,
            last_comment_at TEXT,
            praise_sum INTEGER,
            reply_sum INTEGER,
            long_count INTEGER
        ) WITHOUT ROWID;

        DROP TABLE IF EXISTS user_stats;
        CREATE TABLE user_stats (
            user_id INTEGER PRIMARY KEY,
            comment_count INTEGER NOT NULL,
            avg_comment_score REAL,
            positive_rate REAL,
            c0 INTEGER, c1 INTEGER, c2 INTEGER, c3 INTEGER, c4 INTEGER, c5 INTEGER,
            distinct_books INTEGER,
            first_comment_at TEXT,
            last_comment_at TEXT,
            praise_received INTEGER,
            reply_received INTEGER,
            long_count INTEGER
        ) WITHOUT ROWID;

        DROP TABLE IF EXISTS book_tags;
        CREATE TABLE book_tags (
            tag TEXT NOT NULL,
            book_id INTEGER NOT NULL,
            PRIMARY KEY (tag, book_id)
        ) WITHOUT ROWID;

        DROP TABLE IF EXISTS tag_stats;
        CREATE TABLE tag_stats (
            tag TEXT PRIMARY KEY,
            book_count INTEGER NOT NULL,
            rated_count INTEGER,
            avg_score REAL,
            avg_scorers REAL,
            total_scorers INTEGER,
            total_words INTEGER,
            total_comments INTEGER,
            avg_comments REAL,
            book_avg_comment_score REAL
        ) WITHOUT ROWID;

        DROP TABLE IF EXISTS author_stats;
        CREATE TABLE author_stats (
            author TEXT PRIMARY KEY,
            book_count INTEGER NOT NULL,
            rated_count INTEGER,
            avg_score REAL,
            total_scorers INTEGER,
            total_comments INTEGER,
            total_words INTEGER,
            max_score REAL
        ) WITHOUT ROWID;
        """
    )

    t = time.time()
    log("开始: 生成 book_stats（按作品汇总评论）")
    conn.execute("BEGIN")
    conn.execute(
        """
        INSERT INTO book_stats
        SELECT bookId, COUNT(*), AVG(score),
               AVG(CASE WHEN score >= 4 THEN 1.0 ELSE 0.0 END),
               SUM(CASE WHEN score = 0 THEN 1 ELSE 0 END),
               SUM(CASE WHEN score = 1 THEN 1 ELSE 0 END),
               SUM(CASE WHEN score = 2 THEN 1 ELSE 0 END),
               SUM(CASE WHEN score = 3 THEN 1 ELSE 0 END),
               SUM(CASE WHEN score = 4 THEN 1 ELSE 0 END),
               SUM(CASE WHEN score = 5 THEN 1 ELSE 0 END),
               COUNT(DISTINCT createrId), MIN(createdAt), MAX(createdAt),
               SUM(praiseCount), SUM(replyCount),
               SUM(CASE WHEN length(content) > 500 THEN 1 ELSE 0 END)
        FROM comments GROUP BY bookId
        """
    )
    conn.commit()
    log(f"完成: book_stats ({time.time() - t:.1f}s, {conn.execute('SELECT COUNT(*) FROM book_stats').fetchone()[0]} 行)")

    t = time.time()
    log("开始: 生成 user_stats（按读者汇总评论）")
    conn.execute("BEGIN")
    conn.execute(
        """
        INSERT INTO user_stats
        SELECT createrId, COUNT(*), AVG(score),
               AVG(CASE WHEN score >= 4 THEN 1.0 ELSE 0.0 END),
               SUM(CASE WHEN score = 0 THEN 1 ELSE 0 END),
               SUM(CASE WHEN score = 1 THEN 1 ELSE 0 END),
               SUM(CASE WHEN score = 2 THEN 1 ELSE 0 END),
               SUM(CASE WHEN score = 3 THEN 1 ELSE 0 END),
               SUM(CASE WHEN score = 4 THEN 1 ELSE 0 END),
               SUM(CASE WHEN score = 5 THEN 1 ELSE 0 END),
               COUNT(DISTINCT bookId), MIN(createdAt), MAX(createdAt),
               SUM(praiseCount), SUM(replyCount),
               SUM(CASE WHEN length(content) > 500 THEN 1 ELSE 0 END)
        FROM comments GROUP BY createrId
        """
    )
    conn.commit()
    log(f"完成: user_stats ({time.time() - t:.1f}s, {conn.execute('SELECT COUNT(*) FROM user_stats').fetchone()[0]} 行)")

    t = time.time()
    log("开始: 解析标签 -> book_tags")
    rows = []
    for book_id, tags in conn.execute("SELECT bookId, tags FROM books"):
        if not tags:
            continue
        for tag in {x.strip() for x in tags.split(",") if x.strip()}:
            rows.append((tag, book_id))
    conn.execute("BEGIN")
    conn.executemany("INSERT OR IGNORE INTO book_tags(tag, book_id) VALUES (?, ?)", rows)
    conn.commit()
    log(f"完成: book_tags ({time.time() - t:.1f}s, {len(rows)} 条标签关系)")

    t = time.time()
    log("开始: 生成 tag_stats")
    conn.execute("BEGIN")
    conn.execute(
        """
        INSERT INTO tag_stats
        SELECT bt.tag, COUNT(*), SUM(CASE WHEN b.score > 0 THEN 1 ELSE 0 END),
               ROUND(AVG(CASE WHEN b.score > 0 THEN b.score END), 4),
               ROUND(AVG(b.scorerCount), 2), SUM(b.scorerCount),
               SUM(CASE WHEN b.countWord > 0 THEN b.countWord ELSE 0 END),
               SUM(COALESCE(s.comment_count, 0)), ROUND(AVG(COALESCE(s.comment_count, 0)), 2),
               ROUND(AVG(s.avg_comment_score), 4)
        FROM book_tags bt
        JOIN books b ON b.bookId = bt.book_id
        LEFT JOIN book_stats s ON s.book_id = bt.book_id
        GROUP BY bt.tag
        """
    )
    conn.commit()
    log(f"完成: tag_stats ({time.time() - t:.1f}s, {conn.execute('SELECT COUNT(*) FROM tag_stats').fetchone()[0]} 行)")

    t = time.time()
    log("开始: 生成 author_stats")
    conn.execute("BEGIN")
    conn.execute(
        """
        INSERT INTO author_stats
        SELECT b.author, COUNT(*), SUM(CASE WHEN b.score > 0 THEN 1 ELSE 0 END),
               ROUND(AVG(CASE WHEN b.score > 0 THEN b.score END), 3),
               SUM(b.scorerCount), SUM(COALESCE(s.comment_count, 0)),
               SUM(CASE WHEN b.countWord > 0 THEN b.countWord ELSE 0 END), MAX(b.score)
        FROM books b
        LEFT JOIN book_stats s ON s.book_id = b.bookId
        WHERE TRIM(COALESCE(b.author, '')) <> ''
        GROUP BY b.author
        """
    )
    conn.commit()
    log(f"完成: author_stats ({time.time() - t:.1f}s, {conn.execute('SELECT COUNT(*) FROM author_stats').fetchone()[0]} 行)")

    t = time.time()
    log("开始: 派生表索引")
    conn.executescript(
        """
        CREATE INDEX IF NOT EXISTS idx_book_stats_comments ON book_stats(comment_count DESC);
        CREATE INDEX IF NOT EXISTS idx_book_stats_avg ON book_stats(avg_comment_score DESC);
        CREATE INDEX IF NOT EXISTS idx_book_stats_last ON book_stats(last_comment_at DESC);
        CREATE INDEX IF NOT EXISTS idx_user_stats_comments ON user_stats(comment_count DESC);
        CREATE INDEX IF NOT EXISTS idx_user_stats_avg ON user_stats(avg_comment_score DESC);
        CREATE INDEX IF NOT EXISTS idx_user_stats_praise ON user_stats(praise_received DESC);
        CREATE INDEX IF NOT EXISTS idx_user_stats_last ON user_stats(last_comment_at DESC);
        CREATE INDEX IF NOT EXISTS idx_author_stats_books ON author_stats(book_count DESC);
        CREATE INDEX IF NOT EXISTS idx_author_stats_avg ON author_stats(avg_score DESC);
        CREATE INDEX IF NOT EXISTS idx_author_stats_scorers ON author_stats(total_scorers DESC);
        CREATE INDEX IF NOT EXISTS idx_author_stats_comments ON author_stats(total_comments DESC);
        """
    )
    log(f"完成: 派生表索引 ({time.time() - t:.1f}s)")

    t = time.time()
    log("开始: ANALYZE（让查询规划器掌握数据分布）")
    conn.execute("ANALYZE")
    conn.commit()
    log(f"完成: ANALYZE ({time.time() - t:.1f}s)")

    log("快速完整性检查 ...")
    qc = conn.execute("PRAGMA quick_check(1)").fetchone()[0]
    log(f"quick_check = {qc}")
    if qc != "ok":
        raise RuntimeError(f"quick_check 未通过: {qc}")

    # 原始三张表的行数核对
    counts = {
        "books": conn.execute("SELECT COUNT(*) FROM books").fetchone()[0],
        "comments": conn.execute("SELECT COUNT(*) FROM comments").fetchone()[0],
        "users": conn.execute("SELECT COUNT(*) FROM users").fetchone()[0],
        "book_tags": conn.execute("SELECT COUNT(*) FROM book_tags").fetchone()[0],
    }
    log(f"行数核对: {counts}")
    conn.commit()
    conn.execute("PRAGMA optimize")
    conn.close()

    log(f"输出数据库完成，替换 {OUT.name}")
    os.replace(TMP, OUT)
    out_info = file_info(OUT)
    log(f"输出库: {out_info['bytes']} bytes / {out_info['bytes'] / 1048576:.1f} MiB / sha256 {out_info['sha256']}")
    comp_info = compress_and_verify(OUT, OUT_ZST, args.level, out_info)

    # ------------------------------------------------------------------ archive_meta.json
    log("开始: 生成 archive_meta.json")
    conn = sqlite3.connect(f"file:{OUT}?mode=ro&immutable=1", uri=True)
    conn.row_factory = sqlite3.Row
    book_bins = [
        ("暂无评分", "score = 0"),
        ("5 分以下", "score > 0 AND score < 5"),
        ("5–5.9", "score >= 5 AND score < 6"),
        ("6–6.9", "score >= 6 AND score < 7"),
        ("7–7.9", "score >= 7 AND score < 8"),
        ("8–8.9", "score >= 8 AND score < 9"),
        ("9 分及以上", "score >= 9"),
    ]
    score_distribution = []
    for label, cond in book_bins:
        score_distribution.append(
            {"label": label, "count": conn.execute(f"SELECT COUNT(*) FROM books WHERE {cond}").fetchone()[0]}
        )

    yearly = [
        {"year": r["y"], "count": r["c"]}
        for r in conn.execute(
            "SELECT substr(createdAt,1,4) AS y, COUNT(*) AS c FROM comments WHERE substr(createdAt,1,4) BETWEEN '2011' AND '2024' GROUP BY y ORDER BY y"
        )
    ]

    top_tags = [
        {"tag": r["tag"], "book_count": r["book_count"], "avg_score": r["avg_score"],
         "total_comments": r["total_comments"], "avg_comments": r["avg_comments"]}
        for r in conn.execute(
            "SELECT tag, book_count, avg_score, total_comments, avg_comments FROM tag_stats ORDER BY book_count DESC, tag LIMIT 24"
        )
    ]
    top_books = [
        {"bookId": r["bookId"], "title": r["title"], "author": r["author"], "score": r["score"],
         "scorerCount": r["scorerCount"], "comment_count": r["comment_count"],
         "avg_comment_score": r["avg_comment_score"], "positive_rate": r["positive_rate"]}
        for r in conn.execute(
            """SELECT b.bookId, b.title, b.author, b.score, b.scorerCount, s.comment_count,
                      s.avg_comment_score, s.positive_rate
               FROM book_stats s JOIN books b ON b.bookId = s.book_id
               ORDER BY s.comment_count DESC, b.scorerCount DESC LIMIT 12"""
        )
    ]
    top_readers = [
        {"id": r["id"], "userName": r["userName"], "comment_count": r["comment_count"],
         "avg_comment_score": r["avg_comment_score"], "positive_rate": r["positive_rate"],
         "praise_received": r["praise_received"]}
        for r in conn.execute(
            """SELECT u.id, u.userName, us.comment_count, us.avg_comment_score, us.positive_rate, us.praise_received
               FROM user_stats us JOIN users u ON u.id = us.user_id
               ORDER BY us.comment_count DESC, us.praise_received DESC LIMIT 12"""
        )
    ]
    top_authors = [
        {"author": r["author"], "book_count": r["book_count"], "avg_score": r["avg_score"],
         "total_scorers": r["total_scorers"], "total_comments": r["total_comments"]}
        for r in conn.execute(
            "SELECT author, book_count, avg_score, total_scorers, total_comments FROM author_stats ORDER BY total_comments DESC, total_scorers DESC LIMIT 12"
        )
    ]
    summary = {
        "total_books": conn.execute("SELECT COUNT(*) FROM books").fetchone()[0],
        "rated_books": conn.execute("SELECT COUNT(*) FROM books WHERE score > 0").fetchone()[0],
        "total_comments": conn.execute("SELECT COUNT(*) FROM comments").fetchone()[0],
        "total_users": conn.execute("SELECT COUNT(*) FROM users").fetchone()[0],
        "total_tags": conn.execute("SELECT COUNT(*) FROM tag_stats").fetchone()[0],
        "total_authors": conn.execute("SELECT COUNT(*) FROM author_stats").fetchone()[0],
        "book_tag_links": conn.execute("SELECT COUNT(*) FROM book_tags").fetchone()[0],
        "commented_books": conn.execute("SELECT COUNT(*) FROM book_stats").fetchone()[0],
        "commented_users": conn.execute("SELECT COUNT(*) FROM user_stats").fetchone()[0],
        "comment_date_min": conn.execute("SELECT MIN(createdAt) FROM comments").fetchone()[0],
        "comment_date_max": conn.execute("SELECT MAX(createdAt) FROM comments").fetchone()[0],
        "avg_book_score": conn.execute("SELECT AVG(score) FROM books WHERE score > 0").fetchone()[0],
        "avg_comment_score": conn.execute("SELECT AVG(score) FROM comments").fetchone()[0],
        "total_comment_praise": conn.execute("SELECT SUM(praiseCount) FROM comments").fetchone()[0],
        "total_comment_replies": conn.execute("SELECT SUM(replyCount) FROM comments").fetchone()[0],
        "total_words": conn.execute("SELECT SUM(CASE WHEN countWord > 0 THEN countWord ELSE 0 END) FROM books").fetchone()[0],
        "zero_scorer_books": conn.execute("SELECT COUNT(*) FROM books WHERE score = 0").fetchone()[0],
    }
    meta = {
        "app": {"name": "优书遗存", "version": "1.1.0", "build_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S")},
        "archive": {
            "title": "优书网公开数据存档",
            "source_repo": "https://github.com/HeliumOctahelide/yousuu-database",
            "source_release": "sqlite / yousuu.zip (2024-08-11)",
            "snapshot_cutoff": "2024-07-19",
            "original_file": "yousuu.sqlite",
            "original_bytes": ORIGINAL_BYTES,
            "original_sha256": ORIGINAL_SHA256,
        },
        "summary": summary,
        "charts": {
            "book_score_distribution": score_distribution,
            "comment_score_distribution": [
                {"score": r[0], "count": r[1]} for r in conn.execute("SELECT score, COUNT(*) FROM comments GROUP BY score ORDER BY score")
            ],
            "books_by_status": [
                {"status": r[0], "count": r[1]} for r in conn.execute("SELECT status, COUNT(*) FROM books GROUP BY status ORDER BY status")
            ],
            "comments_by_year": yearly,
        },
        "top": {"tags": top_tags, "books": top_books, "readers": top_readers, "authors": top_authors},
    }
    conn.close()
    apply_archive_compression(meta, out_info, comp_info)
    META.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    log(f"archive_meta.json 写入完成 ({META.stat().st_size} bytes)")
    if not args.keep_raw:
        OUT.unlink()
        log("已移除未压缩数据库（如需保留请加 --keep-raw）")
    log("全部完成")
    return 0


if __name__ == "__main__":
    sys.exit(main())
