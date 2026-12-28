# -*- coding: utf-8 -*-
"""打包后冒烟：用全新缓存启动 exe（覆盖 zstd 解压与校验），验证静态资源与核心 API，再优雅退出。"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXE = ROOT / "dist" / "onefile" / "优书遗存.exe"
if "--onedir" in sys.argv:
    EXE = ROOT / "dist" / "onedir" / "优书遗存" / "优书遗存.exe"
PORT = 8899
BASE = f"http://127.0.0.1:{PORT}"
LOG = ROOT / "logs" / "test_exe.log"


def wait_http(url: str, timeout: float = 90.0) -> tuple[int, bytes, float]:
    t0 = time.time()
    last = None
    while time.time() - t0 < timeout:
        try:
            with urllib.request.urlopen(url, timeout=3) as resp:
                return resp.status, resp.read(), time.time() - t0
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read(), time.time() - t0
        except Exception as exc:  # noqa: BLE001
            last = exc
            time.sleep(0.25)
    raise RuntimeError(f"等待 {url} 超时: {last}")


def main() -> int:
    if not EXE.exists():
        print("找不到 exe:", EXE, file=sys.stderr)
        return 1
    out = []
    started = time.time()
    cache_dir = tempfile.TemporaryDirectory(prefix="youshu-test-cache-")
    env = dict(os.environ)
    env["YOUSHU_CACHE_DIR"] = cache_dir.name
    proc: subprocess.Popen[bytes] | None = subprocess.Popen(
        [str(EXE), "--no-browser", "--port", str(PORT)], cwd=str(EXE.parent), env=env
    )
    out.append(
        f"exe pid={proc.pid}, size={EXE.stat().st_size}, start={time.strftime('%H:%M:%S')}, fresh_cache={cache_dir.name}"
    )
    try:
        status, body, waited = wait_http(BASE + "/api/meta")
        out.append(f"ready: http={status}, startup={waited:.1f}s, startup_wall={time.time() - started:.1f}s")
        meta = json.loads(body)
        s = meta["summary"]
        out.append("meta: " + json.dumps({k: s[k] for k in ("total_books", "total_comments", "total_users", "total_tags", "total_authors")}, ensure_ascii=False))
        archive = meta.get("archive") or {}
        out.append(
            "archive: "
            f"packaged_file={archive.get('packaged_file')}, "
            f"packaged_mib={archive.get('packaged_bytes', 0) / 1048576:.1f}, "
            f"sqlite_mib={archive.get('sqlite_bytes', 0) / 1048576:.1f}, "
            f"format={(archive.get('compression') or {}).get('format')}"
        )
        cache_files = list(Path(cache_dir.name).iterdir())
        out.append(
            "cache: " + json.dumps(
                [{"name": p.name, "bytes": p.stat().st_size} for p in cache_files], ensure_ascii=False
            )
        )

        status, home, _ = wait_http(BASE + "/")
        text = home.decode("utf-8")
        out.append(f"home: {status}, title_ok={'优书遗存 · 离线书评档案馆' in text}, has_exit_control={'id=\"btn-exit-app\"' in text}, bytes={len(home)}")

        status, js, _ = wait_http(BASE + "/js/app.js")
        js_text = js.decode("utf-8")
        out.append(f"app.js: {status}, bytes={len(js)}, latest_stat_text={'有站点评分 ${fmtInt(s.rated_books)} 部' in js_text}, has_v1_routes={'/compare' in js_text}")
        status, css, _ = wait_http(BASE + "/css/style.css")
        css_text = css.decode("utf-8")
        out.append(f"style.css: {status}, bytes={len(css)}, mobile_grid_patch={'form[data-form=\"books\"] .filter-main > .field.span-2' in css_text}")

        status, body, _ = wait_http(BASE + "/api/books/141152")
        book = json.loads(body)
        title = (book.get("book") or book).get("title") if isinstance(book, dict) else None
        out.append(f"book detail: {status}, title={title}, keys={list(book)[:8]}")

        status, body, t = wait_http(BASE + "/api/books/141152/comments?page=1&page_size=12&sort=praise")
        j = json.loads(body)
        out.append(f"book comments praise: {status}, elapsed={t:.2f}s, total={j.get('total')}, first_praise={j['items'][0].get('praiseCount') if j.get('items') else None}")

        status, body, t = wait_http(BASE + "/api/comments?q=%E8%AE%BE%E5%AE%9A&score=5&date_from=2024-01-01&date_to=2024-07-19&page_size=25")
        j = json.loads(body)
        out.append(f"comment search: {status}, elapsed={t:.2f}s, total={j.get('total')}, items={len(j.get('items') or [])}")

        status, body, t = wait_http(BASE + "/api/compare/books?ids=141152%2C166895")
        j = json.loads(body)
        out.append(f"compare books: {status}, elapsed={t:.2f}s, items={[it['book']['title'] for it in j['items']]}")

        status, body, t = wait_http(BASE + "/api/users/1241512")
        j = json.loads(body)
        out.append(f"user detail: {status}, elapsed={t:.2f}s, name={(j.get('user') or {}).get('userName')}, stats_keys={len(j.get('stats') or {})}")

        status, body, t = wait_http(BASE + "/api/books/999999999")
        out.append(f"missing book: status={status}")

        req = urllib.request.Request(BASE + "/api/shutdown", data=b"{}", headers={"Content-Type": "application/json"}, method="POST")
        t0 = time.time()
        with urllib.request.urlopen(req, timeout=5) as resp:
            result = json.loads(resp.read())
        exited = False
        while time.time() - t0 < 20:
            if proc.poll() is not None:
                exited = True
                break
            time.sleep(0.25)
        out.append(f"shutdown: ok={bool(result.get('ok'))}, exited={exited}, poll={proc.poll()}, waited={time.time() - t0:.1f}s")
        if not exited:
            raise RuntimeError("优雅退出超时")
        proc = None
    finally:
        if proc is not None:
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True)
            time.sleep(1.0)
        try:
            cache_dir.cleanup()
        except OSError as exc:
            out.append(f"cache cleanup warning: {exc!r}")
    out.append("exe stopped")
    text = "\n".join(out)
    print(text)
    LOG.write_text(text + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
