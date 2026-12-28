# -*- coding: utf-8 -*-
"""验证关闭最后一个阅读页面后服务自动退出；需要安装 Playwright 及 Edge/Chromium。

运行：
  python tests/test_page_close.py --source
  python tests/test_page_close.py --onedir
  python tests/test_page_close.py --onefile
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
PORT = 8951
BASE = f"http://127.0.0.1:{PORT}/"


def wait_http(url: str, proc: subprocess.Popen | None = None, timeout: float = 90.0) -> tuple[int, bytes, float]:
    t0 = time.time()
    last = None
    while time.time() - t0 < timeout:
        if proc is not None and proc.poll() is not None:
            raise RuntimeError(f"服务启动失败，进程已退出 code={proc.returncode}")
        try:
            with urllib.request.urlopen(url, timeout=3) as resp:
                return resp.status, resp.read(), time.time() - t0
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read(), time.time() - t0
        except Exception as exc:  # noqa: BLE001
            last = exc
            time.sleep(0.1)
    raise RuntimeError(f"等待 {url} 超时: {last}")


def health_ok() -> bool:
    try:
        with urllib.request.urlopen(BASE + "api/health", timeout=3) as resp:
            return resp.status == 200
    except Exception:
        return False


def main() -> int:
    if "--source" in sys.argv:
        target = "source"
        source_python = os.environ.get("YOUSHU_SOURCE_PYTHON") or shutil.which("python") or sys.executable
        cmd = [source_python, str(ROOT / "app" / "server.py"), "--no-browser", "--port", str(PORT)]
        workdir = ROOT
    else:
        target = "onefile" if "--onefile" in sys.argv else "onedir"
        exe = (ROOT / "dist" / ("onefile" if target == "onefile" else "onedir") / "优书遗存.exe")
        if target == "onedir":
            exe = ROOT / "dist" / "onedir" / "优书遗存" / "优书遗存.exe"
        if not exe.exists():
            print("找不到 exe:", exe, file=sys.stderr)
            return 1
        cmd = [str(exe), "--no-browser", "--port", str(PORT)]
        workdir = exe.parent

    with tempfile.TemporaryDirectory(prefix=f"youshu-pageclose-{target}-") as cache:
        env = dict(os.environ, YOUSHU_CACHE_DIR=cache)
        proc = subprocess.Popen(cmd, cwd=str(workdir), env=env)
        print(f"target={target} pid={proc.pid} fresh_cache={cache}")
        try:
            status, _, waited = wait_http(BASE + "api/health", proc)
            print(f"ready: http={status}, startup={waited:.2f}s")
            assert status == 200

            with sync_playwright() as pw:
                browser = pw.chromium.launch(channel="msedge", headless=True)
                context = browser.new_context()
                try:
                    page1 = context.new_page()
                    page1.goto(BASE, wait_until="domcontentloaded")
                    page1.wait_for_selector('html[data-reader-presence="online"]', timeout=30000)
                    page1.wait_for_selector(".hero", timeout=30000)
                    print("tab1: online")

                    # 刷新会先断开旧 SSE，再建立新连接；2 秒宽限期后服务仍应存活。
                    page1.reload(wait_until="domcontentloaded")
                    page1.wait_for_selector('html[data-reader-presence="online"]', timeout=30000)
                    time.sleep(3.0)
                    alive_after_reload = proc.poll() is None and health_ok()
                    print("after reload + 3.0s: alive =", alive_after_reload)
                    assert alive_after_reload, "刷新页面误触发退出"

                    # 两个标签页：关掉一个后另一个仍保持服务。
                    page2 = context.new_page()
                    page2.goto(BASE, wait_until="domcontentloaded")
                    page2.wait_for_selector('html[data-reader-presence="online"]', timeout=30000)
                    page2.close()
                    time.sleep(3.2)
                    alive_with_one_tab = proc.poll() is None and health_ok()
                    print("two tabs -> close one + 3.2s: alive =", alive_with_one_tab)
                    assert alive_with_one_tab, "还有标签页打开时服务被关闭"

                    # 关闭最后一个标签页：2 秒宽限期后自动退出。
                    t_close = time.time()
                    page1.close()
                    print("last tab closed; waiting for auto-exit...")
                    try:
                        code = proc.wait(timeout=8.0)
                    except subprocess.TimeoutExpired:
                        raise AssertionError("关闭最后一个页面后 8 秒内服务没有退出") from None
                    elapsed = time.time() - t_close
                    print(f"auto-exit: code={code}, elapsed={elapsed:.2f}s")
                    assert code == 0, f"退出码 {code}"
                    assert not health_ok(), "进程退出后服务仍可访问"
                    print("PASS")
                finally:
                    try:
                        browser.close()
                    except Exception:
                        pass
            return 0
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=8)
                except Exception:
                    proc.kill()
                    proc.wait()


if __name__ == "__main__":
    sys.exit(main())
