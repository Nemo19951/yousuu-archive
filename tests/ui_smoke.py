# -*- coding: utf-8 -*-
"""优书遗存 · 浏览器冒烟与截图脚本（Playwright + Edge headless）"""
import json
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8877/"
OUT = Path(__file__).resolve().parent / "shots"
OUT.mkdir(parents=True, exist_ok=True)

errors = []
warnings = []
result = {}

def note_console(msg):
    if msg.type == "error":
        # 末尾的无效书籍用例故意请求 /api/books/999999999，浏览器会为预期 404 打印一条通用控制台错误。
        if "status of 404" in msg.text:
            return
        errors.append(f"console: {msg.text}")
    elif msg.type == "warning":
        warnings.append(msg.text)

with sync_playwright() as pw:
    browser = pw.chromium.launch(channel="msedge", headless=True)
    ctx = browser.new_context(viewport={"width": 1440, "height": 980})
    page = ctx.new_page()
    page.on("console", note_console)
    page.on("pageerror", lambda exc: errors.append(f"pageerror: {exc}"))

    def goto(route, wait_sel):
        page.goto(BASE + "#" + route, wait_until="domcontentloaded")
        page.wait_for_selector(wait_sel, timeout=30000)
        page.wait_for_timeout(120)

    def text(sel):
        return page.locator(sel).first.inner_text().strip()

    # 1. 首页
    page.goto(BASE, wait_until="domcontentloaded")
    page.wait_for_selector(".hero", timeout=30000)
    page.evaluate("localStorage.clear()")
    page.reload(wait_until="domcontentloaded")
    page.wait_for_selector(".hero", timeout=30000)
    page.wait_for_timeout(300)
    result["home_title"] = page.title()
    result["home_stat_cards"] = page.locator(".stat-card").count()
    result["home_rank_rows"] = page.locator(".rank-row").count()
    result["home_overflow"] = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
    page.screenshot(path=str(OUT / "01-home.png"), full_page=True)
    print("OK home", result["home_title"], "overflow", result["home_overflow"])

    # 2. 书库卡片
    goto("/books", ".book-grid .book-card")
    result["books_cards"] = page.locator(".book-grid .book-card").count()
    result["books_total"] = text(".result-count")
    result["books_sample"] = [page.locator(".book-card-title").nth(i).inner_text() for i in range(3)]
    page.screenshot(path=str(OUT / "02-books-cards.png"), full_page=False)

    # 3. 关键词筛选
    page.fill("#bk-q", "诡秘")
    page.click("form[data-form='books'] button[type='submit']")
    page.wait_for_function("location.hash.includes('q=')", timeout=10000)
    page.wait_for_selector(".book-grid .book-card", timeout=20000)
    page.wait_for_timeout(150)
    result["books_filter_q"] = text(".result-count")
    result["books_filter_hash"] = page.evaluate("location.hash")
    page.screenshot(path=str(OUT / "03-books-filter.png"), full_page=False)

    # 4. 列表视图
    page.click("button[data-action='book-view'][data-view='list']")
    page.wait_for_selector(".book-row", timeout=15000)
    page.wait_for_timeout(150)
    result["books_list_rows"] = page.locator(".book-row").count()
    page.screenshot(path=str(OUT / "04-books-list.png"), full_page=False)

    # 5. 加书对比
    first_add = page.locator(".book-row .add-compare").first
    first_add.click()
    page.wait_for_function("document.querySelector('#compare-count').textContent === '1'", timeout=5000)
    result["compare_count_after_book"] = text("#compare-count")

    # 6. 作品详情
    goto("/book/141152", ".detail-title")
    result["book_title"] = text(".detail-title")
    result["book_comments_shown"] = page.locator("#comments-sec .comment-card").count()
    result["book_detail_badges"] = page.locator(".detail-tags .tag-pill").count()
    page.screenshot(path=str(OUT / "05-book-detail.png"), full_page=False)
    page.screenshot(path=str(OUT / "05-book-detail-full.png"), full_page=True)

    # 7. 作品书评排序（praise）
    page.select_option("form[data-form='book-comments'] select[name='csort']", "praise")
    page.click("form[data-form='book-comments'] button[type='submit']")
    page.wait_for_function("location.hash.includes('csort=praise')", timeout=10000)
    page.wait_for_selector("#comments-sec .comment-card", timeout=20000)
    page.wait_for_timeout(100)
    result["book_comment_hash"] = page.evaluate("location.hash")
    result["book_comment_praise_first"] = text("#comments-sec .comment-card .comment-stat b")

    # 8. 全部书评
    goto("/comments", ".comment-list .comment-card")
    result["comments_shown"] = page.locator(".comment-card").count()
    result["comments_total"] = text(".result-count")
    page.screenshot(path=str(OUT / "06-comments.png"), full_page=False)
    # 搜索 + 五星 + 日期
    goto("/comments?q=%E8%AE%BE%E5%AE%9A&score=5&date_from=2024-01-01&date_to=2024-07-19", ".toolbar")
    page.wait_for_timeout(200)
    result["comments_search_total"] = text(".result-count")
    result["comments_search_cards"] = page.locator(".comment-card").count()
    result["comments_search_has_essence"] = page.locator(".comment-card .badge-amber").count()
    page.screenshot(path=str(OUT / "07-comments-search.png"), full_page=False)

    # 9. 读者列表
    goto("/users", ".user-grid .user-card")
    result["users_cards"] = page.locator(".user-card").count()
    result["users_total"] = text(".result-count")
    result["users_first"] = text(".user-card .user-card-name a")
    page.locator(".user-card .add-compare").first.click()
    page.wait_for_function("document.querySelector('#compare-count').textContent === '2'", timeout=5000)
    page.screenshot(path=str(OUT / "08-users.png"), full_page=False)

    # 10. 读者详情
    goto("/user/1241512", ".user-hero-name")
    result["user_name"] = text(".user-hero-name")
    result["user_comments_shown"] = page.locator("#user-comments .comment-card").count()
    result["user_year_bars"] = page.locator(".year-bars .year-bar").count()
    page.screenshot(path=str(OUT / "09-user-detail.png"), full_page=False)
    page.screenshot(path=str(OUT / "09-user-detail-full.png"), full_page=True)

    # 11. 标签
    goto("/tags", ".data-table tbody tr")
    result["tags_rows"] = page.locator(".data-table tbody tr").count()
    result["tags_total"] = text(".result-count")
    page.screenshot(path=str(OUT / "10-tags.png"), full_page=False)

    # 12. 作者
    goto("/authors", ".data-table tbody tr")
    result["authors_rows"] = page.locator(".data-table tbody tr").count()
    result["authors_total"] = text(".result-count")
    page.screenshot(path=str(OUT / "11-authors.png"), full_page=False)

    # 13. 对比台（作品）
    goto("/compare?tab=books", ".compare-table")
    result["compare_books_cols"] = page.locator(".compare-table thead th").count()
    result["compare_books_rows"] = page.locator(".compare-table tbody tr").count()
    page.fill("#picker-q", "诡秘")
    page.wait_for_selector("#picker-results button", timeout=10000)
    page.locator("#picker-results button:not([disabled])").first.click()
    page.wait_for_timeout(500)
    page.wait_for_selector(".compare-table", timeout=15000)
    result["compare_books_cols_after_add"] = page.locator(".compare-table thead th").count()
    page.screenshot(path=str(OUT / "12-compare-books.png"), full_page=False)
    page.screenshot(path=str(OUT / "12-compare-books-full.png"), full_page=True)

    # 14. 对比台（读者）
    goto("/compare?tab=users", ".compare-table")
    result["compare_users_cols"] = page.locator(".compare-table thead th").count()
    result["compare_users_rows"] = page.locator(".compare-table tbody tr").count()
    page.screenshot(path=str(OUT / "13-compare-users.png"), full_page=False)

    # 15. 移动端
    page.set_viewport_size({"width": 390, "height": 844})
    for name, route, sel in [
        ("14-mobile-home", "/home", ".hero"),
        ("15-mobile-books", "/books", ".book-grid .book-card, .book-row"),
        ("16-mobile-book", "/book/141152", ".detail-title"),
        ("17-mobile-comments", "/comments", ".comment-list .comment-card"),
        ("18-mobile-users", "/users", ".user-card"),
        ("19-mobile-user", "/user/1241512", ".user-hero-name"),
        ("20-mobile-tags", "/tags", ".data-table tbody tr"),
        ("21-mobile-compare", "/compare?tab=books", ".compare-table"),
    ]:
        goto(route, sel)
        if name == "15-mobile-books" and not page.locator(".book-grid .book-card").count():
            page.click("button[data-action='book-view'][data-view='cards']")
            page.wait_for_selector(".book-grid .book-card", timeout=15000)
        page.wait_for_timeout(160)
        overflow = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
        result[f"overflow::{route}"] = overflow
        page.screenshot(path=str(OUT / (name + ".png")), full_page=False)
        if name == "14-mobile-home":
            result["mobile_hero_line_fits"] = page.evaluate("(() => { const el = document.querySelector('.hero-line'); return !!el && el.getBoundingClientRect().right <= el.parentElement.getBoundingClientRect().right + 0.5; })()")
        if name == "15-mobile-books":
            result["mobile_filter_widths"] = page.eval_on_selector_all(".filter-main > .field", "els => els.map(e => Math.round(e.getBoundingClientRect().width))")
            result["mobile_filter_inner"] = page.eval_on_selector(".filter-main", "el => ({ client: el.clientWidth, scroll: el.scrollWidth })")

    # 16. 平板宽度检查
    page.set_viewport_size({"width": 768, "height": 1024})
    goto("/books", ".book-grid .book-card")
    result["tablet_overflow"] = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
    result["tablet_filter_widths"] = page.eval_on_selector_all(".filter-main > .field", "els => els.map(e => Math.round(e.getBoundingClientRect().width))")
    section = page.locator("details.filter-more")
    if section.count():
        section.evaluate("el => el.open = true")
        result["tablet_more_inner"] = page.eval_on_selector(".filter-more-grid", "el => ({ client: el.clientWidth, scroll: el.scrollWidth })")
    page.screenshot(path=str(OUT / "22-tablet-books.png"), full_page=False)

    # 17. 无效路由与错误提示
    page.set_viewport_size({"width": 1440, "height": 980})
    goto("/book/999999999", ".error-box")
    result["missing_book_error"] = text(".error-box")
    goto("/nope", ".error-box")
    result["unknown_route_error"] = text(".error-box")

    # 17. 浅色对比度检查：读取导航与正文实际计算颜色
    goto("/home", ".hero")
    result["computed"] = page.evaluate("""() => {
      const gs = (sel, prop) => { const el = document.querySelector(sel); return el ? getComputedStyle(el)[prop] : null; };
      return { bodyBg: gs('body','backgroundColor'), h1: gs('.hero h1','color'), font: gs('.hero h1','fontFamily'), sideBg: gs('.sidebar','backgroundColor'), sideWidth: document.querySelector('.sidebar').getBoundingClientRect().width };
    }""")
    browser.close()

print(json.dumps({"result": result, "errors": errors, "warnings": warnings}, ensure_ascii=False, indent=2))
