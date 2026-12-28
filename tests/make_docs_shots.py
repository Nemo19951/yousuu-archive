# -*- coding: utf-8 -*-
"""生成 README 用的干净界面截图（1440×900，无操作 toast）。"""
from pathlib import Path
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8877/"
OUT = Path(__file__).resolve().parents[1] / "docs" / "screenshots"
OUT.mkdir(parents=True, exist_ok=True)

with sync_playwright() as pw:
    browser = pw.chromium.launch(channel="msedge", headless=True)
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    p = ctx.new_page()
    p.goto(BASE, wait_until="domcontentloaded")
    p.wait_for_selector(".hero", timeout=30000)
    p.evaluate("localStorage.clear()")
    p.reload(wait_until="domcontentloaded")
    p.wait_for_selector(".hero", timeout=30000)
    p.wait_for_selector("#wander-slot .wander-title", timeout=15000)
    p.evaluate("document.fonts.ready")
    p.wait_for_timeout(400)
    p.screenshot(path=str(OUT / "home.png"))

    # 夜间主题首页截图
    p.evaluate("localStorage.setItem('ys.theme', 'dark'); document.documentElement.dataset.theme = 'dark';")
    p.wait_for_timeout(200)
    p.screenshot(path=str(OUT / "home-dark.png"))
    p.evaluate("localStorage.removeItem('ys.theme'); delete document.documentElement.dataset.theme;")

    def shot(route, sel, name, seed="", full=False):
        if seed:
            p.evaluate(seed)
        p.goto(BASE + "#" + route, wait_until="domcontentloaded")
        if seed:
            p.reload(wait_until="domcontentloaded")
        p.wait_for_selector(sel, timeout=30000)
        p.evaluate("document.fonts.ready")
        p.wait_for_timeout(350)
        p.screenshot(path=str(OUT / name), full_page=full)

    shot("/books", ".book-grid .book-card", "books.png")
    shot("/book/141152", ".detail-title", "book-detail.png")
    shot("/comments", ".comment-list .comment-card", "comments.png")
    shot("/user/1241512", ".user-hero-name", "reader.png")
    p.evaluate("localStorage.setItem('ys.shelf.books', JSON.stringify([141152, 166895, 193881])); localStorage.setItem('ys.shelf.users', JSON.stringify([1241512]));")
    p.goto(BASE + "#/shelf", wait_until="domcontentloaded")
    p.reload(wait_until="domcontentloaded")
    p.wait_for_selector(".book-grid .book-card", timeout=30000)
    p.evaluate("document.fonts.ready")
    p.wait_for_timeout(350)
    p.screenshot(path=str(OUT / "shelf.png"))
    p.evaluate("localStorage.setItem('ys.compare.books', JSON.stringify([141152, 166895])); localStorage.setItem('ys.compare.users', JSON.stringify([1241512, 788913]));")
    p.goto(BASE + "#/compare?tab=books", wait_until="domcontentloaded")
    p.reload(wait_until="domcontentloaded")
    p.wait_for_selector(".compare-table", timeout=30000)
    p.evaluate("document.fonts.ready")
    p.wait_for_timeout(400)
    p.screenshot(path=str(OUT / "compare.png"))
    p.goto(BASE + "#/compare?tab=users", wait_until="domcontentloaded")
    p.wait_for_selector(".compare-table", timeout=30000)
    p.evaluate("document.fonts.ready")
    p.wait_for_timeout(350)
    p.screenshot(path=str(OUT / "compare-readers.png"))
    p.evaluate("localStorage.clear()")
    browser.close()
print("screenshots written to", OUT)
