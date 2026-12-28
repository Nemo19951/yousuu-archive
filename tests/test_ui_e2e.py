#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""端到端 UI 功能验证与视觉截图脚本（Playwright + Edge headless）。"""
from __future__ import annotations

import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
PORT = 8881
BASE = f"http://127.0.0.1:{PORT}/"
SHOT_DIR = ROOT / "tests" / "_verify_shots"


def wait_ready(proc: subprocess.Popen, timeout: float = 25.0) -> None:
    t0 = time.time()
    while time.time() - t0 < timeout:
        if proc.poll() is not None:
            out, err = proc.communicate(timeout=2)
            raise RuntimeError(f"server exited early: {proc.returncode}\nSTDOUT:\n{out}\nSTDERR:\n{err}")
        try:
            with urllib.request.urlopen(BASE + "api/health", timeout=2) as r:
                if r.status == 200:
                    return
        except Exception:
            time.sleep(0.15)
    raise RuntimeError("server startup timeout")


def main() -> int:
    import os
    import shutil
    SHOT_DIR.mkdir(parents=True, exist_ok=True)
    source_py = os.environ.get("YOUSHU_SOURCE_PYTHON") or shutil.which("python") or sys.executable
    proc = subprocess.Popen(
        [source_py, str(ROOT / "app" / "server.py"),
         "--host", "127.0.0.1", "--port", str(PORT), "--no-browser", "--stay-alive"],
        cwd=str(ROOT),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    console_errors: list[str] = []
    page_errors: list[str] = []
    report: dict[str, object] = {}
    try:
        wait_ready(proc)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="msedge", headless=True)
            context = browser.new_context(viewport={"width": 1440, "height": 900})
            page = context.new_page()
            page.on("pageerror", lambda err: page_errors.append(str(err)))
            page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)

            # 1. 首页与档案漫游
            page.goto(BASE, wait_until="networkidle")
            page.wait_for_selector(".hero", timeout=15000)
            page.wait_for_selector("#wander-slot .wander-title", timeout=15000)
            report["home_wander_title"] = page.locator("#wander-slot .wander-title").inner_text().strip()
            page.screenshot(path=str(SHOT_DIR / "01_home_light.png"), full_page=False)

            # 2. 夜间主题 + 字号切换
            page.click("#btn-theme")
            assert page.evaluate("document.documentElement.dataset.theme") == "dark"
            page.screenshot(path=str(SHOT_DIR / "02_home_dark.png"), full_page=False)
            page.click("#btn-font-size")
            assert page.evaluate("document.documentElement.dataset.font") == "md"
            page.click("#btn-font-size")
            assert page.evaluate("document.documentElement.dataset.font") == "lg"
            page.click("#btn-font-size")
            assert page.evaluate("document.documentElement.dataset.font || ''") == ""
            page.click("#btn-theme")  # 切回日间
            assert page.evaluate("document.documentElement.dataset.theme || ''") == ""
            report["theme_and_font"] = "PASS"

            # 3. 顶部全局实时搜索联想
            page.click("#global-q")
            page.fill("#global-q", "诡秘")
            page.wait_for_selector("#search-suggest:not([hidden]) .suggest-item", timeout=10000)
            suggest_count = page.locator("#search-suggest .suggest-item").count()
            assert suggest_count >= 3, f"suggest_count={suggest_count}"
            report["suggest_count"] = suggest_count
            page.keyboard.press("Escape")
            assert page.locator("#search-suggest").is_hidden()

            # 4. 书库：多标签交叉筛选 + 浮点 avg_min + 收藏与对比
            page.goto(BASE + "#/books?tags=%E7%8E%84%E5%B9%BB,%E5%A5%87%E5%B9%BB&avg_min=3.5", wait_until="networkidle")
            page.wait_for_selector(".book-card", timeout=15000)
            report["books_multi_tag_count"] = page.locator(".book-card").count()
            assert report["books_multi_tag_count"] > 0

            # 5. 作品详情页：年度趋势 + 评分芯片重置 Bug 验证 + 精确书评跳转 + 加入书架与对比
            page.goto(BASE + "#/book/141152", wait_until="networkidle")
            page.wait_for_selector(".detail-title", timeout=15000)
            page.wait_for_selector(".year-bars .year-bar", timeout=10000)
            report["book_detail_years"] = page.locator(".year-bars .year-bar").count()
            page.screenshot(path=str(SHOT_DIR / "03_book_detail.png"), full_page=False)

            # 点 5 分再点全部评分（验证原 Bug 修复）
            page.locator("#comments-sec .chip-group a.chip", has_text="5 分").click()
            page.wait_for_function("location.hash.includes('cscore=5')", timeout=10000)
            page.locator("#comments-sec .chip-group a.chip", has_text="全部评分").click()
            page.wait_for_function("!location.hash.includes('cscore=')", timeout=10000)
            report["book_cscore_reset"] = "PASS"

            # 排序按获赞
            page.select_option("form[data-form='book-comments'] select[name='csort']", "praise")
            page.locator("form[data-form='book-comments'] button[type='submit']").click()
            page.wait_for_function("location.hash.includes('csort=praise')", timeout=10000)
            page.wait_for_selector("#comments-sec .comment-card .comment-stat b", timeout=10000)
            report["book_top_praise"] = page.locator("#comments-sec .comment-card .comment-stat b").first.inner_text().strip()

            # 加入书架 & 加入对比 & 收藏一条书评
            page.locator(".detail-actions [data-action='toggle-shelf']").click()
            page.locator(".detail-actions [data-action='toggle-compare']").click()
            page.locator("#comments-sec .comment-card [data-action='toggle-shelf']").first.click()
            assert page.locator("#compare-count").inner_text().strip() == "1"
            assert page.locator("#shelf-count").inner_text().strip() == "2"

            # 6. 验证顶栏「对比」按钮现在可正常跳转（原 Bug 修复）
            page.click("#compare-jump")
            page.wait_for_function("location.hash.startsWith('#/compare')", timeout=10000)
            page.wait_for_selector(".compare-table", timeout=10000)
            report["topbar_compare_jump"] = "PASS"

            # 再通过对比台搜索器加入第二本书并核对共同读者徽章
            page.fill("#picker-q", "道诡异仙")
            page.wait_for_selector("#picker-results button[data-action='picker-add']", timeout=10000)
            page.locator("#picker-results button[data-action='picker-add']").first.click()
            page.wait_for_selector(".cmp-shared .badge-pine", timeout=10000)
            report["compare_shared_badge"] = page.locator(".cmp-shared .badge-pine").inner_text().strip()
            page.screenshot(path=str(SHOT_DIR / "04_compare.png"), full_page=False)

            # 7. 验证「在书评长河中查看」使用 book_id 精确限定并显示横幅
            page.goto(BASE + "#/book/141152", wait_until="networkidle")
            page.locator(".detail-actions a", has_text="在书评长河中查看").click()
            page.wait_for_function("location.hash.includes('book_id=141152')", timeout=10000)
            page.wait_for_selector(".scope-banner", timeout=10000)
            report["comments_exact_scope"] = page.locator(".scope-banner").inner_text().strip()[:40]

            # 8. 书评长河：高亮关键词 + 最低获赞排序
            page.goto(BASE + "#/comments?q=%E8%AE%BE%E5%AE%9A&praise_min=50&sort=praise", wait_until="networkidle")
            page.wait_for_selector(".comment-card mark", timeout=15000)
            report["comment_highlight_marks"] = page.locator(".comment-card mark").count()

            # 9. 读者详情页：常读题材标签 + 星级筛选芯片
            page.goto(BASE + "#/user/1241512", wait_until="networkidle")
            page.wait_for_selector(".user-hero-name", timeout=15000)
            page.locator("#user-comments .chip-group a.chip", has_text="5 分").click()
            page.wait_for_function("location.hash.includes('uscore=5')", timeout=10000)
            page.locator("#user-comments .chip-group a.chip", has_text="全部评分").click()
            page.wait_for_function("!location.hash.includes('uscore=')", timeout=10000)
            report["user_score_filter"] = "PASS"

            # 10. 我的书架（作品 / 书评 / 最近翻阅）
            page.goto(BASE + "#/shelf", wait_until="networkidle")
            page.wait_for_selector(".book-grid .book-card", timeout=10000)
            report["shelf_books"] = page.locator(".book-grid .book-card").count()
            page.screenshot(path=str(SHOT_DIR / "05_shelf.png"), full_page=False)
            page.locator("[data-action='shelf-tab'][data-tab='comments']").click()
            page.wait_for_selector(".comment-list .comment-card", timeout=10000)
            report["shelf_comments"] = page.locator(".comment-list .comment-card").count()
            page.locator("[data-action='shelf-tab'][data-tab='history']").click()
            page.wait_for_selector(".book-grid .book-card", timeout=10000)
            report["shelf_history"] = page.locator(".book-grid .book-card").count()

            # 11. 移动端视口防横向溢出检查
            page.set_viewport_size({"width": 390, "height": 844})
            for route_hash, key in [
                ("#/home", "mobile_home_overflow"),
                ("#/books", "mobile_books_overflow"),
                ("#/book/141152", "mobile_book_overflow"),
                ("#/shelf", "mobile_shelf_overflow"),
            ]:
                page.goto(BASE + route_hash, wait_until="networkidle")
                page.wait_for_timeout(300)
                ov = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
                report[key] = ov
                assert ov <= 1, f"{key} overflow={ov}"

            report["console_errors"] = console_errors
            report["page_errors"] = page_errors
            assert not console_errors, f"console_errors={console_errors}"
            assert not page_errors, f"page_errors={page_errors}"
            print(json.dumps(report, ensure_ascii=False, indent=2))
            browser.close()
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
