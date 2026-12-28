#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""后端 API 回归、边界、安全与性能基准测试。"""
from __future__ import annotations

import gzip
import json
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PORT = 8879
BASE = f"http://127.0.0.1:{PORT}"


def req(path: str, *, method: str = "GET", headers: dict[str, str] | None = None,
        data: bytes | None = None) -> tuple[int, dict[str, str], bytes, float]:
    hdrs = dict(headers or {})
    r = urllib.request.Request(BASE + path, data=data, headers=hdrs, method=method)
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(r, timeout=15) as resp:
            raw = resp.read()
            return resp.status, dict(resp.headers.items()), raw, (time.perf_counter() - t0) * 1000.0
    except urllib.error.HTTPError as e:
        raw = e.read()
        return e.code, dict(e.headers.items()), raw, (time.perf_counter() - t0) * 1000.0


def get_json(path: str, *, accept_gzip: bool = False) -> tuple[int, dict, float, dict[str, str]]:
    hdrs = {"Accept-Encoding": "gzip"} if accept_gzip else {}
    status, headers, raw, ms = req(path, headers=hdrs)
    if headers.get("Content-Encoding", "").lower() == "gzip":
        raw = gzip.decompress(raw)
    return status, json.loads(raw.decode("utf-8")), ms, headers


def main() -> int:
    proc = subprocess.Popen(
        [sys.executable, str(ROOT / "app" / "server.py"),
         "--host", "127.0.0.1", "--port", str(PORT), "--no-browser", "--stay-alive"],
        cwd=str(ROOT),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        deadline = time.time() + 15.0
        while time.time() < deadline:
            try:
                st, health, _, _ = get_json("/api/health")
                if st == 200 and health.get("ok"):
                    break
            except Exception:
                time.sleep(0.15)
        else:
            raise RuntimeError("服务启动超时")

        # 1. 修复验证：avg_min 浮点小数
        st, j, ms, _ = get_json("/api/books?avg_min=4.5&avg_max=5.0&comments_min=10")
        assert st == 200 and j["total"] > 0, f"avg_min float failed: {st} {j}"
        print(f"[PASS] avg_min float (4.5..5.0): total={j['total']}, {ms:.1f}ms")

        # 2. 修复验证：非法输入边界（NaN、Inf、超大整数、倒挂范围）
        for bad_url, desc in [
            ("/api/books?score_min=nan", "score_min=nan"),
            ("/api/books?score_min=inf", "score_min=inf"),
            ("/api/books?page=999999999999999999999", "huge page"),
            ("/api/books?score_min=8&score_max=5", "inverted score"),
            ("/api/books?avg_min=4.5&avg_max=3.0", "inverted avg"),
            ("/api/comments?date_from=2024-07-19&date_to=2024-01-01", "inverted date"),
            ("/api/comments?len_min=500&len_max=100", "inverted len"),
            ("/api/books?tags=a,b,c,d,e,f", "too many tags (>5)"),
        ]:
            st, j, _, _ = get_json(bad_url)
            assert st == 400 and "error" in j, f"{desc} expected 400, got {st}: {j}"
            print(f"[PASS] boundary {desc} -> 400 ({j['error']})")

        # 3. 修复验证：北京时间自然日（2024-07-19 应命中 7 条而非 UTC 3 条）
        st, j, ms, _ = get_json("/api/comments?date_from=2024-07-19&date_to=2024-07-19")
        assert st == 200 and j["total"] == 7, f"Beijing date expected 7, got {j.get('total')}"
        print(f"[PASS] Beijing date 2024-07-19: total={j['total']} (was 3 in UTC), {ms:.1f}ms")

        # 4. 新功能：多标签交叉筛选
        st, j, ms, _ = get_json("/api/books?tags=" + urllib.parse.quote("玄幻,奇幻"))
        assert st == 200 and j["total"] > 0, f"multi-tags failed: {st}"
        for it in j["items"][:5]:
            assert "玄幻" in it["tags_list"] and "奇幻" in it["tags_list"]
        print(f"[PASS] multi-tags 玄幻+奇幻: total={j['total']}, {ms:.1f}ms")

        # 5. 新功能：praise_min + praise 排序 + book_id 精确限定返回 book_info
        st, j, ms, _ = get_json("/api/comments?praise_min=100&sort=praise&page_size=10")
        assert st == 200 and j["sort"] == "praise" and len(j["items"]) > 0
        assert j["items"][0]["praiseCount"] >= j["items"][-1]["praiseCount"] >= 100
        print(f"[PASS] comments praise_min=100 sort=praise: total={j['total']}, top={j['items'][0]['praiseCount']}, {ms:.1f}ms")

        st, j, ms, _ = get_json("/api/comments?book_id=141152&page_size=5")
        assert st == 200 and j.get("book_info", {}).get("bookId") == 141152
        print(f"[PASS] comments book_id=141152 book_info={j['book_info']['title']}, {ms:.1f}ms")

        # 6. 新功能：实时联想 /api/suggest、随机漫游 /api/random、批量查询 /batch
        st, j, ms, _ = get_json("/api/suggest?q=" + urllib.parse.quote("诡秘"))
        assert st == 200 and len(j["books"]) > 0
        print(f"[PASS] suggest(诡秘): books={len(j['books'])}, authors={len(j['authors'])}, tags={len(j['tags'])}, users={len(j['users'])}, {ms:.1f}ms")

        for mode in ("classic", "gem", "controversial", "any"):
            st, j, ms, _ = get_json(f"/api/random?mode={mode}")
            assert st == 200 and j["bundle"]["book"]["bookId"] > 0 and j["pool_size"] > 0
            print(f"[PASS] random({mode}): pool={j['pool_size']}, pick=《{j['bundle']['book']['title']}》, {ms:.1f}ms")

        st, j, ms, _ = get_json("/api/books/batch?ids=141152,166895")
        assert st == 200 and [x["bookId"] for x in j["items"]] == [141152, 166895]
        print(f"[PASS] books/batch: count={len(j['items'])}, {ms:.1f}ms")

        # 7. 新功能：作品/读者详情增强与对比增强
        st, j, ms, _ = get_json("/api/books/141152")
        assert st == 200 and len(j.get("yearly", [])) > 0
        print(f"[PASS] book detail yearly: years={len(j['yearly'])}, {ms:.1f}ms")

        st, j, ms, _ = get_json("/api/users/1241512")
        assert st == 200 and len(j.get("favorite_tags", [])) > 0 and len(j.get("yearly", [])) > 0
        print(f"[PASS] user detail favorite_tags={len(j['favorite_tags'])}, years={len(j['yearly'])}, {ms:.1f}ms")

        st, j, ms, _ = get_json("/api/compare/books?ids=141152,166895")
        assert st == 200 and isinstance(j.get("common_readers_count"), int) and j["common_readers_count"] >= 0
        print(f"[PASS] compare/books common_readers_count={j['common_readers_count']}, {ms:.1f}ms")

        st, j, ms, _ = get_json("/api/compare/users?ids=1241512,516602")
        assert st == 200 and isinstance(j.get("common_books_total"), int)
        print(f"[PASS] compare/users common_books_total={j['common_books_total']}, taste_agreement={j.get('taste_agreement')}, {ms:.1f}ms")

        # 8. Gzip 压缩验证
        st, j, ms, hdrs = get_json("/api/meta", accept_gzip=True)
        assert st == 200 and hdrs.get("Content-Encoding", "").lower() == "gzip" and "summary" in j
        print(f"[PASS] gzip /api/meta: Content-Length={hdrs.get('Content-Length')} B, {ms:.1f}ms")

        # 9. 安全验证：跨站 Origin / Sec-Fetch-Site 拦截 POST /api/shutdown
        st, _, raw, _ = req("/api/shutdown", method="POST",
                            headers={"Origin": "https://evil.example", "Content-Type": "application/json"},
                            data=b"{}")
        assert st == 403, f"cross-origin shutdown expected 403, got {st}: {raw}"
        st2, _, raw2, _ = req("/api/shutdown", method="POST",
                              headers={"Sec-Fetch-Site": "cross-site", "Content-Type": "application/json"},
                              data=b"{}")
        assert st2 == 403, f"cross-site shutdown expected 403, got {st2}: {raw2}"
        # 确认服务仍活着
        st_alive, _, _, _ = get_json("/api/health")
        assert st_alive == 200
        print("[PASS] security: cross-origin / cross-site POST /api/shutdown blocked (403) & server alive")

        # 10. 核心接口延迟基准（预热后取 5 次中位数）
        bench_paths = [
            "/api/books?sort=score&order=desc",
            "/api/books?sort=comments&order=desc",
            "/api/books?sort=avg_comment&order=desc",
            "/api/books?sort=words&order=desc",
            "/api/comments?page=1&page_size=25",
            "/api/comments?score=5&page=1&page_size=25",
            "/api/users?sort=comments",
            "/api/authors?sort=comments&min_books=1",
            "/api/books/141152/comments?sort=praise&page_size=12",
        ]
        print("\n=== Latency Benchmark (median of 5 runs, localhost HTTP) ===")
        for p in bench_paths:
            get_json(p)  # warmup
            times = []
            for _ in range(5):
                st, _, ms, _ = get_json(p)
                assert st == 200
                times.append(ms)
            times.sort()
            print(f"  {times[2]:6.2f} ms  {p}")

        # 11. 正常同源 POST /api/shutdown 验证
        st, _, _, _ = req("/api/shutdown", method="POST",
                          headers={"Origin": BASE, "Content-Type": "application/json"},
                          data=b"{}")
        assert st == 200
        proc.wait(timeout=5)
        print(f"[PASS] same-origin POST /api/shutdown -> 200, exit={proc.returncode}")
        return 0
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()


if __name__ == "__main__":
    raise SystemExit(main())
