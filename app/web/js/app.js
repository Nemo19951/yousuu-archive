/* 优书遗存 · 前端单页应用（无框架、无外部依赖） */
(() => {
  'use strict';

  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
  const view = $('#view');
  const EMPTY = '—';

  const state = {
    meta: null,
    allTags: [],
    seq: 0,
    lastRoute: null,
    route: { name: 'home', rest: [], params: {} },
    bookView: localStorage.getItem('ys.bookView') === 'list' ? 'list' : 'cards',
    pickerSeq: 0,
    suggestSeq: 0,
    suggestIdx: -1,
    wanderMode: 'classic',
    wanderData: null,
    wanderLoading: false,
  };

  const compare = {
    books: loadNumList('ys.compare.books', 4),
    users: loadNumList('ys.compare.users', 4),
  };
  const shelf = {
    books: loadNumList('ys.shelf.books', 60),
    users: loadNumList('ys.shelf.users', 60),
    comments: loadStrList('ys.shelf.comments', 60),
    history: loadNumList('ys.history.books', 12),
  };

  // ------------------------------------------------------------------ 持久化与偏好
  function loadNumList(key, maxLen = 60) {
    try {
      const v = JSON.parse(localStorage.getItem(key) || '[]');
      if (!Array.isArray(v)) return [];
      const seen = new Set();
      const out = [];
      for (const item of v) {
        const n = Number(item);
        if (Number.isInteger(n) && n >= 0 && !seen.has(n)) {
          seen.add(n);
          out.push(n);
          if (out.length >= maxLen) break;
        }
      }
      return out;
    } catch { return []; }
  }
  function loadStrList(key, maxLen = 60) {
    try {
      const v = JSON.parse(localStorage.getItem(key) || '[]');
      if (!Array.isArray(v)) return [];
      const seen = new Set();
      const out = [];
      for (const item of v) {
        const s = String(item || '').trim();
        if (s && s.length <= 64 && !seen.has(s)) {
          seen.add(s);
          out.push(s);
          if (out.length >= maxLen) break;
        }
      }
      return out;
    } catch { return []; }
  }
  function saveCompare() {
    try {
      localStorage.setItem('ys.compare.books', JSON.stringify(compare.books));
      localStorage.setItem('ys.compare.users', JSON.stringify(compare.users));
    } catch { /* 忽略存储限额 */ }
    updateCompareUi();
  }
  function saveShelf() {
    try {
      localStorage.setItem('ys.shelf.books', JSON.stringify(shelf.books));
      localStorage.setItem('ys.shelf.users', JSON.stringify(shelf.users));
      localStorage.setItem('ys.shelf.comments', JSON.stringify(shelf.comments));
      localStorage.setItem('ys.history.books', JSON.stringify(shelf.history));
    } catch { /* 忽略存储限额 */ }
    updateShelfUi();
  }
  function recordHistory(bookId) {
    const id = Number(bookId);
    if (!Number.isInteger(id) || id <= 0) return;
    shelf.history = [id, ...shelf.history.filter((x) => x !== id)].slice(0, 12);
    try { localStorage.setItem('ys.history.books', JSON.stringify(shelf.history)); } catch { /* */ }
  }

  function applyTheme(theme) {
    const dark = theme === 'dark';
    if (dark) document.documentElement.dataset.theme = 'dark';
    else delete document.documentElement.dataset.theme;
    const metaTheme = $('meta[name="theme-color"]');
    if (metaTheme) metaTheme.setAttribute('content', dark ? '#141917' : '#173a30');
    const btn = $('#btn-theme');
    if (btn) btn.setAttribute('aria-pressed', String(dark));
    try { localStorage.setItem('ys.theme', dark ? 'dark' : 'light'); } catch { /* */ }
  }
  const FONT_STEPS = ['sm', 'md', 'lg'];
  const FONT_LABELS = { sm: '标准字号', md: '舒适字号', lg: '大号阅读' };
  function applyFont(size) {
    const s = FONT_STEPS.includes(size) ? size : 'sm';
    if (s === 'sm') delete document.documentElement.dataset.font;
    else document.documentElement.dataset.font = s;
    const btn = $('#btn-font-size');
    if (btn) {
      btn.textContent = s === 'sm' ? 'A' : (s === 'md' ? 'A+' : 'A++');
      btn.setAttribute('title', `当前：${FONT_LABELS[s]}（点击切换）`);
    }
    try { localStorage.setItem('ys.font', s); } catch { /* */ }
  }
  applyTheme(localStorage.getItem('ys.theme') === 'dark' ? 'dark' : 'light');
  applyFont(localStorage.getItem('ys.font') || 'sm');

  // ------------------------------------------------------------------ utils
  const esc = (v) => String(v ?? '').replace(/[&<>"']/g, (ch) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch]));
  const nf0 = new Intl.NumberFormat('zh-CN');
  const nf1 = new Intl.NumberFormat('zh-CN', { minimumFractionDigits: 1, maximumFractionDigits: 1 });
  const dtFull = new Intl.DateTimeFormat('zh-CN', { timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false });
  const dtDay = new Intl.DateTimeFormat('zh-CN', { timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit' });

  const fmtInt = (v) => (v === null || v === undefined || v === '' || !Number.isFinite(Number(v)) ? EMPTY : nf0.format(Number(v)));
  const fmtPct = (v) => (v === null || v === undefined || !Number.isFinite(Number(v)) ? EMPTY : nf1.format(Number(v) * 100) + '%');
  const fmtAvg5 = (v) => (v === null || v === undefined || !Number.isFinite(Number(v)) ? EMPTY : Number(v).toFixed(2));
  function ppm(part, whole) { return whole > 0 ? (part / whole * 100).toFixed(1) + '%' : EMPTY; }
  function fmtWords(v) {
    const n = Number(v);
    if (v === null || v === undefined || !Number.isFinite(n) || n <= 0) return EMPTY;
    if (n >= 1e8) return (n / 1e8).toFixed(2).replace(/\.?0+$/, '') + ' 亿字';
    if (n >= 1e4) return (n / 1e4).toFixed(1).replace(/\.0$/, '') + ' 万字';
    return fmtInt(n) + ' 字';
  }
  function fmtDate(input, withTime = false) {
    if (!input) return EMPTY;
    const s = String(input);
    const d = new Date(s);
    if (Number.isNaN(d.getTime())) return s;
    const y = d.getUTCFullYear();
    if (y <= 1 || y >= 2100) return s;
    try { return (withTime ? dtFull : dtDay).format(d).replace(/\//g, '-'); } catch { return s; }
  }
  function fmtDateDay(input) {
    if (!input) return EMPTY;
    const s = String(input);
    if (!/^\d{4}-\d{2}-\d{2}/.test(s)) return s;
    return s.slice(0, 10);
  }
  function statusInfo(status) {
    const n = Number(status);
    if (n === 0) return { label: '连载中', cls: 'status-0' };
    if (n === 1) return { label: '已完结', cls: 'status-1' };
    return { label: '断更 / 其他', cls: 'status-2' };
  }
  function statusBadge(status) {
    const s = statusInfo(status);
    return `<span class="badge badge-blue">${s.label}</span>`;
  }
  function themeFor(id) { return Math.abs(Number(id) || 0) % 9; }
  function avatarHtml(name, cls = '') {
    const ch = Array.from(String(name || '读').trim())[0] || '读';
    return `<span class="avatar ${cls}" aria-hidden="true">${esc(ch)}</span>`;
  }
  function splitTags(raw) {
    if (Array.isArray(raw)) return raw;
    return String(raw || '').split(',').map((s) => s.trim()).filter(Boolean);
  }
  function activeTagList(params) {
    const out = [];
    if (params.tag && String(params.tag).trim()) out.push(String(params.tag).trim());
    if (params.tags) {
      for (const piece of String(params.tags).split(',')) {
        const t = piece.trim();
        if (t && !out.includes(t)) out.push(t);
      }
    }
    return out.slice(0, 5);
  }
  function tagPill(tag, linkToBooks = true) {
    if (linkToBooks) return `<a class="tag-pill" href="${hrefFor('books', { tag })}">${esc(tag)}</a>`;
    return `<span class="tag-pill">${esc(tag)}</span>`;
  }
  function tagsInline(tags, limit = 99, link = true) {
    const arr = Array.isArray(tags) ? tags : splitTags(tags);
    const shown = arr.slice(0, limit).map((t) => tagPill(t, link)).join('');
    const more = arr.length > limit ? `<span class="tag-pill is-more">+${arr.length - limit}</span>` : '';
    return shown + more;
  }
  function highlightText(text, needle) {
    const safe = esc(text);
    const q = String(needle || '').trim();
    if (!q || q.length > 40) return safe;
    const escapedNeedle = esc(q).replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    try {
      return safe.replace(new RegExp(escapedNeedle, 'gi'), (m) => `<mark>${m}</mark>`);
    } catch { return safe; }
  }
  async function copyToClipboard(text) {
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        await navigator.clipboard.writeText(text);
        return true;
      }
    } catch { /* fallback */ }
    const ta = document.createElement('textarea');
    ta.value = text;
    ta.style.position = 'fixed';
    ta.style.opacity = '0';
    document.body.appendChild(ta);
    ta.select();
    let ok = false;
    try { ok = document.execCommand('copy'); } catch { ok = false; }
    ta.remove();
    return ok;
  }
  function downloadText(filename, content, mime = 'text/plain;charset=utf-8') {
    const blob = new Blob([content], { type: mime });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  // ------------------------------------------------------------------ routing / API
  function hrefFor(name, params = {}, rest = []) {
    const path = `#/${name}${rest.length ? '/' + rest.map((x) => encodeURIComponent(String(x))).join('/') : ''}`;
    const sp = new URLSearchParams();
    Object.entries(params || {}).forEach(([k, v]) => {
      if (v === null || v === undefined || v === '') return;
      sp.set(k, String(v));
    });
    const q = sp.toString();
    return q ? `${path}?${q}` : path;
  }
  function parseRoute() {
    let h = location.hash.replace(/^#\/?/, '');
    if (!h) h = 'home';
    const idx = h.indexOf('?');
    const pathPart = idx >= 0 ? h.slice(0, idx) : h;
    const qs = idx >= 0 ? h.slice(idx + 1) : '';
    const parts = pathPart.split('/').filter(Boolean).map((x) => { try { return decodeURIComponent(x); } catch { return x; } });
    const name = parts.shift() || 'home';
    const params = {};
    new URLSearchParams(qs).forEach((v, k) => { params[k] = v; });
    return { name, rest: parts, params };
  }
  function go(name, params = {}, rest = []) {
    const target = hrefFor(name, params, rest);
    if (location.hash === target) renderRoute(true); else location.hash = target;
  }
  async function api(path, params) {
    let url = '/api' + path;
    if (params) {
      const sp = new URLSearchParams();
      Object.entries(params).forEach(([k, v]) => {
        if (v === null || v === undefined || v === '') return;
        sp.set(k, String(v));
      });
      const s = sp.toString();
      if (s) url += '?' + s;
    }
    let res;
    try { res = await fetch(url, { cache: 'no-store', headers: { Accept: 'application/json' } }); }
    catch { throw new Error('无法连接本地阅读器服务，请确认程序仍在运行。'); }
    let data = null;
    try { data = await res.json(); } catch { /* 非 JSON */ }
    if (!res.ok) throw new Error((data && data.error) || `读取数据失败（HTTP ${res.status}）`);
    return data;
  }
  function toast(msg) {
    const t = $('#toast');
    if (!t) return;
    t.textContent = msg;
    t.classList.add('show');
    clearTimeout(toast._t);
    toast._t = setTimeout(() => t.classList.remove('show'), 2300);
  }

  // ------------------------------------------------------------------ 导航与顶栏
  const NAV_MAP = {
    home: 'home', books: 'books', book: 'books', comments: 'comments',
    users: 'users', user: 'users', tags: 'tags', authors: 'authors',
    compare: 'compare', shelf: 'shelf',
  };
  const CRUMBS = {
    home: '馆长办公室 · 档案馆总览', books: '馆藏目录 · 书库', book: '馆藏目录 · 作品档案', comments: '读者之声 · 书评长河',
    users: '读者名录 · 全部读者', user: '读者名录 · 读者档案', tags: '题材索引 · 标签', authors: '创作者索引 · 作者',
    compare: '对照阅览室 · 对比台', shelf: '私人书房 · 我的书架',
  };
  function updateChrome(route) {
    $$('.sidebar .nav a').forEach((a) => {
      const on = a.dataset.nav === NAV_MAP[route.name];
      a.classList.toggle('active', on);
      if (on) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current');
    });
    const crumb = $('#crumb');
    if (crumb) crumb.textContent = CRUMBS[route.name] || '优书遗存';
    const gq = $('#global-q');
    if (gq && document.activeElement !== gq) gq.value = route.name === 'books' && route.params.q ? route.params.q : '';
    closeSuggest();
    updateCompareUi();
    updateShelfUi();
  }
  function updateCompareUi() {
    const total = compare.books.length + compare.users.length;
    const el = $('#compare-count');
    if (!el) return;
    el.textContent = String(total);
    el.classList.toggle('is-empty', total === 0);
    const btn = $('#compare-jump');
    if (btn) btn.setAttribute('title', `对比台：${compare.books.length} 部作品 · ${compare.users.length} 位读者`);
  }
  function updateShelfUi() {
    const total = shelf.books.length + shelf.comments.length + shelf.users.length;
    const el = $('#shelf-count');
    if (!el) return;
    el.textContent = String(total);
    el.classList.toggle('is-empty', total === 0);
  }
  function renderSideStats() {
    const box = $('#side-stats');
    if (!box || !state.meta) return;
    const s = state.meta.summary;
    box.innerHTML = `
      <div class="side-card-label">馆藏速览</div>
      <div class="side-stat"><strong>${fmtInt(s.total_books)}</strong><span>部作品</span></div>
      <div class="side-stat"><strong>${fmtInt(s.total_comments)}</strong><span>条书评</span></div>
      <div class="side-card-note">离线档案 · 数据截至 2024.07.19<br>${fmtInt(s.total_users)} 位读者 · ${fmtInt(s.total_tags)} 个标签</div>`;
  }

  // ------------------------------------------------------------------ 通用 HTML 组件
  function coverHtml(book) {
    const theme = themeFor(book.bookId);
    const title = book.title || '（无书名）';
    const author = book.author || '佚名';
    return `<div class="cover" data-theme="${theme}" aria-hidden="true">
      <div class="cover-kicker">YOUSHU ARCHIVE</div>
      <div class="cover-title">${esc(title)}</div>
      <div class="cover-bottom"><span class="author">${esc(author)}</span><span class="mark">藏</span></div>
    </div>`;
  }
  function scoreHtml(score) {
    const n = Number(score);
    return n > 0 ? `<span class="metric-score">${n.toFixed(1)}<small>分</small></span>` : `<span class="metric-score is-empty">暂无评分</span>`;
  }
  function iconCompare() {
    return `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 5v14M5 12h14"/></svg>`;
  }
  function iconCheck() {
    return `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m5 12.5 4.5 4.5L19 7.5"/></svg>`;
  }
  function iconBookmark() {
    return `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 4h12v17l-6-4-6 4z"/></svg>`;
  }
  function iconCopy() {
    return `<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/></svg>`;
  }
  function compareButton(type, id) {
    const added = compare[type].includes(Number(id));
    return `<button type="button" class="add-compare${added ? ' is-added' : ''}" data-action="toggle-compare" data-type="${type}" data-id="${Number(id)}" aria-pressed="${added}" title="${added ? '点击从对比台移除' : '加入对比台（最多 4 项）'}">${added ? iconCheck() : iconCompare()}<span>${added ? '已加入' : '加入对比'}</span></button>`;
  }
  function shelfButton(type, id, compact = false) {
    const key = type === 'comments' ? String(id) : Number(id);
    const saved = shelf[type].includes(key);
    const labels = {
      books: saved ? '已藏书架' : '收进书架',
      users: saved ? '已关注' : '关注读者',
      comments: saved ? '已收藏' : '收藏',
    };
    return `<button type="button" class="add-shelf${saved ? ' is-saved' : ''}${compact ? ' icon-only' : ''}" data-action="toggle-shelf" data-type="${type}" data-id="${esc(String(key))}" aria-pressed="${saved}" title="${labels[type]}">${iconBookmark()}${compact ? '' : `<span>${labels[type]}</span>`}</button>`;
  }
  function loadingHtml(text = '正在整理档案…', kind = 'spinner') {
    if (kind === 'books') {
      return `<div class="skeleton skel-head"></div><div class="skeleton skel-filter"></div><div class="skel-grid">${'<div class="skeleton skel-card"></div>'.repeat(8)}</div>`;
    }
    if (kind === 'comments') {
      return `<div class="skeleton skel-head"></div><div class="skeleton skel-filter"></div><div class="skel-list">${'<div class="skeleton skel-row"></div>'.repeat(5)}</div>`;
    }
    return `<div class="boot-loading"><div class="spinner"></div><p>${esc(text)}</p></div>`;
  }
  function errorHtml(err) {
    const msg = err && err.message ? err.message : String(err || '未知错误');
    return `<div class="panel error-box"><div class="err-icon">!</div><h3>这段档案暂时翻不开</h3><p>${esc(msg)}</p><div><button type="button" class="btn btn-outline" data-action="retry">再试一次</button> <a class="btn btn-primary" href="#/home">回到总览</a></div></div>`;
  }
  function emptyHtml(title, text, actionHtml = '') {
    return `<div class="panel empty-state"><div class="empty-mark">空</div><h3>${esc(title)}</h3><p>${esc(text)}</p>${actionHtml}</div>`;
  }
  function selectOptions(options, current) {
    return options.map(([value, label]) => `<option value="${esc(value)}"${String(value) === String(current) ? ' selected' : ''}>${esc(label)}</option>`).join('');
  }
  function pillsHtml(params, excludeKeys, routeName, rest = []) {
    const defs = {
      q: '关键词', tag: '标签', tags: '多标签', title: '书名', author: '作者', author_exact: '作者', rated_only: '只看有评分',
      score_min: '评分≥', score_max: '评分≤', scorers_min: '评分人数≥', scorers_max: '评分人数≤',
      words_min: '字数≥', words_max: '字数≤', comments_min: '书评数≥', comments_max: '书评数≤', avg_min: '均分≥', avg_max: '均分≤',
      status: '状态', book_id: '作品编号', book_title: '书名含', reader: '读者', score: '评分', date_from: '从', date_to: '至',
      len_min: '长度≥', len_max: '长度≤', praise_min: '获赞≥', min_comments: '最少书评', min_books: '最少作品',
    };
    const skip = new Set(['page', 'page_size', 'sort', 'order', ...excludeKeys]);
    const parts = [];
    if (routeName === 'books') {
      const selectedTags = activeTagList(params);
      selectedTags.forEach((t) => {
        const remaining = selectedTags.filter((x) => x !== t);
        const nextParams = { ...params, tag: null, tags: null, page: null };
        if (remaining.length === 1) nextParams.tag = remaining[0];
        else if (remaining.length > 1) nextParams.tags = remaining.join(',');
        parts.push(`<span class="active-pill">标签：${esc(t)}<a href="${hrefFor('books', nextParams, rest)}" aria-label="移除标签 ${esc(t)}" title="移除标签">×</a></span>`);
      });
      skip.add('tag');
      skip.add('tags');
    }
    Object.entries(params).forEach(([k, v]) => {
      if (skip.has(k) || v === '' || v === null || v === undefined) return;
      let text = defs[k] ? defs[k] : k;
      if (k === 'rated_only') text = '只看有评分';
      else if (k === 'words_min' || k === 'words_max') text += ' ' + fmtWords(v);
      else if (k === 'status') text += ' ' + statusInfo(v).label;
      else if (k === 'len_min' || k === 'len_max') text += ' ' + fmtInt(v) + ' 字';
      else if (k === 'score_min' || k === 'score_max') text += ' ' + v + ' 分';
      else if (k === 'avg_min' || k === 'avg_max') text += ' ' + v + ' 分';
      else if (k === 'praise_min') text += ' ' + fmtInt(v) + ' 赞';
      else if (k === 'date_from' || k === 'date_to') text += ' ' + v;
      else if (k === 'author_exact') text += ' = ' + v;
      else text += '：' + v;
      const url = hrefFor(routeName, { ...params, [k]: null, page: null }, rest);
      parts.push(`<span class="active-pill">${esc(text)}<a href="${url}" aria-label="移除筛选 ${esc(defs[k] || k)}" title="移除这个筛选">×</a></span>`);
    });
    return parts.length ? `<div class="active-filters">${parts.join('')}</div>` : '';
  }
  function pager(data, params, rest = [], pageParam = 'page') {
    const pages = Number(data && data.pages);
    if (!pages || pages <= 1) return '';
    const cur = Math.max(1, Math.min(pages, Number(data.page) || 1));
    const href = (p) => hrefFor(state.route.name, { ...params, [pageParam]: p > 1 ? p : null }, rest);
    const nums = [];
    for (let p = 1; p <= pages; p++) {
      if (p === 1 || p === pages || Math.abs(p - cur) <= 2) nums.push(p);
    }
    let seq = '';
    let last = 0;
    nums.forEach((p) => {
      if (p - last > 1) seq += `<span class="ellipsis">…</span>`;
      seq += p === cur ? `<span class="active" aria-current="page">${p}</span>` : `<a class="page-link" href="${href(p)}">${p}</a>`;
      last = p;
    });
    return `<nav class="pagination" aria-label="分页">
      ${cur > 1 ? `<a class="page-link" href="${href(cur - 1)}" aria-label="上一页">‹ 上一页</a>` : `<span class="disabled" aria-disabled="true">‹ 上一页</span>`}
      ${seq}
      ${cur < pages ? `<a class="page-link" href="${href(cur + 1)}" aria-label="下一页">下一页 ›</a>` : `<span class="disabled" aria-disabled="true">下一页 ›</span>`}
      <span class="page-total">共 ${fmtInt(pages)} 页</span>
      <form class="pager-jump" data-form="jump" data-param="${pageParam}" data-pages="${pages}">
        <span>跳至</span><input name="p" inputmode="numeric" pattern="[0-9]*" maxlength="8" aria-label="跳转到第几页"><span>页</span><button type="submit" class="btn btn-xs btn-outline">前往</button>
      </form>
    </nav>`;
  }
  function pageSizeChips(params, routeName, rest = [], options = [24, 48, 96], current = 24) {
    return `<div class="chip-group" role="group" aria-label="每页显示条数">${options.map((size) => {
      const url = hrefFor(routeName, { ...params, page_size: size === options[0] ? null : size, page: null }, rest);
      const active = Number(current) === size;
      return `<a class="chip${active ? ' active' : ''}" href="${url}">${size} 条</a>`;
    }).join('')}</div>`;
  }

  function commentCard(c, opts = {}) {
    const score = Math.max(0, Math.min(5, Number(c.score) || 0));
    const uid = Number(c.createrId);
    const bid = Number(c.bookId);
    const cid = String(c._id || '');
    const name = c.userName || `读者 #${uid}`;
    const text = String(c.content ?? '');
    const lineCount = text.split('\n').length;
    const maybeLong = text.length > 260 || lineCount > 6;
    const date = fmtDate(c.createdAt, true);
    const saved = shelf.comments.includes(cid);
    const bookLink = opts.showBook
      ? `<a class="comment-book-link" href="#/book/${bid}">《${esc(c.bookTitle || '未知作品')}》</a>${c.bookAuthor ? ` · ${esc(c.bookAuthor)}` : ''} · `
      : '';
    const flags = [
      Number(c.essence) === 1 ? '<span class="badge badge-amber">精华</span>' : '',
      Number(c.shielded) === 1 ? '<span class="badge badge-red">已折叠</span>' : '',
    ].join('');
    const rawItems = [
      ['_id', c._id], ['bookId', c.bookId], ['createrId', c.createrId], ['createdAt', c.createdAt], ['updatedAt', c.updateAt],
      ['score', c.score], ['praiseCount', c.praiseCount], ['replyCount', c.replyCount], ['essence', c.essence],
      ['inReview', c.inReview], ['jurisdiction', c.jurisdiction], ['shielded', c.shielded], ['tags', c.tags === '' || c.tags == null ? '（空）' : c.tags],
      ['voting', c.voting], ['collected', c.collected], ['replyable', c.replyable], ['正文字符数', text.length],
    ].map(([k, v]) => `<div class="raw-item"><b>${esc(k)}</b>${esc(v === null || v === undefined || v === '' ? '—' : v)}</div>`).join('');
    const renderedContent = text ? highlightText(text, opts.highlight) : '（原文为空）';
    return `<article class="comment-card" data-comment-id="${esc(cid)}" data-book-title="${esc(c.bookTitle || opts.bookTitle || '')}" data-user-name="${esc(name)}" data-score="${score}">
      <div class="comment-head">
        <a href="#/user/${uid}" aria-label="查看读者 ${esc(name)} 的主页">${avatarHtml(name)}</a>
        <div class="comment-who">
          <a class="comment-user" href="#/user/${uid}">${esc(name)}</a>
          <div class="comment-sub">${bookLink}<span title="北京时间">${esc(date)}</span></div>
        </div>
        <div class="comment-flags">
          ${flags}
          <span class="score-badge sc${score}" title="评论打分（0–5）">${score} 分</span>
        </div>
      </div>
      <div class="comment-content${maybeLong ? ' is-clamped' : ''}" data-char-len="${text.length}">${renderedContent}</div>
      ${maybeLong ? `<button type="button" class="comment-expand" data-action="expand-comment" aria-expanded="false">展开全文（共 ${fmtInt(text.length)} 字）</button>` : ''}
      <div class="comment-foot">
        <div class="comment-stats">
          <span class="comment-stat" title="点赞数"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 11v9H4v-9zM7 11l4-7c1.4 0 2.2.9 2 2.3L12.5 9H18a2 2 0 0 1 2 2.3l-1.2 6A2 2 0 0 1 16.8 19H7"/></svg>获赞 <b>${fmtInt(c.praiseCount)}</b></span>
          <span class="comment-stat" title="回复数"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 5h16v10H11l-4 4v-4H4z"/></svg>回复 <b>${fmtInt(c.replyCount)}</b></span>
          <span class="comment-stat">书评编号 <b class="mono">${esc(cid.slice(0, 8))}…</b></span>
        </div>
        <div class="comment-tools">
          <button type="button" class="comment-tool-btn${saved ? ' is-saved' : ''}" data-action="toggle-shelf" data-type="comments" data-id="${esc(cid)}" aria-pressed="${saved}">${iconBookmark()}<span>${saved ? '已收藏' : '收藏'}</span></button>
          <button type="button" class="comment-tool-btn" data-action="copy-comment" title="复制书评正文">${iconCopy()}<span>复制</span></button>
          <details class="comment-raw"><summary>全部字段</summary><div class="raw-grid">${rawItems}</div></details>
        </div>
      </div>
    </article>`;
  }
  function commentListHtml(items, opts = {}) {
    if (!items || !items.length) return '';
    return `<div class="comment-list">${items.map((c) => commentCard(c, opts)).join('')}</div>`;
  }
  function syncCommentClamps() {
    requestAnimationFrame(() => {
      $$('.comment-card').forEach((card) => {
        const body = $('.comment-content', card);
        if (!body) return;
        const btn = $('.comment-expand', card);
        if (body.classList.contains('is-clamped')) {
          const overflowing = body.scrollHeight > body.clientHeight + 3;
          if (!overflowing) {
            body.classList.remove('is-clamped');
            if (btn) btn.remove();
          }
        }
      });
    });
  }
  function miniDist(stats) {
    if (!stats) return '';
    const counts = [0, 1, 2, 3, 4, 5].map((i) => Number(stats['c' + i]) || 0);
    return `<span class="mini-dist" title="${[0, 1, 2, 3, 4, 5].map((i) => i + '分 ' + fmtInt(counts[i])).join(' · ')}">${counts.map((c, i) => `<i class="s${i}" style="flex:${c}"></i>`).join('')}</span>`;
  }
  function distBars(stats) {
    const counts = [0, 1, 2, 3, 4, 5].map((i) => Number(stats && stats['c' + i]) || 0);
    const max = Math.max(1, ...counts);
    const total = counts.reduce((a, b) => a + b, 0);
    return counts.map((c, i) => `<div class="dist-row">
      <span class="dist-label">${i} 分</span>
      <div class="dist-track"><div class="dist-fill s${i}" style="width:${(c / max * 100).toFixed(2)}%"></div></div>
      <span class="dist-count"><b>${fmtInt(c)}</b>${total ? ` <small>${(c / total * 100).toFixed(1)}%</small>` : ''}</span>
    </div>`).join('');
  }
  function yearBarsHtml(yearly) {
    if (!yearly || !yearly.length) return '<div class="empty-hint">暂无年度数据。</div>';
    const maxYear = Math.max(1, ...yearly.map((y) => Number(y.count) || 0));
    return `<div class="year-bars">${yearly.map((y) => {
      const avgNote = y.avg_score != null ? ` · 均分 ${Number(y.avg_score).toFixed(2)}` : '';
      return `<div class="year-bar" title="${esc(y.year)} 年 · ${fmtInt(y.count)} 条书评${avgNote}"><span class="yb-count">${fmtInt(y.count)}</span><div class="yb-fill" style="height:${Math.max(3, Math.round((Number(y.count) / maxYear) * 76))}px"></div><span class="yb-label">${esc(String(y.year).slice(2))}</span></div>`;
    }).join('')}</div>`;
  }

  // ------------------------------------------------------------------ 首页
  function yearChartSvg(rows) {
    const w = 680, h = 242, pad = { l: 46, r: 14, t: 24, b: 38 };
    const iw = w - pad.l - pad.r, ih = h - pad.t - pad.b;
    const max = Math.max(1, ...rows.map((r) => Number(r.count) || 0));
    const step = max > 200000 ? 50000 : max > 100000 ? 25000 : 10000;
    const yMax = Math.ceil(max / step) * step;
    const compact = (n) => n >= 10000 ? (n % 10000 === 0 ? (n / 10000) + '万' : (n / 10000).toFixed(1) + '万') : String(n);
    const grid = [0, 0.25, 0.5, 0.75, 1].map((f) => {
      const y = pad.t + ih - f * ih;
      return `<line x1="${pad.l}" y1="${y}" x2="${w - pad.r}" y2="${y}" stroke-width="1" ${f === 0 ? '' : 'stroke-dasharray="3 5"'} opacity="${f === 0 ? '.9' : '.55'}"/>
        <text x="${pad.l - 8}" y="${y + 3.5}" font-size="10" text-anchor="end">${compact(Math.round(yMax * f))}</text>`;
    }).join('');
    const slot = iw / rows.length;
    const bw = Math.min(26, slot * 0.58);
    const bars = rows.map((r, i) => {
      const count = Number(r.count) || 0;
      const bh = Math.max(1.5, count / yMax * ih);
      const x = pad.l + slot * i + (slot - bw) / 2;
      const y = pad.t + ih - bh;
      const partial = String(r.year) === '2024';
      return `<g>
        <rect x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="${bw.toFixed(1)}" height="${bh.toFixed(1)}" rx="3" fill="${partial ? 'url(#barGradAmber)' : 'url(#barGrad)'}" opacity="${partial ? '.95' : '.9'}"><title>${esc(String(r.year))} 年 · ${fmtInt(count)} 条书评${partial ? '（截至 7 月，非完整年度）' : ''}</title></rect>
        <text x="${(pad.l + slot * i + slot / 2).toFixed(1)}" y="${h - 16}" font-size="9.5" text-anchor="middle">${esc(String(r.year))}</text>
      </g>`;
    }).join('');
    return `<svg class="year-chart" viewBox="0 0 ${w} ${h}" role="img" aria-label="2011 年至 2024 年各年书评数量柱状图">
      <defs>
        <linearGradient id="barGrad" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="#527f6a"/><stop offset="100%" stop-color="#24503f"/></linearGradient>
        <linearGradient id="barGradAmber" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="#d69368"/><stop offset="100%" stop-color="#b65a31"/></linearGradient>
      </defs>
      ${grid}${bars}
    </svg>`;
  }
  function barList(items, nameKey, valueKey, fmt, tone = '') {
    const max = Math.max(1, ...items.map((x) => Number(x[valueKey]) || 0));
    return items.map((it) => {
      const v = Number(it[valueKey]) || 0;
      return `<div class="bar-row"><span class="bar-name" title="${esc(it[nameKey])}">${esc(it[nameKey])}</span><div class="bar-track"><div class="bar-fill ${tone}" style="width:${(v / max * 100).toFixed(2)}%"></div></div><span class="bar-val">${fmt(v, it)}</span></div>`;
    }).join('');
  }
  function wanderInnerHtml(data) {
    if (!data || !data.bundle) {
      return '<div class="loading-inline"><div class="spinner small"></div><span>正在从书架抽取一册档案…</span></div>';
    }
    const b = data.bundle.book;
    const st = data.bundle.stats || {};
    const tags = data.bundle.tags_list || [];
    const tc = data.top_comment;
    const bid = Number(b.bookId);
    const quoteText = tc && tc.content ? (tc.content.length > 180 ? tc.content.slice(0, 180) + '…' : tc.content) : '';
    return `<div class="wander-body">
      <a href="#/book/${bid}" aria-label="打开《${esc(b.title || '无书名')}》">${coverHtml(b)}</a>
      <div>
        <a class="wander-title" href="#/book/${bid}">《${esc(b.title || '无书名')}》</a>
        <div class="wander-meta">
          <span>${esc(b.author || '佚名')}</span>
          ${Number(b.score) > 0 ? `<span class="badge badge-amber">站点 ${Number(b.score).toFixed(1)} 分</span>` : ''}
          <span class="badge badge-green">书评均分 ${fmtAvg5(st.avg_comment_score)} / 5</span>
          <span>${fmtInt(st.comment_count)} 条书评 · 池内 ${fmtInt(data.pool_size)} 部候选</span>
        </div>
        <div class="detail-tags" style="margin:6px 0 10px">${tagsInline(tags, 6, true)}</div>
        ${quoteText ? `<div class="wander-quote">「${esc(quoteText)}」<div class="wander-quote-meta"><span>—— ${esc(tc.userName || ('读者 #' + tc.createrId))}</span><span class="score-badge sc${Math.max(0, Math.min(5, Number(tc.score) || 0))}">${Number(tc.score) || 0} 分</span><span>获赞 ${fmtInt(tc.praiseCount)}</span></div></div>` : ''}
        <div class="wander-actions">
          <a class="btn btn-sm btn-primary" href="#/book/${bid}">翻开作品档案 →</a>
          ${shelfButton('books', bid)}
          ${compareButton('books', bid)}
          <button type="button" class="btn btn-sm btn-outline" data-action="wander-next">换一本</button>
        </div>
      </div>
    </div>`;
  }
  async function loadWander(mode = state.wanderMode) {
    state.wanderMode = mode;
    state.wanderLoading = true;
    const box = $('#wander-slot');
    if (box) box.innerHTML = '<div class="loading-inline"><div class="spinner small"></div><span>正在随机抽书…</span></div>';
    $$('[data-action="wander-mode"]').forEach((btn) => {
      btn.classList.toggle('active', btn.dataset.mode === mode);
    });
    try {
      const data = await api('/random', { mode });
      state.wanderData = data;
      state.wanderLoading = false;
      const target = $('#wander-slot');
      if (target && state.route.name === 'home') target.innerHTML = wanderInnerHtml(data);
    } catch (err) {
      state.wanderLoading = false;
      const target = $('#wander-slot');
      if (target && state.route.name === 'home') target.innerHTML = `<div class="empty-hint">${esc(err.message || '随机抽取失败')}</div>`;
    }
  }
  function renderHome(token) {
    if (token !== state.seq) return;
    const m = state.meta, s = m.summary, charts = m.charts, top = m.top;
    const scoreRows = charts.book_score_distribution;
    const commentsScore = charts.comment_score_distribution;
    const allC = commentsScore.reduce((a, x) => a + Number(x.count || 0), 0) || 1;
    const goodShare = commentsScore.filter((x) => Number(x.score) >= 4).reduce((a, x) => a + Number(x.count || 0), 0) / allC;
    const topBooks = top.books.slice(0, 8).map((b, i) => `<a class="rank-row" href="#/book/${Number(b.bookId)}">
      <span class="rank-num">${i + 1}</span>
      <div class="rank-main"><div class="rank-title">《${esc(b.title)}》</div><div class="rank-sub">${esc(b.author || '佚名')} · ${b.score > 0 ? `评分 ${Number(b.score).toFixed(1)}` : '暂无评分'}</div></div>
      <div class="rank-val">${fmtInt(b.comment_count)}<small>条书评</small></div>
    </a>`).join('');
    const topReaders = top.readers.slice(0, 8).map((u, i) => `<a class="rank-row" href="#/user/${Number(u.id)}">
      <span class="rank-num">${i + 1}</span>
      <div class="rank-main"><div class="rank-title">${esc(u.userName || '匿名读者')}</div><div class="rank-sub">均分 ${fmtAvg5(u.avg_comment_score)} / 5 · 获赞 ${fmtInt(u.praise_received)}</div></div>
      <div class="rank-val">${fmtInt(u.comment_count)}<small>条书评</small></div>
    </a>`).join('');
    const topTags = top.tags.slice(0, 18).map((t) => `<a href="${hrefFor('books', { tag: t.tag })}"><strong>${esc(t.tag)}</strong><small>${fmtInt(t.book_count)} 部</small></a>`).join('');
    const topAuthors = top.authors.slice(0, 6).map((a, i) => `<a class="rank-row" href="${hrefFor('books', { author_exact: a.author })}">
      <span class="rank-num">${i + 1}</span>
      <div class="rank-main"><div class="rank-title">${esc(a.author)}</div><div class="rank-sub">${fmtInt(a.book_count)} 部作品${a.avg_score ? ` · 均分 ${Number(a.avg_score).toFixed(1)}` : ''}</div></div>
      <div class="rank-val">${fmtInt(a.total_comments)}<small>条书评</small></div>
    </a>`).join('');
    const wanderModes = [
      ['classic', '经典佳作'],
      ['gem', '冷门遗珠'],
      ['controversial', '争议之作'],
      ['any', '随缘一册'],
    ].map(([k, label]) => `<button type="button" class="chip${state.wanderMode === k ? ' active' : ''}" data-action="wander-mode" data-mode="${k}">${label}</button>`).join('');

    view.innerHTML = `
      <section class="hero">
        <div class="hero-copy">
          <div class="eyebrow">本地离线档案馆 · YOUSHU ARCHIVE</div>
          <h1><span class="hero-line">把 174 万条读者意见，</span><br><em>摊开来读。</em></h1>
          <p>这里收着优书网 2011 年至 2024 年 7 月的公开书评存档：${fmtInt(s.total_books)} 部作品的书目、${fmtInt(s.total_comments)} 条读者书评、${fmtInt(s.total_users)} 位读者。离线可查，按书名、作者、多标签交叉、读者与评分慢慢翻看、细细对照。</p>
          <div class="hero-actions">
            <a class="btn btn-amber" href="#/books?sort=score&amp;order=desc&amp;rated_only=1">从高分作品开始 <span aria-hidden="true">→</span></a>
            <a class="btn btn-outline" href="#/comments">翻阅书评长河</a>
            <a class="btn btn-outline" href="#/shelf">我的书架</a>
            <a class="btn btn-ghost" href="#/compare">打开对比台</a>
          </div>
        </div>
        <div class="hero-side" aria-hidden="true">
          <div class="book-object"><strong>书海遗珠</strong><small>VOL. 01</small></div>
          <div class="book-object"><strong>优书遗存</strong><small>ARCHIVE</small></div>
          <div class="book-object"><strong>读者之声</strong><small>2011—2024</small></div>
        </div>
      </section>

      <section class="stat-strip" aria-label="馆藏统计">
        <div class="panel stat-card"><div class="stat-label"><span></span>收录作品</div><div class="stat-value">${fmtInt(s.total_books)}<span class="stat-unit">部</span></div><div class="stat-sub">有站点评分 ${fmtInt(s.rated_books)} 部 · 作者 ${fmtInt(s.total_authors)} 位</div></div>
        <div class="panel stat-card"><div class="stat-label"><span></span>读者书评</div><div class="stat-value">${fmtInt(s.total_comments)}<span class="stat-unit">条</span></div><div class="stat-sub">${fmtInt(s.commented_books)} 部作品被评论过 · 含长短评</div></div>
        <div class="panel stat-card"><div class="stat-label"><span></span>活跃读者</div><div class="stat-value">${fmtInt(s.total_users)}<span class="stat-unit">位</span></div><div class="stat-sub">评论累计获赞 ${fmtInt(s.total_comment_praise)} 次</div></div>
        <div class="panel stat-card"><div class="stat-label"><span></span>题材标签</div><div class="stat-value">${fmtInt(s.total_tags)}<span class="stat-unit">个</span></div><div class="stat-sub">作品与标签关联 ${fmtInt(s.book_tag_links)} 次</div></div>
      </section>

      <section class="panel wander-panel" aria-label="档案漫游">
        <div class="panel-head">
          <div><h2>档案漫游 · 手气不错</h2><div class="sub">按口碑维度随机抽出一册旧档与代表高赞书评</div></div>
          <div class="wander-modes">${wanderModes}</div>
        </div>
        <div class="panel-body" id="wander-slot">${wanderInnerHtml(state.wanderData)}</div>
      </section>

      <div class="home-grid">
        <section class="panel chart-box">
          <div class="panel-head"><div><h2>历年书评数量</h2><div class="sub">2011 — 2024.07 · 鼠标悬停柱体查看数值</div></div><span class="badge badge-pine">时间趋势</span></div>
          <div class="panel-body">${yearChartSvg(charts.comments_by_year)}<div class="chart-legend"><span><i class="legend-dot pine"></i>完整年度</span><span><i class="legend-dot" style="background:#c56b3e"></i>2024 年（截至 7 月 19 日）</span></div></div>
        </section>
        <section class="panel chart-box">
          <div class="panel-head"><div><h2>书库评分分布</h2><div class="sub">站点评分（10 分制）· 仅 ${fmtInt(s.rated_books)} 部作品有评分</div></div><span class="badge">作品数</span></div>
          <div class="panel-body"><div class="bar-list">${barList(scoreRows, 'label', 'count', (v) => fmtInt(v) + ' 部')}</div>
            <div class="insight-note">${fmtInt(Number(s.total_books) - Number(s.rated_books))} 部作品暂无站点评分，有评分的作品仅占 ${ppm(Number(s.rated_books), Number(s.total_books))}。想了解口碑，书评均分往往更直观。</div>
          </div>
        </section>
      </div>

      <div class="home-grid-3">
        <section class="panel">
          <div class="panel-head"><h2>被讨论最多的作品</h2><a class="link small" href="#/books?sort=comments&amp;order=desc">全部 →</a></div>
          <div class="panel-body home-list">${topBooks}</div>
        </section>
        <section class="panel">
          <div class="panel-head"><h2>最高产的读者</h2><a class="link small" href="#/users?sort=comments">全部 →</a></div>
          <div class="panel-body home-list">${topReaders}</div>
        </section>
        <section class="panel">
          <div class="panel-head"><div><h2>热门标签</h2><div class="sub">按关联作品数量</div></div><a class="link small" href="#/tags">标签索引 →</a></div>
          <div class="panel-body">
            <div class="tag-cloud">${topTags}</div>
            <div class="section-title-row" style="margin-top:20px;margin-bottom:6px"><h3 style="font-size:17px">高评论作者</h3><a class="link small" href="#/authors?sort=comments">作者索引 →</a></div>
            <div class="home-list">${topAuthors}</div>
          </div>
        </section>
      </div>

      <div class="home-grid">
        <section class="panel">
          <div class="panel-head"><div><h2>从哪里开始读</h2><div class="sub">四个常用入口</div></div></div>
          <div class="panel-body">
            <div class="quick-links">
              <a class="quick-link" href="#/books?sort=avg_comment&amp;order=desc&amp;comments_min=50"><span class="qicon"><svg viewBox="0 0 24 24"><path d="M12 4l2.5 5.1 5.6.8-4.1 4 1 5.6-5-2.6-5 2.6 1-5.6-4.1-4 5.6-.8z"/></svg></span><span><strong>口碑之作</strong><small>读者书评均分靠前</small></span></a>
              <a class="quick-link" href="#/comments?praise_min=50&amp;len_min=300&amp;sort=praise"><span class="qicon"><svg viewBox="0 0 24 24"><path d="M5 5h14v10H11l-4 4v-4H5zM8 9h8M8 12h5"/></svg></span><span><strong>高赞长评</strong><small>获赞 50+ 的深度书评</small></span></a>
              <a class="quick-link" href="#/users?sort=comments"><span class="qicon"><svg viewBox="0 0 24 24"><circle cx="12" cy="8" r="3.5"/><path d="M5 20c.6-3.6 3.2-5.5 7-5.5s6.4 1.9 7 5.5"/></svg></span><span><strong>高活跃读者</strong><small>谁在认真写书评</small></span></a>
              <a class="quick-link" href="#/books?sort=comments&amp;order=desc"><span class="qicon"><svg viewBox="0 0 24 24"><path d="M4 5.5h16v11H11l-4.5 3.5v-3.5H4zM8 9.5h8M8 12.5h5"/></svg></span><span><strong>讨论热度榜</strong><small>书评数量最多的作品</small></span></a>
            </div>
            <div class="insight-note" style="margin-top:16px">档案说明：所有文字数据来自公开存档，快照截止 2024-07-19。评分分两套：作品“站点评分”为 10 分制，书评打分与书评均分为 5 分制；按 <kbd class="mono">/</kbd> 随时全局联想检索。</div>
          </div>
        </section>
        <section class="panel chart-box">
          <div class="panel-head"><div><h2>读者打分分布</h2><div class="sub">逐条书评的 0–5 分 · 共 ${fmtInt(s.total_comments)} 条（含未打分）</div></div><span class="badge badge-amber">4–5 分占 ${fmtPct(goodShare)}</span></div>
          <div class="panel-body"><div class="bar-list">${barList(commentsScore.map((x) => ({ label: x.score + ' 分', count: x.count })), 'label', 'count', (v) => fmtInt(v) + ' 条', 'gold')}</div>
            <div class="chart-legend"><span><i class="legend-dot gold"></i>好评率口径与作品/读者档案一致（4–5 分占全部书评）</span></div>
          </div>
        </section>
      </div>`;

    if (!state.wanderData && !state.wanderLoading) loadWander(state.wanderMode);
  }

  // ------------------------------------------------------------------ 书库
  function bookCard(b) {
    const id = Number(b.bookId);
    const tags = b.tags_list || splitTags(b.tags);
    const st = statusInfo(b.status);
    return `<article class="book-card">
      <a class="book-card-link" href="#/book/${id}" aria-label="查看《${esc(b.title || '无书名')}》">
        ${coverHtml(b)}
        <div class="book-card-body">
          <h3 class="book-card-title">${esc(b.title || '（无书名）')}</h3>
          <div class="book-card-author">${esc(b.author || '佚名')}</div>
          <div class="book-card-metrics">${scoreHtml(b.score)}<span class="metric-pill">书评 <b>${fmtInt(b.comment_count)}</b></span>${Number(b.scorerCount) > 0 ? `<span class="metric-pill"><b>${fmtInt(b.scorerCount)}</b> 人评分</span>` : ''}</div>
          <div class="book-card-tags">${tagsInline(tags, 3, false)}</div>
        </div>
      </a>
      <div class="book-card-foot"><span class="status-text"><i class="status-dot ${st.cls}"></i>${st.label}</span><div class="card-foot-btns">${shelfButton('books', id, true)}${compareButton('books', id)}</div></div>
    </article>`;
  }
  function bookRow(b) {
    const id = Number(b.bookId);
    const tags = b.tags_list || splitTags(b.tags);
    const st = statusInfo(b.status);
    return `<article class="book-row">
      <a href="#/book/${id}" aria-label="查看《${esc(b.title || '无书名')}》">${coverHtml(b)}</a>
      <div class="book-row-main">
        <a class="book-row-title" href="#/book/${id}">${esc(b.title || '（无书名）')}</a>
        <div class="book-row-sub"><span>${esc(b.author || '佚名')}</span>${tagsInline(tags, 3, true)}<span class="status-text"><i class="status-dot ${st.cls}"></i>${st.label}</span></div>
      </div>
      <div class="cell-value score${Number(b.score) > 0 ? '' : ' empty'} cell-score">${Number(b.score) > 0 ? Number(b.score).toFixed(1) : '暂无评分'}<small>${Number(b.scorerCount) > 0 ? fmtInt(b.scorerCount) + ' 人评' : '站点评分'}</small></div>
      <div class="cell-value cell-opt">${fmtInt(b.comment_count)}<small>书评</small></div>
      <div class="cell-value cell-opt">${fmtInt(b.scorerCount)}<small>评分人数</small></div>
      <div class="cell-value cell-opt">${fmtWords(b.countWord)}<small>篇幅</small></div>
      <div class="row-action">${shelfButton('books', id, true)}${compareButton('books', id)}</div>
    </article>`;
  }
  async function renderBooks(token, params) {
    const payload = { ...params };
    const data = await api('/books', payload);
    if (token !== state.seq) return;
    const ps = Number(data.page_size) || 24;
    const sortKey = params.sort ? `${params.sort}|${params.order || (params.sort === 'title' ? 'asc' : 'desc')}` : 'score|desc';
    const advKeys = ['title', 'score_min', 'score_max', 'scorers_min', 'scorers_max', 'words_min', 'words_max', 'comments_min', 'comments_max', 'avg_min', 'avg_max'];
    const hasAdv = advKeys.some((k) => params[k] !== undefined && params[k] !== '');
    const selectedTags = activeTagList(params);
    const html = [];

    html.push(`<div class="page-head">
      <div><div class="eyebrow">COLLECTION · 馆藏书库</div><h1>书库</h1><p>${fmtInt(state.meta.summary.total_books)} 部作品的书目与口碑档案。支持书名、作者、多标签交叉（逗号分隔，最多 5 个）、评分、书评数与字数检索。</p></div>
      <div class="page-head-side"><span class="badge badge-pine">共 ${fmtInt(data.total)} 部命中</span><a class="btn btn-sm btn-outline" href="#/compare">去对比台 <span aria-hidden="true">→</span></a></div>
    </div>`);

    const tagInputVal = selectedTags.join(',');
    html.push(`<form class="panel filter-card" data-form="books" autocomplete="off">
      <div class="filter-main">
        <div class="field span-4"><label for="bk-q">关键词</label><input class="input" id="bk-q" type="search" name="q" maxlength="80" value="${esc(params.q || '')}" placeholder="书名、作者或标签中含…"></div>
        <div class="field span-2"><label for="bk-author">作者</label><input class="input" id="bk-author" type="search" name="author" maxlength="60" value="${esc(params.author || '')}" placeholder="作者名包含…"></div>
        <div class="field span-2"><label for="bk-tag">标签（可逗号叠加）</label><input class="input" id="bk-tag" type="search" name="tag_input" list="all-tags" maxlength="80" value="${esc(tagInputVal)}" placeholder="如：玄幻,群像"><datalist id="all-tags">${state.allTags.map((t) => `<option value="${esc(t)}"></option>`).join('')}</datalist></div>
        <div class="field span-2"><label for="bk-status">连载状态</label><select class="select" id="bk-status" name="status">${selectOptions([['', '不限状态'], ['0', '连载中'], ['1', '已完结'], ['2', '断更 / 其他']], params.status ?? '')}</select></div>
        <div class="field span-2"><label for="bk-sort">排序方式</label><select class="select" id="bk-sort" name="sortkey">${selectOptions([['score|desc', '站点评分 高→低'], ['scorers|desc', '评分人数 多→少'], ['comments|desc', '书评数量 多→少'], ['avg_comment|desc', '书评均分 高→低'], ['positive|desc', '书评好评率 高→低'], ['words|desc', '篇幅 长→短'], ['updated|desc', '最近更新'], ['title|asc', '书名 A→Z'], ['scorers|asc', '评分人数 少→多'], ['comments|asc', '书评数量 少→多']], sortKey)}</select></div>
        <details class="filter-more"${hasAdv ? ' open' : ''}>
          <summary>更多筛选条件</summary>
          <div class="filter-more-grid">
            <div class="field span-2"><label for="bk-title">书名包含</label><input class="input" id="bk-title" type="search" name="title" maxlength="60" value="${esc(params.title || '')}" placeholder="精确匹配书名用词"></div>
            <div class="field span-2"><label>站点评分</label><div class="range-row"><input class="input" type="number" name="score_min" min="0" max="10" step="0.1" value="${esc(params.score_min || '')}" placeholder="下限" aria-label="最低站点评分"><span>—</span><input class="input" type="number" name="score_max" min="0" max="10" step="0.1" value="${esc(params.score_max || '')}" placeholder="上限" aria-label="最高站点评分"></div></div>
            <div class="field span-2"><label>评分人数</label><div class="range-row"><input class="input" type="number" name="scorers_min" min="0" value="${esc(params.scorers_min || '')}" placeholder="最少" aria-label="最少评分人数"><span>—</span><input class="input" type="number" name="scorers_max" min="0" value="${esc(params.scorers_max || '')}" placeholder="最多" aria-label="最多评分人数"></div></div>
            <div class="field span-2"><label>书评数量</label><div class="range-row"><input class="input" type="number" name="comments_min" min="0" value="${esc(params.comments_min || '')}" placeholder="最少" aria-label="最少书评数"><span>—</span><input class="input" type="number" name="comments_max" min="0" value="${esc(params.comments_max || '')}" placeholder="最多" aria-label="最多书评数"></div></div>
            <div class="field span-2"><label>篇幅（万字）</label><div class="range-row"><input class="input" type="number" name="ui_words_min" min="0" step="0.1" value="${params.words_min ? esc(Number(params.words_min) / 10000) : ''}" placeholder="最少" aria-label="最少字数（万字）"><span>—</span><input class="input" type="number" name="ui_words_max" min="0" step="0.1" value="${params.words_max ? esc(Number(params.words_max) / 10000) : ''}" placeholder="最多" aria-label="最多字数（万字）"></div></div>
            <div class="field span-2"><label>书评均分（5 分制）</label><div class="range-row"><input class="input" type="number" name="avg_min" min="0" max="5" step="0.1" value="${esc(params.avg_min || '')}" placeholder="下限" aria-label="最低书评均分"><span>—</span><input class="input" type="number" name="avg_max" min="0" max="5" step="0.1" value="${esc(params.avg_max || '')}" placeholder="上限" aria-label="最高书评均分"></div></div>
          </div>
        </details>
        <div class="filter-actions">
          <label class="small muted" style="display:inline-flex;align-items:center;gap:6px;cursor:pointer"><input type="checkbox" name="rated_only" value="1"${params.rated_only === '1' ? ' checked' : ''}> 只看已有站点评分</label>
          ${params.page_size ? `<input type="hidden" name="page_size" value="${esc(params.page_size)}">` : ''}
          <span class="grow"></span>
          <button type="submit" class="btn btn-primary">应用筛选</button>
          <a class="btn btn-ghost" href="#/books">清空重置</a>
        </div>
      </div>
      <div class="quick-tags"><span class="label">热门标签（可多选叠加）</span>${state.meta.top.tags.slice(0, 12).map((t) => {
        const has = selectedTags.includes(t.tag);
        const nextList = has ? selectedTags.filter((x) => x !== t.tag) : [...selectedTags, t.tag].slice(0, 5);
        const nextP = { ...params, tag: null, tags: null, page: null };
        if (nextList.length === 1) nextP.tag = nextList[0];
        else if (nextList.length > 1) nextP.tags = nextList.join(',');
        return `<a class="tag-pill${has ? ' active' : ''}" href="${hrefFor('books', nextP)}">${has ? '✓ ' : ''}${esc(t.tag)}</a>`;
      }).join('')}</div>
    </form>`);

    html.push(`<div class="toolbar">
      <div class="toolbar-info"><span class="result-count">共 <b>${fmtInt(data.total)}</b> 部作品</span><span class="hint">第 ${fmtInt(data.page)} / ${fmtInt(data.pages)} 页${params.rated_only === '1' ? ' · 只看有评分' : ''}</span></div>
      <div class="toolbar-actions">
        ${pageSizeChips(params, 'books', [], [24, 48, 96], ps)}
        <div class="view-toggle" role="group" aria-label="切换显示方式">
          <button type="button" class="${state.bookView === 'cards' ? 'active' : ''}" data-action="book-view" data-view="cards" aria-pressed="${state.bookView === 'cards'}" title="封面卡片"><svg viewBox="0 0 24 24"><rect x="4" y="4" width="6.5" height="7"/><rect x="13.5" y="4" width="6.5" height="7"/><rect x="4" y="13" width="6.5" height="7"/><rect x="13.5" y="13" width="6.5" height="7"/></svg>卡片</button>
          <button type="button" class="${state.bookView === 'list' ? 'active' : ''}" data-action="book-view" data-view="list" aria-pressed="${state.bookView === 'list'}" title="资料列表"><svg viewBox="0 0 24 24"><path d="M5 6h14M5 12h14M5 18h14M3 6h.01M3 12h.01M3 18h.01"/></svg>列表</button>
        </div>
      </div>
    </div>`);
    html.push(pillsHtml(params, [], 'books'));
    if (!data.items.length) {
      html.push(emptyHtml('没有符合条件的作品', '换一个关键词、放宽数值范围，或移除部分叠加标签再看看。', `<a class="btn btn-primary" href="#/books">清空全部筛选</a>`));
    } else if (state.bookView === 'list') {
      html.push(`<div class="book-list"><div class="book-list-head" aria-hidden="true"><span></span><span>作品 / 作者 / 标签</span><span>站点评分</span><span>书评</span><span>评分人数</span><span>篇幅</span><span>操作</span></div>${data.items.map(bookRow).join('')}</div>`);
      html.push(pager(data, payload, [], 'page'));
    } else {
      html.push(`<div class="book-grid">${data.items.map(bookCard).join('')}</div>`);
      html.push(pager(data, payload, [], 'page'));
    }
    view.innerHTML = html.join('');
  }

  // ------------------------------------------------------------------ 作品详情
  async function renderBook(token, id, params) {
    const cSortAllowed = ['newest', 'oldest', 'score_desc', 'score_asc', 'praise', 'replies'];
    const csort = cSortAllowed.includes(params.csort) ? params.csort : 'newest';
    const cscore = /^[0-5]$/.test(params.cscore || '') ? params.cscore : '';
    const cq = (params.cq || '').trim();
    const cpage = Math.max(1, parseInt(params.cpage, 10) || 1);
    const commentPayload = { page: cpage, page_size: 12, sort: csort, score: cscore || undefined, q: cq || undefined };
    const [bundle, comments] = await Promise.all([
      api(`/books/${id}`),
      api(`/books/${id}/comments`, commentPayload),
    ]);
    if (token !== state.seq) return;
    const b = bundle.book, st = bundle.stats || {}, ast = bundle.author_stats || null;
    const tags = bundle.tags_list || splitTags(b.tags);
    const idNum = Number(b.bookId);
    recordHistory(idNum);
    const score = Number(b.score) || 0;
    const total = st.comment_count != null ? Number(st.comment_count) : Number(comments.total) || 0;
    const goodRate = st.positive_rate != null ? fmtPct(st.positive_rate) : EMPTY;
    const cmtCparams = { csort: csort !== 'newest' ? csort : null, cscore: cscore || null, cq: cq || null };
    const cpageBase = { ...cmtCparams };
    const authorWorks = (bundle.author_works || []).map((w) => `<a class="mini-work" href="#/book/${Number(w.bookId)}"><span class="mw-title">《${esc(w.title || '无书名')}》</span><span class="mw-score${Number(w.score) > 0 ? '' : ' empty'}">${Number(w.score) > 0 ? Number(w.score).toFixed(1) : '暂无'}</span></a>`).join('');
    const related = (bundle.related || []).map((w) => `<a class="mini-book" href="#/book/${Number(w.bookId)}">
      ${coverHtml(w)}
      <div class="mini-book-main"><div class="mini-book-title">《${esc(w.title || '无书名')}》</div><div class="mini-book-sub"><span>${esc(w.author || '佚名')}</span>${Number(w.score) > 0 ? `<b>${Number(w.score).toFixed(1)}</b>` : '<span>暂无评分</span>'}<span>${fmtInt(w.comment_count)} 评</span></div></div>
    </a>`).join('');
    const authorBlock = (b.author && String(b.author).trim())
      ? (ast ? `<div class="author-mini">${avatarHtml(b.author, 'avatar-44 alt')}<div><strong>${esc(b.author)}</strong><small>${fmtInt(ast.book_count)} 部作品 · ${fmtInt(ast.rated_count)} 部有评分 · 均分 ${ast.avg_score != null ? Number(ast.avg_score).toFixed(2) : EMPTY}</small></div></div>
          <div class="small muted" style="margin-bottom:7px">累计评分人数 ${fmtInt(ast.total_scorers)} · 累计书评 ${fmtInt(ast.total_comments)}</div>
          ${authorWorks ? `<div class="mini-works">${authorWorks}</div>` : '<div class="empty-hint">作者档期内没有其他作品记录。</div>'}
          <div style="margin-top:11px"><a class="link small" href="${hrefFor('books', { author_exact: b.author })}">查看这位作者的全部作品 →</a></div>`
        : `<div class="author-mini">${avatarHtml(b.author, 'avatar-44 alt')}<div><strong>${esc(b.author)}</strong><small>作者统计档案暂缺</small></div></div><div style="margin-top:10px"><a class="link small" href="${hrefFor('books', { author_exact: b.author })}">查看这位作者的全部作品 →</a></div>`)
      : '<div class="empty-hint">原始档案中这部作品没有记录作者。</div>';

    const cScoreChips = `<div class="chip-group"><a class="chip${cscore === '' ? ' active' : ''}" href="${hrefFor('book', { ...cmtCparams, cscore: null }, [id])}">全部评分</a>${[5, 4, 3, 2, 1, 0].map((s) => `<a class="chip${cscore === String(s) ? ' active' : ''}" href="${hrefFor('book', { ...cmtCparams, cscore: String(s) }, [id])}">${s} 分</a>`).join('')}</div>`;
    const cSortForm = `<form class="comment-controls inline" data-form="book-comments" data-book-id="${idNum}" autocomplete="off">
      <input type="hidden" name="cscore" value="${esc(cscore)}">
      <input class="input" type="search" name="cq" maxlength="80" value="${esc(cq)}" placeholder="搜索本书书评…" aria-label="搜索本书书评" style="flex:1 1 170px;max-width:280px">
      <select class="select" name="csort" aria-label="书评排序" style="width:auto">${selectOptions([['newest', '最新发布'], ['oldest', '最早发布'], ['score_desc', '打分 高→低'], ['score_asc', '打分 低→高'], ['praise', '获赞最多'], ['replies', '回复最多']], csort)}</select>
      <button type="submit" class="btn btn-sm btn-primary">筛选书评</button>
    </form>`;

    const yearlySection = (bundle.yearly && bundle.yearly.length >= 2)
      ? `<div style="height:1px;background:var(--line-soft);margin:18px 0 14px"></div>
         <div class="section-title-row" style="margin-bottom:8px"><h3 style="font-size:16px">历年讨论热度</h3><span class="sub">按北京时间自然年 · 悬停看年度均分</span></div>
         ${yearBarsHtml(bundle.yearly)}`
      : '';

    view.innerHTML = `
      <a class="page-back" href="${hrefFor('books')}"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M15 5l-7 7 7 7"/></svg>返回书库</a>
      <section class="panel detail-hero">
        <div class="detail-cover-wrap">${coverHtml(b)}<div class="detail-cover-shadow"></div></div>
        <div class="detail-info">
          <div class="eyebrow">馆藏作品 · No. ${fmtInt(b.bookId)}</div>
          <h1 class="detail-title">${esc(b.title || '（无书名）')}</h1>
          <div class="detail-author"><span>作者 ${b.author && String(b.author).trim() ? `<a class="link" href="${hrefFor('books', { author_exact: b.author })}">${esc(b.author)}</a>` : '佚名（原档案无记录）'}</span>${statusBadge(b.status)}${Number(b.caseId) ? `<span class="muted small">caseId ${fmtInt(b.caseId)}</span>` : ''}</div>
          <div class="detail-tags">${tags.length ? tags.map((t) => tagPill(t, true)).join('') : '<span class="tag-pill is-more">原始档案未标注标签</span>'}</div>
          <div class="detail-metrics">
            <div class="detail-metric"><div class="dm-label">站点评分（10 分制）</div><div class="dm-value score-value">${score > 0 ? score.toFixed(1) : '—'}<small>${score > 0 ? '/ 10' : '暂无评分'}</small></div><div class="dm-sub">${fmtInt(b.scorerCount)} 人参与评分</div></div>
            <div class="detail-metric"><div class="dm-label">读者书评</div><div class="dm-value">${fmtInt(total)}<small>条</small></div><div class="dm-sub">书评均分 ${fmtAvg5(st.avg_comment_score)} / 5</div></div>
            <div class="detail-metric"><div class="dm-label">书评好评率</div><div class="dm-value">${goodRate === EMPTY ? '—' : goodRate.replace('%', '')}<small>${goodRate === EMPTY ? '' : '%'}</small></div><div class="dm-sub">给出 4–5 分的评论占比</div></div>
            <div class="detail-metric"><div class="dm-label">累计获赞</div><div class="dm-value">${fmtInt(st.praise_sum)}<small>次</small></div><div class="dm-sub">回复 ${fmtInt(st.reply_sum)} 次</div></div>
            <div class="detail-metric"><div class="dm-label">作品篇幅</div><div class="dm-value" style="font-size:22px">${fmtWords(b.countWord)}</div><div class="dm-sub">原始字数 ${b.countWord != null ? fmtInt(b.countWord) + ' 字' : '无记录'}</div></div>
          </div>
          <div class="detail-actions">
            <button type="button" class="btn btn-primary" data-action="scroll-comments">阅读读者书评 <span aria-hidden="true">↓</span></button>
            ${shelfButton('books', idNum)}
            ${compareButton('books', idNum)}
            <a class="btn btn-outline" href="${hrefFor('comments', { book_id: idNum })}">在书评长河中查看</a>
          </div>
          <div class="detail-meta-line">
            <span>最近更新 <b>${esc(fmtDateDay(b.updateAt))}</b></span>
            <span>首条书评 <b>${esc(fmtDate(st.first_comment_at))}</b></span>
            <span>最近书评 <b>${esc(fmtDate(st.last_comment_at))}</b></span>
            <span>独立评论读者 <b>${fmtInt(st.distinct_users)}</b></span>
            <span>评分人数 <b>${fmtInt(b.scorerCount)}</b></span>
          </div>
        </div>
      </section>

      <div class="detail-grid">
        <section class="panel detail-section">
          <div class="section-title-row"><h2>读者打分分布</h2><span class="sub">${fmtInt(total)} 条书评</span></div>
          ${total > 0 ? `<div class="dist-bars">${distBars(st)}</div><div class="insight-note">4–5 分共 <b>${fmtInt((Number(st.c4) || 0) + (Number(st.c5) || 0))}</b> 条，占比 <b>${ppm((Number(st.c4) || 0) + (Number(st.c5) || 0), total)}</b>；1–2 分共 <b>${fmtInt((Number(st.c1) || 0) + (Number(st.c2) || 0))}</b> 条。长评（超过 500 字）<b>${fmtInt(st.long_count)}</b> 条。</div>${yearlySection}` : '<div class="empty-hint">这部作品暂时没有读者书评。</div>'}
        </section>
        <section class="panel detail-section">
          <div class="section-title-row"><h2>关于作者</h2><a class="link small" href="${hrefFor('authors', { q: b.author || '' })}">作者索引 →</a></div>
          ${authorBlock}
        </section>
      </div>

      ${related ? `<section class="panel detail-section"><div class="section-title-row"><h2>同类作品</h2><span class="sub">${bundle.related_tag ? `同属「${esc(bundle.related_tag)}」标签` : ''} · 按书评数量与评分排序</span></div><div class="related-grid">${related}</div></section>` : ''}

      <section class="panel detail-section" id="comments-sec">
        <div class="section-title-row"><h2>读者书评</h2><span class="sub">共 ${fmtInt(comments.total)} 条${cscore !== '' ? ` · 只看 ${esc(cscore)} 分` : ''}${cq ? ` · 含“${esc(cq)}”` : ''}${csort !== 'newest' ? ' · 已按所选方式排序' : ''}</span></div>
        <div class="comment-controls">
          ${cScoreChips}
          <span class="grow"></span>
          ${cSortForm}
        </div>
        ${comments.items.length ? commentListHtml(comments.items, { highlight: cq, bookTitle: b.title || '' }) : `<div class="empty-hint" style="padding:10px 0 4px">${cscore !== '' || cq ? '没有符合这组条件的书评，换一个评分或关键词试试。' : '这部作品还没有读者书评。'}</div>`}
        ${pager(comments, cpageBase, [id], 'cpage')}
      </section>`;
    syncCommentClamps();
  }

  // ------------------------------------------------------------------ 全部书评
  async function renderComments(token, params) {
    const payload = { ...params };
    const scoped = Boolean(params.book_id || params.book_title || params.reader || Number(params.praise_min) >= 10);
    const allowedSorts = scoped
      ? ['newest', 'oldest', 'score_desc', 'score_asc', 'praise', 'replies']
      : ['newest', 'oldest', 'score_desc', 'score_asc'];
    if (!allowedSorts.includes(payload.sort || '')) payload.sort = 'newest';
    const data = await api('/comments', payload);
    if (token !== state.seq) return;
    const sort = data.sort || 'newest';
    const ps = Number(data.page_size) || 25;
    const hasAdv = ['date_from', 'date_to', 'len_min', 'len_max', 'praise_min'].some((k) => params[k]);
    const html = [];
    html.push(`<div class="page-head">
      <div><div class="eyebrow">READERS' VOICES · 全部书评</div><h1>书评长河</h1><p>${fmtInt(state.meta.summary.total_comments)} 条读者书评，来自 ${fmtInt(state.meta.summary.total_users)} 位读者，覆盖 ${fmtInt(state.meta.summary.commented_books)} 部作品。可按正文、书名、读者、打分、日期、篇幅与最低获赞数检索。</p></div>
      <div class="page-head-side"><span class="badge badge-pine">时间跨度 2011.01 — 2024.07</span></div>
    </div>`);

    if (data.book_info) {
      const bi = data.book_info;
      html.push(`<div class="scope-banner">
        <span>当前精确限定作品：<a class="link" href="#/book/${Number(bi.bookId)}">《${esc(bi.title || '无书名')}》</a>${bi.author ? ` · ${esc(bi.author)}` : ''}（仅匹配本书编号 ${fmtInt(bi.bookId)}）</span>
        <a class="btn btn-xs btn-outline" href="${hrefFor('comments', { ...params, book_id: null, page: null })}">取消作品限定</a>
      </div>`);
    }

    const sortOpts = [
      ['newest', '最新发布'], ['oldest', '最早发布'], ['score_desc', '打分 高→低'], ['score_asc', '打分 低→高'],
      ...(scoped ? [['praise', '获赞最多'], ['replies', '回复最多']] : []),
    ];
    html.push(`<form class="panel filter-card" data-form="comments" autocomplete="off">
      ${params.book_id ? `<input type="hidden" name="book_id" value="${esc(params.book_id)}">` : ''}
      ${params.page_size ? `<input type="hidden" name="page_size" value="${esc(params.page_size)}">` : ''}
      <div class="filter-main">
        <div class="field span-4"><label for="cm-q">书评正文关键词</label><input class="input" id="cm-q" type="search" name="q" maxlength="80" value="${esc(params.q || '')}" placeholder="例如：设定、人物、烂尾…"></div>
        <div class="field span-2"><label for="cm-book">书名包含</label><input class="input" id="cm-book" type="search" name="book_title" maxlength="60" value="${esc(params.book_title || '')}" placeholder="如：诡秘"></div>
        <div class="field span-2"><label for="cm-reader">读者名包含</label><input class="input" id="cm-reader" type="search" name="reader" maxlength="60" value="${esc(params.reader || '')}" placeholder="如：万能学姐"></div>
        <div class="field span-2"><label for="cm-score">打分</label><select class="select" id="cm-score" name="score">${selectOptions([['', '不限评分'], ['5', '5 分'], ['4', '4 分'], ['3', '3 分'], ['2', '2 分'], ['1', '1 分'], ['0', '0 分']], params.score ?? '')}</select></div>
        <div class="field span-2"><label for="cm-sort">排序</label><select class="select" id="cm-sort" name="sort">${selectOptions(sortOpts, sort)}</select></div>
        <details class="filter-more"${hasAdv ? ' open' : ''}><summary>按日期、篇幅与热度筛选</summary><div class="filter-more-grid">
          <div class="field span-2"><label for="cm-from">发布日期从</label><input class="input" id="cm-from" type="date" name="date_from" value="${esc(params.date_from || '')}"></div>
          <div class="field span-2"><label for="cm-to">至</label><input class="input" id="cm-to" type="date" name="date_to" value="${esc(params.date_to || '')}"></div>
          <div class="field span-3"><label>正文字符数</label><div class="range-row"><input class="input" type="number" name="len_min" min="0" value="${esc(params.len_min || '')}" placeholder="最少" aria-label="最少正文字符数"><span>—</span><input class="input" type="number" name="len_max" min="0" value="${esc(params.len_max || '')}" placeholder="最多" aria-label="最多正文字符数"></div></div>
          <div class="field span-2"><label for="cm-praise">最低获赞数</label><input class="input" id="cm-praise" type="number" name="praise_min" min="0" value="${esc(params.praise_min || '')}" placeholder="如：20（≥10 可按赞排序）"></div>
        </div></details>
        <div class="filter-actions">
          <span class="small muted">快捷：</span>
          <a class="chip" href="#/comments?praise_min=50&amp;len_min=300&amp;sort=praise">高赞长评</a>
          <a class="chip" href="#/comments?score=5&amp;len_min=300">五星长评</a>
          <a class="chip" href="#/comments?date_from=2024-01-01">2024 末班车</a>
          <span class="grow"></span>
          <button type="submit" class="btn btn-primary">检索书评</button>
          <a class="btn btn-ghost" href="#/comments">清空重置</a>
        </div>
      </div>
    </form>`);
    html.push(`<div class="toolbar"><div class="toolbar-info"><span class="result-count">共 <b>${fmtInt(data.total)}</b> 条书评</span><span class="hint">第 ${fmtInt(data.page)} / ${fmtInt(data.pages)} 页 · 日期按北京时间自然日</span></div><div class="toolbar-actions">${pageSizeChips(params, 'comments', [], [25, 50, 100], ps)}</div></div>`);
    html.push(pillsHtml(params, [], 'comments'));
    html.push(data.items.length ? commentListHtml(data.items, { showBook: true, highlight: params.q || '' }) : emptyHtml('没有找到书评', '试试更短的关键词、放宽日期和字数范围，或取消评分限制。', `<a class="btn btn-primary" href="#/comments">清空筛选</a>`));
    html.push(pager(data, payload, [], 'page'));
    view.innerHTML = html.join('');
    syncCommentClamps();
  }

  // ------------------------------------------------------------------ 读者
  function userCard(u) {
    const id = Number(u.id);
    const name = u.userName || `读者 #${id}`;
    const st = u;
    return `<article class="panel user-card">
      <div class="user-card-head">
        <a href="#/user/${id}" aria-label="查看 ${esc(name)} 的档案">${avatarHtml(name, 'avatar-44')}</a>
        <div class="user-card-name"><a href="#/user/${id}">${esc(name)}</a><small>读者 No. ${fmtInt(id)} · 最近评论 ${esc(fmtDate(st.last_comment_at))}</small></div>
      </div>
      <div class="user-card-stats">
        <div class="user-stat"><div class="us-val">${fmtInt(st.comment_count)}<small>条</small></div><div class="us-lab">书评</div></div>
        <div class="user-stat"><div class="us-val">${fmtAvg5(st.avg_comment_score)}<small>/5</small></div><div class="us-lab">平均打分</div></div>
        <div class="user-stat"><div class="us-val">${fmtPct(st.positive_rate)}</div><div class="us-lab">好评率</div></div>
        <div class="user-stat"><div class="us-val">${fmtInt(st.distinct_books)}<small>部</small></div><div class="us-lab">评论过的作品</div></div>
        <div class="user-stat"><div class="us-val">${fmtInt(st.praise_received)}</div><div class="us-lab">获赞</div></div>
        <div class="user-stat"><div class="us-val">${fmtInt(st.long_count)}<small>条</small></div><div class="us-lab">长评（500 字+）</div></div>
      </div>
      <div class="user-card-foot">${miniDist(st)}<div class="card-foot-btns">${shelfButton('users', id, true)}${compareButton('users', id)}</div></div>
    </article>`;
  }
  async function renderUsers(token, params) {
    const data = await api('/users', params);
    if (token !== state.seq) return;
    const html = [];
    html.push(`<div class="page-head">
      <div><div class="eyebrow">READERS · 读者名录</div><h1>读者录</h1><p>${fmtInt(state.meta.summary.total_users)} 位留下过书评的读者。每一张读者卡都是一份阅读轨迹：产量、均分、好评率、口味跨度与长评习惯。</p></div>
      <div class="page-head-side"><span class="badge badge-pine">${fmtInt(state.meta.summary.total_users)} 位读者</span><a class="btn btn-sm btn-outline" href="#/compare?tab=users">读者对比台 →</a></div>
    </div>`);
    html.push(`<form class="panel filter-card" data-form="users" autocomplete="off">
      <div class="filter-main">
        <div class="field span-4"><label for="us-q">读者名包含</label><input class="input" id="us-q" type="search" name="q" maxlength="60" value="${esc(params.q || '')}" placeholder="输入读者名关键词…"></div>
        <div class="field span-2"><label for="us-min">书评数量下限</label><input class="input" id="us-min" type="number" name="min_comments" min="0" value="${esc(params.min_comments || '')}" placeholder="如：100"></div>
        <div class="field span-3"><label for="us-sort">排序方式</label><select class="select" id="us-sort" name="sort">${selectOptions([['comments', '书评数量 多→少'], ['avg', '平均打分 高→低'], ['positive', '好评率 高→低'], ['praise', '获赞 多→少'], ['replies', '被回复 多→少'], ['books', '评论作品数 多→少'], ['long', '长评数 多→少'], ['last', '最近活跃'], ['first', '最早入驻']], params.sort || 'comments')}</select></div>
        <div class="filter-actions"><span class="small muted">均分与好评率基于读者全部书评；好评指 4–5 分。</span><span class="grow"></span><button type="submit" class="btn btn-primary">筛选读者</button><a class="btn btn-ghost" href="#/users">清空重置</a></div>
      </div>
    </form>`);
    html.push(`<div class="toolbar"><div class="toolbar-info"><span class="result-count">共 <b>${fmtInt(data.total)}</b> 位读者</span><span class="hint">第 ${fmtInt(data.page)} / ${fmtInt(data.pages)} 页</span></div></div>`);
    html.push(pillsHtml(params, [], 'users'));
    html.push(data.items.length ? `<div class="user-grid">${data.items.map(userCard).join('')}</div>` : emptyHtml('没有符合条件的读者', '放宽书评数量下限，或者换一个名字关键词。', `<a class="btn btn-primary" href="#/users">清空筛选</a>`));
    html.push(pager(data, params, [], 'page'));
    view.innerHTML = html.join('');
  }
  async function renderUser(token, id, params) {
    const allowed = ['newest', 'oldest', 'score_desc', 'score_asc', 'praise', 'replies'];
    const usort = allowed.includes(params.usort) ? params.usort : 'newest';
    const uscore = /^[0-5]$/.test(params.uscore || '') ? params.uscore : '';
    const uq = (params.uq || '').trim();
    const upage = Math.max(1, parseInt(params.upage, 10) || 1);
    const payload = { page: upage, page_size: 15, sort: usort, score: uscore || undefined, q: uq || undefined };
    const [bundle, comments] = await Promise.all([api(`/users/${id}`), api(`/users/${id}/comments`, payload)]);
    if (token !== state.seq) return;
    const u = bundle.user, st = bundle.stats || {};
    const uid = Number(u.id);
    const name = u.userName || `读者 #${uid}`;
    const total = Number(st.comment_count) || 0;
    const uBase = { usort: usort !== 'newest' ? usort : null, uscore: uscore || null, uq: uq || null };
    const favAuthors = (bundle.favorite_authors || []).map((a) => `<a class="tag-pill" href="${hrefFor('books', { author_exact: a.author })}">${esc(a.author)} · ${fmtInt(a.count)} 条</a>`).join('');
    const favTags = (bundle.favorite_tags || []).map((t) => `<a class="tag-pill" href="${hrefFor('books', { tag: t.tag })}">${esc(t.tag)} <small>${fmtInt(t.count)}</small></a>`).join('');
    const statItems = [
      ['书评总数', fmtInt(total), '条'], ['平均打分', fmtAvg5(st.avg_comment_score), '/ 5'], ['好评率', fmtPct(st.positive_rate), ''],
      ['涉及作品', fmtInt(st.distinct_books), '部'], ['获赞', fmtInt(st.praise_received), '次'], ['被回复', fmtInt(st.reply_received), '次'], ['长评', fmtInt(st.long_count), '条'],
    ];
    const uScoreChips = `<div class="chip-group"><a class="chip${uscore === '' ? ' active' : ''}" href="${hrefFor('user', { ...uBase, uscore: null }, [uid])}">全部评分</a>${[5, 4, 3, 2, 1, 0].map((s) => `<a class="chip${uscore === String(s) ? ' active' : ''}" href="${hrefFor('user', { ...uBase, uscore: String(s) }, [uid])}">${s} 分</a>`).join('')}</div>`;
    const sortForm = `<form class="comment-controls inline" data-form="user-comments" data-user-id="${uid}" autocomplete="off">
      <input type="hidden" name="uscore" value="${esc(uscore)}">
      <input class="input" type="search" name="uq" maxlength="80" value="${esc(uq)}" placeholder="在这位读者的书评中搜索…" aria-label="搜索这位读者的书评" style="flex:1 1 190px;max-width:300px">
      <select class="select" name="usort" aria-label="读者书评排序" style="width:auto">${selectOptions([['newest', '最新发布'], ['oldest', '最早发布'], ['score_desc', '打分 高→低'], ['score_asc', '打分 低→高'], ['praise', '获赞最多'], ['replies', '回复最多']], usort)}</select>
      <button type="submit" class="btn btn-sm btn-primary">筛选书评</button>
    </form>`;

    view.innerHTML = `
      <a class="page-back" href="#/users"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M15 5l-7 7 7 7"/></svg>返回读者名录</a>
      <section class="panel user-hero">
        ${avatarHtml(name, 'avatar-96')}
        <div class="user-hero-main">
          <div class="eyebrow">读者档案 · Reader No. ${fmtInt(uid)}</div>
          <h1 class="user-hero-name">${esc(name)}</h1>
          <div class="user-hero-sub">首次留下书评 ${esc(fmtDate(st.first_comment_at))} · 最近一次 ${esc(fmtDate(st.last_comment_at))} · 原始头像编号 ${esc(u.avatarId || '无记录')}</div>
          <div class="user-hero-stats">${statItems.map(([l, v, unit]) => `<div class="uh-stat"><div class="v">${v}<small style="font-family:var(--sans);font-size:11px;font-weight:400;color:var(--muted)">${unit}</small></div><div class="l">${l}</div></div>`).join('')}</div>
        </div>
        <div class="user-hero-actions">${shelfButton('users', uid)}${compareButton('users', uid)}<a class="btn btn-outline btn-sm" href="#/compare?tab=users">打开读者对比台</a></div>
      </section>

      <div class="user-detail-grid">
        <section class="panel detail-section" style="margin-bottom:0">
          <div class="section-title-row"><h2>年度书评轨迹</h2><span class="sub">按北京时间自然年</span></div>
          ${yearBarsHtml(bundle.yearly)}
          <div style="height:1px;background:var(--line-soft);margin:18px 0 14px"></div>
          <div class="section-title-row" style="margin-bottom:10px"><h3 style="font-size:16px">评论最多的作者</h3></div>
          <div style="display:flex;gap:6px;flex-wrap:wrap">${favAuthors || '<span class="empty-hint">暂无数据</span>'}</div>
          ${favTags ? `<div style="height:1px;background:var(--line-soft);margin:16px 0 12px"></div><div class="section-title-row" style="margin-bottom:10px"><h3 style="font-size:16px">常读题材标签</h3></div><div style="display:flex;gap:6px;flex-wrap:wrap">${favTags}</div>` : ''}
        </section>
        <section class="panel detail-section" style="margin-bottom:0">
          <div class="section-title-row"><h2>打分偏好</h2><span class="sub">${fmtInt(total)} 条书评 · 好评率 ${fmtPct(st.positive_rate)}</span></div>
          <div class="dist-bars">${distBars(st)}</div>
          <div class="insight-note">这位读者给 4–5 分的书评共 <b>${fmtInt((Number(st.c4) || 0) + (Number(st.c5) || 0))}</b> 条，占全部书评的 <b>${ppm((Number(st.c4) || 0) + (Number(st.c5) || 0), total)}</b>；0 分记录 <b>${fmtInt(st.c0)}</b> 条。</div>
        </section>
      </div>

      <section class="panel detail-section" id="user-comments" style="margin-top:20px">
        <div class="section-title-row"><h2>${esc(name)} 的书评</h2><span class="sub">共 ${fmtInt(comments.total)} 条${uscore !== '' ? ` · 只看 ${esc(uscore)} 分` : ''}${uq ? ` · 含“${esc(uq)}”` : ''}${usort !== 'newest' ? ' · 已按所选方式排序' : ''}</span></div>
        <div class="comment-controls">${uScoreChips}<span class="grow"></span>${sortForm}</div>
        ${comments.items.length ? commentListHtml(comments.items, { showBook: true, highlight: uq }) : `<div class="empty-hint">${uq || uscore !== '' ? '没有符合条件的书评，换一个评分或关键词试试。' : '这位读者还没有留下书评。'}</div>`}
        ${pager(comments, uBase, [uid], 'upage')}
      </section>`;
    syncCommentClamps();
  }

  // ------------------------------------------------------------------ 标签
  async function renderTags(token, params) {
    const data = await api('/tags', params);
    if (token !== state.seq) return;
    const html = [];
    const maxBooks = Math.max(1, ...data.items.map((x) => Number(x.book_count) || 0));
    html.push(`<div class="page-head"><div><div class="eyebrow">TAGS · 题材索引</div><h1>标签志</h1><p>${fmtInt(state.meta.summary.total_tags)} 个题材标签，共 ${fmtInt(state.meta.summary.book_tag_links)} 次作品关联。平均站点评分只统计已有评分的作品，未评分标签显示为“—”。</p></div><div class="page-head-side"><span class="badge badge-pine">${fmtInt(data.total)} 个标签</span></div></div>`);
    html.push(`<div class="panel filter-card">
      <div style="margin-bottom:12px"><div class="side-label" style="padding:0 0 8px;color:var(--muted)">热门标签 · 点击进入书库</div><div class="tag-cloud-big">${state.meta.top.tags.slice(0, 20).map((t) => `<a href="${hrefFor('books', { tag: t.tag })}"><strong>${esc(t.tag)}</strong><small>${fmtInt(t.book_count)} 部</small></a>`).join('')}</div></div>
      <form data-form="tags" autocomplete="off"><div class="filter-main">
        <div class="field span-4"><label for="tg-q">标签名包含</label><input class="input" id="tg-q" type="search" name="q" maxlength="40" value="${esc(params.q || '')}" placeholder="如：修仙、侦探、群像…"></div>
        <div class="field span-2"><label for="tg-min">关联作品数下限</label><input class="input" id="tg-min" type="number" name="min_books" min="1" value="${esc(params.min_books || '')}" placeholder="如：100"></div>
        <div class="field span-3"><label for="tg-sort">排序方式</label><select class="select" id="tg-sort" name="sort">${selectOptions([['count', '关联作品 多→少'], ['avg', '平均站点评分 高→低'], ['scorers', '累计评分人数 多→少'], ['comments', '累计书评 多→少'], ['avg_comments', '平均每部书评数 多→少'], ['name', '按标签名 A→Z']], params.sort || 'count')}</select></div>
        <div class="filter-actions"><span class="grow"></span><button type="submit" class="btn btn-primary">筛选标签</button><a class="btn btn-ghost" href="#/tags">清空重置</a></div>
      </div></form>
    </div>`);
    html.push(`<div class="toolbar"><div class="toolbar-info"><span class="result-count">共 <b>${fmtInt(data.total)}</b> 个标签</span><span class="hint">第 ${fmtInt(data.page)} / ${fmtInt(data.pages)} 页</span></div></div>`);
    html.push(pillsHtml(params, [], 'tags'));
    if (!data.items.length) {
      html.push(emptyHtml('没有符合条件的标签', '把作品数下限调小一些，或换一个更短的关键词。', `<a class="btn btn-primary" href="#/tags">清空筛选</a>`));
    } else {
      const offset = (Number(data.page) - 1) * Number(data.page_size);
      html.push(`<div class="table-wrap"><table class="data-table"><thead><tr><th class="rank-col">#</th><th>标签</th><th class="num">关联作品</th><th class="num">有评分作品</th><th class="num">平均站点评分</th><th class="num">平均评分人数</th><th class="num">累计评分人数</th><th class="num">累计书评</th><th class="num">平均书评 / 部</th><th class="num">书评均分 / 5</th></tr></thead><tbody>${data.items.map((t, i) => `<tr>
        <td class="rank-col">${offset + i + 1}</td>
        <td><a class="tag-name" href="${hrefFor('books', { tag: t.tag })}">${esc(t.tag)}</a></td>
        <td class="num bar-cell"><div style="display:flex;align-items:center;justify-content:flex-end;gap:8px"><span>${fmtInt(t.book_count)}</span><div class="thin-bar" style="width:72px"><i style="width:${Math.max(2, (Number(t.book_count) / maxBooks * 100)).toFixed(1)}%"></i></div></div></td>
        <td class="num">${fmtInt(t.rated_count)}</td><td class="num score-inline">${t.avg_score != null ? Number(t.avg_score).toFixed(2) : '—'}</td>
        <td class="num">${t.avg_scorers != null ? Number(t.avg_scorers).toFixed(1) : EMPTY}</td><td class="num">${fmtInt(t.total_scorers)}</td><td class="num">${fmtInt(t.total_comments)}</td>
        <td class="num">${t.avg_comments != null ? Number(t.avg_comments).toFixed(2) : EMPTY}</td><td class="num">${t.book_avg_comment_score != null ? Number(t.book_avg_comment_score).toFixed(2) : EMPTY}</td>
      </tr>`).join('')}</tbody></table></div>`);
      html.push(pager(data, params, [], 'page'));
    }
    view.innerHTML = html.join('');
  }

  // ------------------------------------------------------------------ 作者
  async function renderAuthors(token, params) {
    const data = await api('/authors', params);
    if (token !== state.seq) return;
    const html = [];
    const sort = params.sort || 'comments';
    html.push(`<div class="page-head"><div><div class="eyebrow">AUTHORS · 创作者索引</div><h1>作者志</h1><p>${fmtInt(state.meta.summary.total_authors)} 位作者。同名作者按姓名合并统计；点作者名可进入书库查看其全部作品。</p></div><div class="page-head-side"><span class="badge badge-pine">${fmtInt(data.total)} 位命中</span><span class="badge">按姓名聚合</span></div></div>`);
    html.push(`<form class="panel filter-card" data-form="authors" autocomplete="off"><div class="filter-main">
      <div class="field span-4"><label for="au-q">作者名包含</label><input class="input" id="au-q" type="search" name="q" maxlength="60" value="${esc(params.q || '')}" placeholder="输入作者名关键词…"></div>
      <div class="field span-2"><label for="au-min">作品数下限</label><input class="input" id="au-min" type="number" name="min_books" min="1" max="1000" value="${esc(params.min_books || '')}" placeholder="默认 1"></div>
      <div class="field span-4"><label for="au-sort">排序方式</label><select class="select" id="au-sort" name="sort">${selectOptions([['comments', '累计书评 多→少'], ['books', '作品数 多→少'], ['avg', '平均站点评分 高→低'], ['scorers', '累计评分人数 多→少'], ['words', '累计字数 多→少'], ['name', '按作者名 A→Z']], sort)}</select></div>
      <div class="filter-actions"><span class="small muted">快捷：</span><a class="chip${params.min_books === '2' ? ' active' : ''}" href="${hrefFor('authors', { ...params, min_books: params.min_books === '2' ? null : '2', page: null })}">只看 2 部及以上作品的作者</a><span class="grow"></span><button type="submit" class="btn btn-primary">筛选作者</button><a class="btn btn-ghost" href="#/authors">清空重置</a></div>
    </div></form>`);
    html.push(`<div class="toolbar"><div class="toolbar-info"><span class="result-count">共 <b>${fmtInt(data.total)}</b> 位作者</span><span class="hint">第 ${fmtInt(data.page)} / ${fmtInt(data.pages)} 页</span></div></div>`);
    html.push(pillsHtml(params, [], 'authors'));
    if (!data.items.length) {
      html.push(emptyHtml('没有符合条件的作者', '试着放宽作品数下限，或缩短搜索关键词。', `<a class="btn btn-primary" href="#/authors">清空筛选</a>`));
    } else {
      const offset = (Number(data.page) - 1) * Number(data.page_size);
      html.push(`<div class="table-wrap"><table class="data-table"><thead><tr><th class="rank-col">#</th><th>作者</th><th class="num">作品数</th><th class="num">有评分作品</th><th class="num">平均站点评分</th><th class="num">累计评分人数</th><th class="num">累计书评</th><th class="num">累计字数</th><th class="num">操作</th></tr></thead><tbody>${data.items.map((a, i) => `<tr>
        <td class="rank-col">${offset + i + 1}</td>
        <td><a class="author-name" href="${hrefFor('books', { author_exact: a.author })}">${esc(a.author)}</a></td>
        <td class="num"><a class="link" href="${hrefFor('books', { author_exact: a.author })}">${fmtInt(a.book_count)} 部</a></td>
        <td class="num">${fmtInt(a.rated_count)}</td><td class="num score-inline">${a.avg_score != null ? Number(a.avg_score).toFixed(2) : '—'}</td>
        <td class="num">${fmtInt(a.total_scorers)}</td><td class="num">${fmtInt(a.total_comments)}</td><td class="num">${fmtWords(a.total_words)}</td>
        <td class="num"><a class="link small" href="${hrefFor('books', { author_exact: a.author })}">作品 →</a></td>
      </tr>`).join('')}</tbody></table></div>`);
      html.push(pager(data, params, [], 'page'));
    }
    view.innerHTML = html.join('');
  }

  // ------------------------------------------------------------------ 对比台
  function compareEmptyHtml(tab) {
    const isUsers = tab === 'users';
    return `<div class="panel compare-empty"><div class="ce-icon"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 7h7v12H4zM13 5h7v14h-7zM7.5 11h.01M7.5 14h.01M16.5 9h.01M16.5 12h.01"/></svg></div>
      <h3>${isUsers ? '把几位读者放在一起看' : '把几部作品放在一起看'}</h3>
      <p>${isUsers ? '在读者名录中点击“加入对比”，最多选 4 位读者；这里会并排展示产量、打分偏好、共同书目与口味契合度。' : '在书库中点击“加入对比”，最多选 4 部作品；这里会并排展示站点评分、读者书评均分、共同读者数与题材交集。'}</p>
      <a class="btn btn-amber" href="${isUsers ? '#/users?sort=comments' : '#/books?sort=score&order=desc&rated_only=1'}">${isUsers ? '去读者名录挑选' : '去书库挑作品'} <span aria-hidden="true">→</span></a>
      <a class="btn btn-outline" href="${isUsers ? '#/compare?tab=books' : '#/compare?tab=users'}">${isUsers ? '看作品对比' : '看读者对比'}</a>
    </div>`;
  }
  function comparePickerHtml(tab) {
    const isUsers = tab === 'users';
    return `<div class="compare-picker"><input class="input" id="picker-q" data-picker-type="${tab}" type="search" maxlength="60" autocomplete="off" placeholder="${isUsers ? '搜索读者名并添加…' : '搜索书名 / 作者并添加…'}" aria-label="${isUsers ? '搜索要对比的读者' : '搜索要对比的作品'}"><div id="picker-results" class="picker-results"></div></div>`;
  }
  function buildCompareRows(defs, items) {
    return defs.map(([label, valueFn, displayFn, mode]) => {
      const vals = items.map(valueFn);
      let bestVal = null;
      if (mode === 'max') {
        const nonNull = vals.filter((v) => v !== null && v !== undefined && Number.isFinite(Number(v)));
        if (nonNull.length >= 2 && new Set(nonNull).size > 1) bestVal = Math.max(...nonNull.map(Number));
      }
      const tds = items.map((it, i) => {
        const v = vals[i];
        const isBest = bestVal !== null && v !== null && v !== undefined && Number(v) === bestVal && bestVal > 0;
        const html = displayFn(v, it);
        return `<td class="${isBest ? 'best' : ''}"><div class="cmp-val">${html}</div></td>`;
      }).join('');
      return `<tr><td>${esc(label)}</td>${tds}</tr>`;
    }).join('');
  }
  async function renderCompare(token, params) {
    const tab = params.tab === 'users' ? 'users' : 'books';
    const isUsers = tab === 'users';
    const ids = compare[tab].slice(0, 4);
    let rowsHtml = '', sharedHtml = '', headHtml = '', noteHtml = '', extraHtml = '';
    if (ids.length) {
      const res = await api(isUsers ? '/compare/users' : '/compare/books', { ids: ids.join(',') });
      if (token !== state.seq) return;
      const items = res.items || [];
      if (!items.length) {
        view.innerHTML = `<div class="page-head"><div><div class="eyebrow">COMPARE · 对比台</div><h1>对比台</h1></div></div><div class="compare-tabs"><button type="button" class="${!isUsers ? 'active' : ''}" data-action="compare-tab" data-tab="books">作品对比 <b>${compare.books.length}</b></button><button type="button" class="${isUsers ? 'active' : ''}" data-action="compare-tab" data-tab="users">读者对比 <b>${compare.users.length}</b></button></div>${compareEmptyHtml(tab)}`;
        return;
      }
      if (items.length < 2) noteHtml = `<div class="badge badge-amber" style="margin-bottom:12px">再添加 ${2 - items.length} 项，对比会更有参照</div>`;
      if (isUsers) {
        if (items.length >= 2) {
          const agr = res.taste_agreement != null ? `<span class="badge badge-green">口味契合度 ${fmtPct(res.taste_agreement)}</span>` : '';
          sharedHtml = `<div class="cmp-shared"><strong>交集分析</strong><span>这 ${items.length} 位读者共同评论过 <b>${fmtInt(res.common_books_total)}</b> 部作品</span>${agr}</div>`;
        }
        headHtml = items.map((it) => {
          const u = it.user, name = u.userName || `读者 #${u.id}`;
          return `<th><div class="cmp-avatar-head">${avatarHtml(name, 'alt')}<div class="cmp-head-main"><a class="cmp-head-title" href="#/user/${Number(u.id)}">${esc(name)}</a><div class="cmp-head-sub">读者 No. ${fmtInt(u.id)}</div><button type="button" class="cmp-remove" data-action="compare-remove" data-type="users" data-id="${Number(u.id)}">移除</button></div></div></th>`;
        }).join('');
        const defs = [
          ['书评数量', (b) => Number(b.stats && b.stats.comment_count) || 0, (v) => `<span class="big">${fmtInt(v)}</span><small> 条</small>`, 'max'],
          ['平均打分', (b) => b.stats && b.stats.avg_comment_score != null ? Number(b.stats.avg_comment_score) : null, (v) => v == null ? EMPTY : `<span class="big">${Number(v).toFixed(2)}</span><small> / 5</small>`, 'max'],
          ['好评率', (b) => b.stats && b.stats.positive_rate != null ? Number(b.stats.positive_rate) : null, (v) => v == null ? EMPTY : `<span class="big">${fmtPct(v)}</span>`, 'max'],
          ['涉及作品', (b) => Number(b.stats && b.stats.distinct_books) || 0, (v) => `${fmtInt(v)} 部`, 'max'],
          ['书评获赞', (b) => Number(b.stats && b.stats.praise_received) || 0, (v) => `${fmtInt(v)} 次`, 'max'],
          ['书评被回复', (b) => Number(b.stats && b.stats.reply_received) || 0, (v) => `${fmtInt(v)} 次`, 'max'],
          ['长评数（500 字+）', (b) => Number(b.stats && b.stats.long_count) || 0, (v) => `${fmtInt(v)} 条`, 'max'],
          ['打分分布', (b) => b.stats, (v) => `${miniDist(v)}<div class="small muted" style="margin-top:4px">0分 ${fmtInt(v && v.c0)} · 1分 ${fmtInt(v && v.c1)} · 2分 ${fmtInt(v && v.c2)} · 3分 ${fmtInt(v && v.c3)} · 4分 ${fmtInt(v && v.c4)} · 5分 ${fmtInt(v && v.c5)}</div>`],
          ['首次留下书评', (b) => b.stats && b.stats.first_comment_at, (v) => esc(fmtDate(v))],
          ['最近留下书评', (b) => b.stats && b.stats.last_comment_at, (v) => esc(fmtDate(v))],
        ];
        rowsHtml = buildCompareRows(defs, items);

        if (res.common_books && res.common_books.length) {
          const uCols = items.map((it) => `<th>${esc(it.user.userName || ('读者 #' + it.user.id))}</th>`).join('');
          const bRows = res.common_books.map((cb) => {
            const cells = items.map((it) => {
              const sc = Number((cb.scores || {})[String(it.user.id)] || 0);
              return `<td><span class="score-badge sc${Math.max(0, Math.min(5, sc))}">${sc} 分</span></td>`;
            }).join('');
            return `<tr><td><a class="link" href="#/book/${Number(cb.bookId)}">《${esc(cb.title || '无书名')}》</a><div class="small muted">${esc(cb.author || '佚名')}</div></td><td class="num score-inline">${Number(cb.score) > 0 ? Number(cb.score).toFixed(1) : '—'}</td>${cells}</tr>`;
          }).join('');
          extraHtml = `<section class="panel detail-section common-books-panel">
            <div class="section-title-row"><h2>共同评论的代表作品</h2><span class="sub">共 ${fmtInt(res.common_books_total)} 部交集 · 展示评分人数最高的 ${res.common_books.length} 部</span></div>
            <div class="table-wrap"><table class="data-table"><thead><tr><th>作品</th><th class="num">站点评分</th>${uCols}</tr></thead><tbody>${bRows}</tbody></table></div>
          </section>`;
        }
      } else {
        const readerBadge = items.length >= 2 ? `<span class="badge badge-pine">共同评论读者 ${fmtInt(res.common_readers_count)} 位</span>` : '';
        sharedHtml = res.shared_tags && res.shared_tags.length
          ? `<div class="cmp-shared"><strong>共同标签</strong>${res.shared_tags.map((t) => `<a class="tag-pill" href="${hrefFor('books', { tag: t })}">${esc(t)}</a>`).join('')}${readerBadge}</div>`
          : `<div class="cmp-shared"><strong>共同标签</strong><span>这 ${items.length} 部作品没有共同标签</span>${readerBadge}</div>`;
        headHtml = items.map((it) => {
          const b = it.book;
          return `<th><div class="cmp-book">${coverHtml(b)}<div class="cmp-head-main"><a class="cmp-head-title" href="#/book/${Number(b.bookId)}">《${esc(b.title || '无书名')}》</a><div class="cmp-head-sub">${esc(b.author || '佚名')}</div><button type="button" class="cmp-remove" data-action="compare-remove" data-type="books" data-id="${Number(b.bookId)}">移除</button></div></div></th>`;
        }).join('');
        const defs = [
          ['站点评分', (b) => Number(b.book.score) > 0 ? Number(b.book.score) : null, (v) => v == null ? '<span class="muted">暂无评分</span>' : `<span class="big">${Number(v).toFixed(1)}</span><small> / 10</small>`, 'max'],
          ['评分人数', (b) => Number(b.book.scorerCount) || 0, (v) => `${fmtInt(v)} 人`, 'max'],
          ['读者书评数', (b) => Number(b.stats && b.stats.comment_count) || 0, (v) => `<span class="big">${fmtInt(v)}</span><small> 条</small>`, 'max'],
          ['书评均分', (b) => b.stats && b.stats.avg_comment_score != null ? Number(b.stats.avg_comment_score) : null, (v) => v == null ? EMPTY : `<span class="big">${Number(v).toFixed(2)}</span><small> / 5</small>`, 'max'],
          ['书评好评率', (b) => b.stats && b.stats.positive_rate != null ? Number(b.stats.positive_rate) : null, (v) => v == null ? EMPTY : `<span class="big">${fmtPct(v)}</span>`, 'max'],
          ['书评获赞', (b) => b.stats && b.stats.praise_sum != null ? Number(b.stats.praise_sum) : null, (v) => v == null ? EMPTY : fmtInt(v), 'max'],
          ['书评回复', (b) => b.stats && b.stats.reply_sum != null ? Number(b.stats.reply_sum) : null, (v) => v == null ? EMPTY : fmtInt(v), 'max'],
          ['作品字数', (b) => Number(b.book.countWord) > 0 ? Number(b.book.countWord) : null, (v) => v == null ? EMPTY : fmtWords(v), 'max'],
          ['连载状态', (b) => b.book.status, (v) => statusBadge(v), ''],
          ['作者', (b) => b.book.author || '佚名', (v) => v === '佚名' ? '<span class="muted">原档案未记录</span>' : `<a class="link" href="${hrefFor('books', { author_exact: v })}">${esc(v)}</a>`, ''],
          ['题材标签', (b) => (b.tags_list || []).join('、') || '—', (v, it) => `<div class="cmp-tag-list">${(it.tags_list || []).length ? it.tags_list.slice(0, 10).map((t) => tagPill(t, true)).join('') + (it.tags_list.length > 10 ? `<span class="tag-pill is-more">+${it.tags_list.length - 10}</span>` : '') : '<span class="muted">—</span>'}</div>`, ''],
          ['最近更新', (b) => b.book.updateAt, (v) => esc(fmtDateDay(v))],
          ['首条书评', (b) => b.stats && b.stats.first_comment_at, (v) => esc(fmtDate(v))],
          ['最近书评', (b) => b.stats && b.stats.last_comment_at, (v) => esc(fmtDate(v))],
        ];
        rowsHtml = buildCompareRows(defs, items);
      }
    }

    view.innerHTML = `
      <div class="page-head">
        <div><div class="eyebrow">COMPARE · 对照阅览室</div><h1>对比台</h1><p>最多同时放入 4 项，逐行对照。数字项里更突出的值会用暖色标出；${isUsers ? '读者对比看的是阅读轨迹、共同书目与口味契合度。' : '作品对比看的是站点评分、读者口碑与共同读者数。'}</p></div>
        <div class="page-head-side"><span class="badge badge-pine">作品 ${compare.books.length}/4</span><span class="badge badge-amber">读者 ${compare.users.length}/4</span></div>
      </div>
      <div class="compare-tabs" role="tablist" aria-label="对比类型">
        <button type="button" role="tab" aria-selected="${!isUsers}" class="${!isUsers ? 'active' : ''}" data-action="compare-tab" data-tab="books">作品对比 <b>${compare.books.length}</b></button>
        <button type="button" role="tab" aria-selected="${isUsers}" class="${isUsers ? 'active' : ''}" data-action="compare-tab" data-tab="users">读者对比 <b>${compare.users.length}</b></button>
      </div>
      ${!ids.length ? compareEmptyHtml(tab) : `<div class="compare-toolbar"><div class="compare-toolbar-left"><a class="btn btn-sm btn-outline" href="${isUsers ? '#/users?sort=comments' : '#/books?sort=score&order=desc&rated_only=1'}">＋ 去${isUsers ? '读者名录' : '书库'}挑${isUsers ? '人' : '书'}</a><button type="button" class="btn btn-sm btn-ghost" data-action="compare-clear" data-type="${tab}">清空${isUsers ? '读者' : '作品'}对比</button></div>${comparePickerHtml(tab)}</div>${noteHtml}${sharedHtml}<div class="compare-wrap"><table class="compare-table"><thead><tr><th>对照项</th>${headHtml}</tr></thead><tbody>${rowsHtml}</tbody></table></div><div class="cmp-scroll-hint">表格较宽时可在框内左右滑动 · 再次点击“加入对比”可从任何列表加入</div>${extraHtml}`}`;
  }

  // ------------------------------------------------------------------ 我的书架
  async function renderShelf(token, params) {
    const tab = ['books', 'comments', 'users', 'history'].includes(params.tab) ? params.tab : 'books';
    let contentHtml = '';
    if (tab === 'books') {
      if (!shelf.books.length) {
        contentHtml = emptyHtml('书架还是空的', '在书库或作品详情页点击书签图标，把喜欢的旧书收进本机书架，支持导出为 Markdown 书单或 JSON 备份。', `<a class="btn btn-amber" href="#/books?sort=score&order=desc&rated_only=1">去书库逛逛 →</a>`);
      } else {
        const res = await api('/books/batch', { ids: shelf.books.join(',') });
        if (token !== state.seq) return;
        contentHtml = res.items.length
          ? `<div class="book-grid">${res.items.map(bookCard).join('')}</div>`
          : emptyHtml('未找到对应书目', '可能本地缓存已过时。');
      }
    } else if (tab === 'comments') {
      if (!shelf.comments.length) {
        contentHtml = emptyHtml('还没有收藏书评', '翻阅书评长河或作品详情页时，点击书评右下角「收藏」即可收录于此。', `<a class="btn btn-amber" href="#/comments?praise_min=50&len_min=300&sort=praise">去看高赞长评 →</a>`);
      } else {
        const res = await api('/comments/batch', { ids: shelf.comments.join(',') });
        if (token !== state.seq) return;
        contentHtml = res.items.length ? commentListHtml(res.items, { showBook: true }) : emptyHtml('未找到对应书评', '本地收藏编号未命中。');
      }
    } else if (tab === 'users') {
      if (!shelf.users.length) {
        contentHtml = emptyHtml('还没有关注读者', '在读者录或读者档案页点击书签图标，收藏与你口味相投的书评人。', `<a class="btn btn-amber" href="#/users?sort=comments">去读者录看看 →</a>`);
      } else {
        const res = await api('/users/batch', { ids: shelf.users.join(',') });
        if (token !== state.seq) return;
        contentHtml = res.items.length ? `<div class="user-grid">${res.items.map(userCard).join('')}</div>` : emptyHtml('未找到对应读者', '本地收藏编号未命中。');
      }
    } else {
      if (!shelf.history.length) {
        contentHtml = emptyHtml('暂无最近翻阅记录', '打开任意作品详情页后，这里会自动记住你最近浏览的 12 部作品。', `<a class="btn btn-outline" href="#/books">去书库翻书 →</a>`);
      } else {
        const res = await api('/books/batch', { ids: shelf.history.join(',') });
        if (token !== state.seq) return;
        contentHtml = res.items.length ? `<div class="book-grid">${res.items.map(bookCard).join('')}</div>` : emptyHtml('暂无记录', '去翻几本书吧。');
      }
    }

    view.innerHTML = `
      <div class="page-head">
        <div><div class="eyebrow">PERSONAL STUDY · 私人书房</div><h1>我的书架</h1><p>所有收藏与阅读足迹仅保存在本机浏览器中。可随时导出为 Markdown 书单留档，或导出/导入 JSON 备份跨浏览器迁移。</p></div>
        <div class="page-head-side">
          <button type="button" class="btn btn-sm btn-primary" data-action="shelf-export-md">导出 Markdown 书单</button>
          <button type="button" class="btn btn-sm btn-outline" data-action="shelf-export-json">导出 JSON 备份</button>
          <label class="btn btn-sm btn-outline" style="cursor:pointer">导入备份<input type="file" id="shelf-import-file" accept=".json,application/json" hidden></label>
        </div>
      </div>
      <div class="compare-tabs" role="tablist" aria-label="书架分类">
        <button type="button" role="tab" aria-selected="${tab === 'books'}" class="${tab === 'books' ? 'active' : ''}" data-action="shelf-tab" data-tab="books">收藏作品 <b>${shelf.books.length}</b></button>
        <button type="button" role="tab" aria-selected="${tab === 'comments'}" class="${tab === 'comments' ? 'active' : ''}" data-action="shelf-tab" data-tab="comments">收藏书评 <b>${shelf.comments.length}</b></button>
        <button type="button" role="tab" aria-selected="${tab === 'users'}" class="${tab === 'users' ? 'active' : ''}" data-action="shelf-tab" data-tab="users">关注读者 <b>${shelf.users.length}</b></button>
        <button type="button" role="tab" aria-selected="${tab === 'history'}" class="${tab === 'history' ? 'active' : ''}" data-action="shelf-tab" data-tab="history">最近翻阅 <b>${shelf.history.length}</b></button>
      </div>
      ${contentHtml}`;
    if (tab === 'comments') syncCommentClamps();
  }

  async function exportShelfMarkdown() {
    const lines = ['# 优书遗存 · 我的私人书单', '', `导出时间：${new Date().toLocaleString('zh-CN', { hour12: false })}`, ''];
    if (shelf.books.length) {
      const res = await api('/books/batch', { ids: shelf.books.join(',') });
      lines.push(`## 收藏作品（${res.items.length} 部）`, '');
      res.items.forEach((b, i) => {
        const scoreStr = Number(b.score) > 0 ? `站点 ${Number(b.score).toFixed(1)} 分` : '暂无评分';
        lines.push(`${i + 1}. **《${b.title || '无书名'}》** — ${b.author || '佚名'}（${scoreStr} · 书评 ${b.comment_count || 0} 条 · 均分 ${fmtAvg5(b.avg_comment_score)}/5）`);
      });
      lines.push('');
    }
    if (shelf.comments.length) {
      const res = await api('/comments/batch', { ids: shelf.comments.join(',') });
      lines.push(`## 收藏书评（${res.items.length} 条）`, '');
      res.items.forEach((c) => {
        lines.push(`### 《${c.bookTitle || '未知作品'}》 · ${c.userName || ('读者 #' + c.createrId)}（${c.score} 分 · 获赞 ${c.praiseCount}）`, '');
        lines.push(`> ${String(c.content || '').replace(/\n/g, '\n> ')}`, '');
      });
    }
    if (shelf.users.length) {
      const res = await api('/users/batch', { ids: shelf.users.join(',') });
      lines.push(`## 关注读者（${res.items.length} 位）`, '');
      res.items.forEach((u) => {
        lines.push(`- **${u.userName || ('读者 #' + u.id)}**（ID ${u.id} · ${u.comment_count} 条书评 · 均分 ${fmtAvg5(u.avg_comment_score)}/5）`);
      });
      lines.push('');
    }
    if (!shelf.books.length && !shelf.comments.length && !shelf.users.length) {
      toast('书架目前为空，先收藏几部作品或书评再导出吧');
      return;
    }
    downloadText('优书遗存-我的书单.md', lines.join('\n'), 'text/markdown;charset=utf-8');
    toast('已导出 Markdown 书单');
  }

  function exportShelfJson() {
    const payload = {
      app: '优书遗存',
      exportedAt: new Date().toISOString(),
      shelf: { books: shelf.books, comments: shelf.comments, users: shelf.users },
      compare: { books: compare.books, users: compare.users },
    };
    downloadText('优书遗存-书架备份.json', JSON.stringify(payload, null, 2), 'application/json;charset=utf-8');
    toast('已导出 JSON 备份');
  }

  // ------------------------------------------------------------------ 全局联想搜索
  function closeSuggest() {
    const box = $('#search-suggest');
    const inp = $('#global-q');
    if (box) box.hidden = true;
    if (inp) inp.setAttribute('aria-expanded', 'false');
    state.suggestIdx = -1;
  }
  async function runSuggest(q) {
    const seq = ++state.suggestSeq;
    try {
      const res = await api('/suggest', { q });
      if (seq !== state.suggestSeq) return;
      const box = $('#search-suggest');
      const inp = $('#global-q');
      if (!box || !inp || document.activeElement !== inp) return;
      const groups = [];
      if (res.books && res.books.length) {
        groups.push(`<div class="suggest-group"><div class="suggest-head">作品</div>${res.books.map((b) => `<a class="suggest-item" role="option" href="#/book/${Number(b.bookId)}"><span class="suggest-item-main"><strong>《${esc(b.title || '无书名')}》</strong><span class="suggest-item-sub">${esc(b.author || '佚名')}</span></span><span class="suggest-item-meta">${Number(b.score) > 0 ? Number(b.score).toFixed(1) + '分' : ''} · ${fmtInt(b.comment_count)}评</span></a>`).join('')}</div>`);
      }
      if (res.authors && res.authors.length) {
        groups.push(`<div class="suggest-group"><div class="suggest-head">作者</div>${res.authors.map((a) => `<a class="suggest-item" role="option" href="${hrefFor('books', { author_exact: a.author })}"><span class="suggest-item-main"><strong>${esc(a.author)}</strong></span><span class="suggest-item-meta">${fmtInt(a.book_count)} 部 · ${fmtInt(a.total_comments)} 评</span></a>`).join('')}</div>`);
      }
      if (res.tags && res.tags.length) {
        groups.push(`<div class="suggest-group"><div class="suggest-head">标签</div>${res.tags.map((t) => `<a class="suggest-item" role="option" href="${hrefFor('books', { tag: t.tag })}"><span class="suggest-item-main"><strong>#${esc(t.tag)}</strong></span><span class="suggest-item-meta">${fmtInt(t.book_count)} 部作品</span></a>`).join('')}</div>`);
      }
      if (res.users && res.users.length) {
        groups.push(`<div class="suggest-group"><div class="suggest-head">读者</div>${res.users.map((u) => `<a class="suggest-item" role="option" href="#/user/${Number(u.id)}"><span class="suggest-item-main"><strong>${esc(u.userName || ('读者 #' + u.id))}</strong></span><span class="suggest-item-meta">${fmtInt(u.comment_count)} 条书评</span></a>`).join('')}</div>`);
      }
      const foot = `<div class="suggest-foot"><a href="${hrefFor('books', { q })}">在书库搜“${esc(q)}”</a><a href="${hrefFor('comments', { q })}">在书评正文搜“${esc(q)}”</a></div>`;
      box.innerHTML = (groups.length ? groups.join('') : '<div class="empty-hint" style="padding:10px 12px">未直接命中，按回车展开全文检索</div>') + foot;
      box.hidden = false;
      inp.setAttribute('aria-expanded', 'true');
      state.suggestIdx = -1;
    } catch { /* 静默忽略 */ }
  }

  // ------------------------------------------------------------------ 事件
  function pickerAdd(type, id) {
    const arr = compare[type];
    if (arr.includes(id)) { toast('已经在对比台里了'); return; }
    if (arr.length >= 4) { toast('最多同时对比 4 项，请先在对比台移除一项'); return; }
    arr.push(id); saveCompare(); toast('已加入对比台');
  }
  function toggleCompare(type, id) {
    const arr = compare[type];
    const i = arr.indexOf(id);
    if (i >= 0) { arr.splice(i, 1); saveCompare(); toast('已从对比台移除'); }
    else {
      if (arr.length >= 4) { toast('最多同时对比 4 项，请先在对比台移除一项'); return; }
      arr.push(id); saveCompare(); toast('已加入对比台');
    }
    $$('[data-action="toggle-compare"]').forEach((btn) => {
      if (btn.dataset.type !== type) return;
      const on = arr.includes(Number(btn.dataset.id));
      btn.classList.toggle('is-added', on);
      btn.setAttribute('aria-pressed', String(on));
      btn.innerHTML = `${on ? iconCheck() : iconCompare()}<span>${on ? '已加入' : '加入对比'}</span>`;
    });
    if (state.route.name === 'compare') renderRoute(true);
  }
  function toggleShelf(type, rawId) {
    const key = type === 'comments' ? String(rawId) : Number(rawId);
    const arr = shelf[type];
    const i = arr.indexOf(key);
    const names = { books: '作品', comments: '书评', users: '读者' };
    if (i >= 0) {
      arr.splice(i, 1);
      saveShelf();
      toast(`已从书架移除该${names[type]}`);
    } else {
      if (arr.length >= 60) { toast(`每类最多收藏 60 项`); return; }
      arr.unshift(key);
      saveShelf();
      toast(`已收藏该${names[type]}到我的书架`);
    }
    $$('[data-action="toggle-shelf"]').forEach((btn) => {
      if (btn.dataset.type !== type) return;
      const bKey = type === 'comments' ? String(btn.dataset.id) : Number(btn.dataset.id);
      const on = arr.includes(bKey);
      btn.classList.toggle('is-saved', on);
      btn.setAttribute('aria-pressed', String(on));
      const compact = btn.classList.contains('icon-only');
      const labels = {
        books: on ? '已藏书架' : '收进书架',
        users: on ? '已关注' : '关注读者',
        comments: on ? '已收藏' : '收藏',
      };
      btn.setAttribute('title', labels[type]);
      if (!compact) {
        btn.innerHTML = `${iconBookmark()}<span>${labels[type]}</span>`;
      }
    });
    if (state.route.name === 'shelf') renderRoute(true);
  }

  async function runPickerSearch(q, type) {
    const seq = ++state.pickerSeq;
    const isUsers = type === 'users';
    try {
      const data = await api(isUsers ? '/users' : '/books', { q, page_size: 6, sort: 'comments' });
      if (seq !== state.pickerSeq) return;
      const box = $('#picker-results');
      if (!box) return;
      if (!data.items || !data.items.length) { box.innerHTML = '<span class="small muted">没有找到匹配项</span>'; return; }
      const arr = compare[type];
      box.innerHTML = data.items.map((it) => {
        if (isUsers) {
          const id = Number(it.id), added = arr.includes(id), disabled = added || arr.length >= 4;
          return `<button type="button" data-action="picker-add" data-type="users" data-id="${id}"${disabled ? ' disabled' : ''} title="${esc(it.userName || '')}">＋ ${esc(it.userName || ('读者 #' + id))}<small class="faint">${fmtInt(it.comment_count)} 评</small></button>`;
        }
        const id = Number(it.bookId), added = arr.includes(id), disabled = added || arr.length >= 4;
        return `<button type="button" data-action="picker-add" data-type="books" data-id="${id}"${disabled ? ' disabled' : ''} title="${esc(it.title || '')} · ${esc(it.author || '佚名')}">＋ 《${esc(it.title || '无书名')}》<small class="faint">${esc(it.author || '佚名')}</small></button>`;
      }).join('');
    } catch (err) {
      if (seq !== state.pickerSeq) return;
      const box = $('#picker-results');
      if (box) box.innerHTML = `<span class="small muted">${esc(err.message || '搜索失败')}</span>`;
    }
  }

  // 顶栏按钮事件：修复对比台按钮无响应 + 主题/字号/返回顶部
  const compareJump = $('#compare-jump');
  if (compareJump) {
    compareJump.addEventListener('click', () => {
      const targetTab = compare.books.length === 0 && compare.users.length > 0 ? 'users' : null;
      go('compare', targetTab ? { tab: targetTab } : {});
    });
  }
  const themeBtn = $('#btn-theme');
  if (themeBtn) {
    themeBtn.addEventListener('click', () => {
      const next = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
      applyTheme(next);
      toast(next === 'dark' ? '已切换至夜间墨韵主题' : '已切换至日间宣纸主题');
    });
  }
  const fontBtn = $('#btn-font-size');
  if (fontBtn) {
    fontBtn.addEventListener('click', () => {
      const cur = document.documentElement.dataset.font || 'sm';
      const next = FONT_STEPS[(FONT_STEPS.indexOf(cur) + 1) % FONT_STEPS.length];
      applyFont(next);
      toast(`书评字号：${FONT_LABELS[next]}`);
    });
  }
  const backTopBtn = $('#btn-back-top');
  if (backTopBtn) {
    const syncTop = () => backTopBtn.classList.toggle('show', window.scrollY > 420);
    window.addEventListener('scroll', syncTop, { passive: true });
    backTopBtn.addEventListener('click', () => window.scrollTo({ top: 0, behavior: 'smooth' }));
  }

  document.addEventListener('click', async (e) => {
    if (!e.target.closest('#global-search-wrap')) closeSuggest();
    const el = e.target.closest('[data-action]');
    if (!el) return;
    const action = el.dataset.action;
    if (action === 'toggle-compare') { e.preventDefault(); toggleCompare(el.dataset.type, Number(el.dataset.id)); }
    else if (action === 'toggle-shelf') { e.preventDefault(); toggleShelf(el.dataset.type, el.dataset.id); }
    else if (action === 'copy-comment') {
      e.preventDefault();
      const card = el.closest('.comment-card');
      const content = card && $('.comment-content', card);
      if (!content) return;
      const bTitle = card.dataset.bookTitle ? `《${card.dataset.bookTitle}》` : '';
      const header = [bTitle, card.dataset.userName || '', `${card.dataset.score || 0}分`].filter(Boolean).join(' · ');
      const payload = header ? `${header}\n${content.textContent}` : content.textContent;
      const ok = await copyToClipboard(payload);
      toast(ok ? '已复制书评正文到剪贴板' : '复制失败，请手动选中复制');
    }
    else if (action === 'expand-comment') {
      e.preventDefault();
      const card = el.closest('.comment-card');
      const content = card && $('.comment-content', card);
      if (!content) return;
      const collapsed = content.classList.toggle('is-clamped');
      el.setAttribute('aria-expanded', String(!collapsed));
      el.textContent = collapsed ? `展开全文（共 ${fmtInt(Number(content.dataset.charLen) || content.textContent.length)} 字）` : '收起全文';
    }
    else if (action === 'retry') { renderRoute(true); }
    else if (action === 'book-view') {
      const v = el.dataset.view === 'list' ? 'list' : 'cards';
      if (v !== state.bookView) { state.bookView = v; try { localStorage.setItem('ys.bookView', v); } catch { /* */ } renderRoute(true); }
    }
    else if (action === 'scroll-comments') { e.preventDefault(); const s = $('#comments-sec'); if (s) s.scrollIntoView({ behavior: 'smooth', block: 'start' }); }
    else if (action === 'compare-tab') { e.preventDefault(); go('compare', { tab: el.dataset.tab === 'users' ? 'users' : null }); }
    else if (action === 'compare-remove') { e.preventDefault(); const arr = compare[el.dataset.type]; const i = arr.indexOf(Number(el.dataset.id)); if (i >= 0) arr.splice(i, 1); saveCompare(); renderRoute(true); }
    else if (action === 'compare-clear') { e.preventDefault(); compare[el.dataset.type] = []; saveCompare(); renderRoute(true); }
    else if (action === 'picker-add') {
      e.preventDefault(); pickerAdd(el.dataset.type, Number(el.dataset.id));
      if (state.route.name === 'compare') renderRoute(true);
    }
    else if (action === 'wander-mode') { e.preventDefault(); loadWander(el.dataset.mode || 'classic'); }
    else if (action === 'wander-next') { e.preventDefault(); loadWander(state.wanderMode); }
    else if (action === 'shelf-tab') { e.preventDefault(); go('shelf', el.dataset.tab === 'books' ? {} : { tab: el.dataset.tab }); }
    else if (action === 'shelf-export-md') { e.preventDefault(); exportShelfMarkdown().catch(() => toast('导出失败')); }
    else if (action === 'shelf-export-json') { e.preventDefault(); exportShelfJson(); }
  });

  document.addEventListener('change', (e) => {
    if (e.target && e.target.id === 'shelf-import-file') {
      const file = e.target.files && e.target.files[0];
      if (!file) return;
      const reader = new FileReader();
      reader.onload = () => {
        try {
          const parsed = JSON.parse(String(reader.result || '{}'));
          const sh = parsed.shelf || parsed;
          if (Array.isArray(sh.books)) shelf.books = [...new Set([...sh.books.map(Number).filter(Number.isInteger), ...shelf.books])].slice(0, 60);
          if (Array.isArray(sh.users)) shelf.users = [...new Set([...sh.users.map(Number).filter(Number.isInteger), ...shelf.users])].slice(0, 60);
          if (Array.isArray(sh.comments)) shelf.comments = [...new Set([...sh.comments.map(String).filter(Boolean), ...shelf.comments])].slice(0, 60);
          saveShelf();
          toast('已从备份合并恢复书架');
          if (state.route.name === 'shelf') renderRoute(true);
        } catch {
          toast('备份文件格式无效，请选择优书遗存导出的 JSON');
        }
      };
      reader.readAsText(file);
    }
  });

  let pickerTimer = null;
  let suggestTimer = null;
  document.addEventListener('input', (e) => {
    const inp = e.target;
    if (!inp) return;
    if (inp.id === 'picker-q') {
      const q = inp.value.trim();
      clearTimeout(pickerTimer);
      if (!q) { const box = $('#picker-results'); if (box) box.innerHTML = ''; return; }
      pickerTimer = setTimeout(() => { if (document.body.contains(inp)) runPickerSearch(q, inp.dataset.pickerType || 'books'); }, 220);
    } else if (inp.id === 'global-q') {
      const q = inp.value.trim();
      clearTimeout(suggestTimer);
      if (!q) { closeSuggest(); return; }
      suggestTimer = setTimeout(() => runSuggest(q), 180);
    }
  });

  document.addEventListener('keydown', (e) => {
    const gq = $('#global-q');
    const tag = (e.target && e.target.tagName) || '';
    const inInput = tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || (e.target && e.target.isContentEditable);
    if (e.key === '/' && !inInput && !e.ctrlKey && !e.metaKey && !e.altKey) {
      if (gq) { e.preventDefault(); gq.focus(); gq.select(); }
      return;
    }
    const box = $('#search-suggest');
    if (e.key === 'Escape') {
      if (box && !box.hidden) { closeSuggest(); e.preventDefault(); }
      else if (document.activeElement === gq) gq.blur();
      return;
    }
    if (document.activeElement === gq && box && !box.hidden) {
      const items = $$('.suggest-item', box);
      if (!items.length) return;
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        e.preventDefault();
        state.suggestIdx = e.key === 'ArrowDown'
          ? (state.suggestIdx + 1) % items.length
          : (state.suggestIdx <= 0 ? items.length - 1 : state.suggestIdx - 1);
        items.forEach((it, idx) => it.classList.toggle('is-active', idx === state.suggestIdx));
        items[state.suggestIdx].scrollIntoView({ block: 'nearest' });
      } else if (e.key === 'Enter' && state.suggestIdx >= 0 && items[state.suggestIdx]) {
        e.preventDefault();
        location.hash = items[state.suggestIdx].getAttribute('href');
        closeSuggest();
      }
    }
  });

  function cleanForm(fd) {
    const out = {};
    for (const [k, v] of fd.entries()) { const s = String(v).trim(); if (s !== '') out[k] = s; }
    return out;
  }
  document.addEventListener('submit', (e) => {
    const gs = e.target.closest('#global-search');
    if (gs) {
      e.preventDefault();
      closeSuggest();
      const q = String(new FormData(gs).get('q') || '').trim();
      go('books', q ? { q } : {});
      return;
    }
    const form = e.target.closest('form[data-form]');
    if (!form) return;
    e.preventDefault();
    const kind = form.dataset.form;
    const data = cleanForm(new FormData(form));
    if (kind === 'books') {
      const p = { ...data };
      if (p.tag_input !== undefined) {
        const list = p.tag_input.split(/[,，]/).map((s) => s.trim()).filter(Boolean).slice(0, 5);
        delete p.tag_input;
        if (list.length === 1) p.tag = list[0];
        else if (list.length > 1) p.tags = list.join(',');
      }
      if (p.sortkey) { const [s, o] = p.sortkey.split('|'); delete p.sortkey; if (s) p.sort = s; if (o) p.order = o; }
      if (p.ui_words_min !== undefined) { const n = Number(p.ui_words_min); delete p.ui_words_min; if (Number.isFinite(n)) p.words_min = String(Math.max(0, Math.round(n * 10000))); }
      if (p.ui_words_max !== undefined) { const n = Number(p.ui_words_max); delete p.ui_words_max; if (Number.isFinite(n)) p.words_max = String(Math.max(0, Math.round(n * 10000))); }
      go('books', p);
    }
    else if (kind === 'book-comments') {
      const id = form.dataset.bookId;
      const p = {};
      if (data.csort && data.csort !== 'newest') p.csort = data.csort;
      if (data.cscore) p.cscore = data.cscore;
      if (data.cq) p.cq = data.cq;
      go('book', p, [id]);
    }
    else if (kind === 'user-comments') {
      const id = form.dataset.userId;
      const p = {};
      if (data.usort && data.usort !== 'newest') p.usort = data.usort;
      if (data.uscore) p.uscore = data.uscore;
      if (data.uq) p.uq = data.uq;
      go('user', p, [id]);
    }
    else if (kind === 'comments' || kind === 'users' || kind === 'tags' || kind === 'authors') {
      go(kind, data);
    }
    else if (kind === 'jump') {
      const pages = Math.max(1, Number(form.dataset.pages) || 1);
      let val = parseInt(data.p, 10);
      if (!Number.isFinite(val)) return;
      val = Math.max(1, Math.min(pages, val));
      const param = form.dataset.param || 'page';
      const p = { ...state.route.params };
      if (val <= 1) delete p[param]; else p[param] = String(val);
      go(state.route.name, p, state.route.rest);
    }
  });

  // ------------------------------------------------------------------ 路由渲染
  function loadingText(route) {
    if (route.name === 'comments') return route.params.q || route.params.book_title || route.params.reader ? '正在逐条检索书评…' : '正在翻阅书评长河…';
    if (route.name === 'book') return '正在翻开作品档案…';
    if (route.name === 'user') return '正在整理读者档案…';
    if (route.name === 'books') return '正在核对书目…';
    if (route.name === 'tags') return '正在整理题材标签…';
    if (route.name === 'authors') return '正在清点作者索引…';
    if (route.name === 'compare') return '正在摆开对照表…';
    if (route.name === 'shelf') return '正在打开我的书架…';
    return '正在整理档案…';
  }
  async function renderRoute(silent = false) {
    const route = parseRoute();
    const prev = state.lastRoute;
    state.route = route;
    state.lastRoute = route;
    const token = ++state.seq;
    state.pickerSeq++;
    updateChrome(route);
    if (route.name === 'home') {
      if (!state.meta) return;
      renderHome(token);
    } else {
      if (!silent) {
        const skelKind = route.name === 'books' ? 'books' : (route.name === 'comments' ? 'comments' : 'spinner');
        view.innerHTML = loadingHtml(loadingText(route), skelKind);
      }
      try {
        if (route.name === 'books') await renderBooks(token, route.params);
        else if (route.name === 'book') {
          const id = route.rest[0];
          if (!/^[0-9]+$/.test(id || '')) throw new Error('作品编号无效。');
          await renderBook(token, id, route.params);
        }
        else if (route.name === 'comments') await renderComments(token, route.params);
        else if (route.name === 'users') await renderUsers(token, route.params);
        else if (route.name === 'user') {
          const id = route.rest[0];
          if (!/^[0-9]+$/.test(id || '')) throw new Error('读者编号无效。');
          await renderUser(token, id, route.params);
        }
        else if (route.name === 'tags') await renderTags(token, route.params);
        else if (route.name === 'authors') await renderAuthors(token, route.params);
        else if (route.name === 'compare') await renderCompare(token, route.params);
        else if (route.name === 'shelf') await renderShelf(token, route.params);
        else throw new Error('没有这个页面，可能是链接写错了。');
      } catch (err) {
        if (token !== state.seq) return;
        view.innerHTML = errorHtml(err);
      }
    }
    if (token !== state.seq) return;
    const sameBook = route.name === 'book' && prev && prev.name === 'book' && prev.rest[0] === route.rest[0] && (route.params.cpage || route.params.csort || route.params.cscore || route.params.cq || prev.params.cscore);
    const sameUser = route.name === 'user' && prev && prev.name === 'user' && prev.rest[0] === route.rest[0] && (route.params.upage || route.params.usort || route.params.uscore || route.params.uq || prev.params.uscore);
    if (sameBook) { const s = $('#comments-sec'); if (s) s.scrollIntoView({ block: 'start' }); }
    else if (sameUser) { const s = $('#user-comments'); if (s) s.scrollIntoView({ block: 'start' }); }
    else window.scrollTo({ top: 0, behavior: 'auto' });
  }

  async function boot() {
    try {
      const [meta, tags] = await Promise.all([api('/meta'), api('/tags', { all: 1 })]);
      state.meta = meta;
      state.allTags = (tags.items || []).map((x) => x.tag).filter(Boolean);
      renderSideStats();
      updateCompareUi();
      updateShelfUi();
      window.addEventListener('hashchange', () => renderRoute());
      if (!location.hash) location.replace('#/home');
      await renderRoute();
    } catch (err) {
      view.innerHTML = errorHtml(err);
      const side = $('#side-stats');
      if (side) side.innerHTML = '<div class="side-card-label">馆藏速览</div><div class="side-card-note">未能读取馆藏信息</div>';
    }
  }

  // 页面打开期间持有一条 SSE 连接：关闭标签页 / 浏览器后连接断开，服务端延迟 2 秒自动退出。
  function connectPresence() {
    if (!window.EventSource) return;
    const id = window.crypto && typeof window.crypto.randomUUID === 'function'
      ? window.crypto.randomUUID()
      : `${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}`;
    const source = new EventSource(`/api/presence?id=${encodeURIComponent(id)}`);
    source.onopen = () => { document.documentElement.dataset.readerPresence = 'online'; };
    window.addEventListener('pagehide', () => {
      delete document.documentElement.dataset.readerPresence;
      source.close();
    }, { once: true });
  }
  connectPresence();

  const exitBtn = $('#btn-exit-app');
  if (exitBtn) {
    exitBtn.addEventListener('click', async () => {
      exitBtn.disabled = true;
      exitBtn.textContent = '正在退出…';
      try {
        await fetch('/api/shutdown', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' });
      } catch { /* 服务退出时连接可能被直接关闭 */ }
      setTimeout(() => {
        document.body.innerHTML = '<main class="exit-screen"><div class="exit-kicker">优书遗存</div><h1>阅读器已退出</h1><p>本地服务已经停止，可以关闭这个页面。</p></main>';
      }, 300);
    });
  }

  boot();
})();
