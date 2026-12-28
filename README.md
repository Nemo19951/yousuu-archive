# 优书遗存 · 离线书评档案馆

> 把 174 万条读者意见，摊开来读。

![优书遗存首页](docs/screenshots/home.png)

**优书遗存**把 GitHub 上公开的优书网 SQLite 归档（2024-07-19 快照）整理成带索引的只读数据库，用 zstd 压缩发行，并配了一个完全离线的中文阅读界面。你可以逐层翻看书库、书评、读者、标签与作者，按分数、字数、日期、获赞数和多标签交叉筛选，也可以把最多 4 部作品或 4 位读者并排对照，或把喜欢的作品、书评和读者收进本地书架。

Windows 用户双击 `dist/onefile/优书遗存.exe`（单文件）或 `dist/onedir/优书遗存/优书遗存.exe`（目录版）即可运行，不需要安装 Python，也不需要联网。

---

## 直接使用

| 项目 | 说明 |
| --- | --- |
| 发行版 | `dist/onefile/优书遗存.exe`（单文件，数据库、网页、元数据全部内嵌） |
| 目录版 | `dist/onedir/优书遗存/优书遗存.exe`（不重复解包自身，热启动更快） |
| 系统 | Windows 10 / 11 x64（使用系统默认浏览器打开本地界面；实测 Edge、Firefox、Chrome 均可） |
| 启动与退出 | 双击 exe，解压就绪后自动在默认浏览器打开本地页面；**关闭最后一个阅读标签页约 2 秒后服务自动退出**，也可点左下角「退出阅读器」立即退出 |
| 联网 | 页面、样式、脚本和数据库全在本地，不发起外部请求 |
| 数据规模 | 313,659 部作品 · 1,743,375 条书评 · 81,511 位读者 · 2,617 个标签 · 225,384 位作者 |

> exe 没有商业代码签名，Windows SmartScreen 首次可能弹出提示。需要核对来源时，比对下文「发行产物校验值」的 SHA256。
>
> 发行包内嵌压缩后的 `yousuu_reader.sqlite.zst`（366.7 MiB）。首次启动时，程序在 **exe 所在目录**（源码运行则在项目根目录）流式解压出 1,095,680,000 字节的 SQLite 文件，并校验字节数与 SHA256。之后每次启动直接复用缓存，不再重复解压。缓存文件名为 `yousuu_reader.sqlite.<压缩包 SHA256 前 16 位>.sqlite`，不写入 C 盘 `%LOCALAPPDATA%`（仅在设置环境变量 `YOUSHU_CACHE_DIR` 时改写位置）。主程序所在目录因此需要可写，并预留约 1.1 GB 空间。单文件版运行时还会在工作目录下展开约 400 MB 的 `_MEI*` 临时目录，正常退出后自动删除。

**源码直接运行（开发 / 免打包）：**

若从 GitHub 克隆源码，请先从 Release 下载 `yousuu_reader.sqlite.zst` 放入 `data/` 目录（或自行运行 `scripts/build_database.py` 构建）。

```bash
python app/server.py
# 只启动服务不自动开窗口（页面关闭后仍会自动退出）
python app/server.py --no-browser --port 8877 --verbose
# 开发或自动化测试：页面全部关闭后保持服务运行
python app/server.py --no-browser --stay-alive --port 8877 --verbose
```

源码运行需要 Python 3.12 和 `zstandard`（其余仅用标准库；打包后的 exe 已内含 `zstandard`）。常用参数：

- `--port N`：固定监听端口，默认 `0` 自动分配空闲端口。
- `--host H`：监听地址，默认 `127.0.0.1`，只对本机开放。
- `--no-browser`：不自动打开浏览器，且不启动 30 秒无页面自动退出计时。
- `--stay-alive`：页面全部关闭后保持服务运行，直到点击「退出阅读器」、调用 `POST /api/shutdown` 或按 `Ctrl+C`。
- `--db PATH`、`--meta PATH`：指定其他数据库或元数据文件；`--db` 同时支持 `.sqlite` 与 `.zst`。
- `--verbose`：输出每条 HTTP 请求日志。

**浏览器地址：** 源码运行时终端会打印 `http://127.0.0.1:<port>/`；打包 exe 会自动用默认浏览器打开该地址。前端使用 hash 路由，支持书签与前进后退。

---

## 功能一览

### 总览与阅读控制

![夜间墨韵主题首页](docs/screenshots/home-dark.png)

- 馆藏总览：作品、书评、读者、标签四项汇总，历年书评柱状图，书库站点评分分布，读者打分分布，以及热门作品、高产读者、高评论作者与热门标签榜单。
- **档案漫游 · 手气不错**：首页提供「经典佳作」「冷门遗珠」「争议之作」「随缘一册」4 个维度随机抽书，并展示一条代表高赞书评，可一键换一本或进入作品详情。
- **全局实时联想搜索**：顶栏搜索框支持 `/` 快捷键聚焦、`↑/↓` 选择、`Esc` 关闭，输入后即时按作品、作者、标签、读者分组联想；直接回车跳转书库筛选。
- **日夜主题与字号调节**：顶栏提供「日间宣纸 / 夜间墨韵」主题切换和三档书评字号调节，右下角提供返回顶部按钮，偏好保存在本地浏览器。
- **页面关闭自动退出**：页面通过 SSE 与本地服务保持心跳。关闭最后一个阅读标签页约 2 秒后服务自动退出并清理临时目录；刷新页面或多个标签页仅关其一时不会误退出。`POST /api/shutdown` 校验 `Origin` / `Referer` / `Sec-Fetch-Site`，拦截跨站恶意关闭请求。

### 书库与作品

![书库](docs/screenshots/books.png)

- 支持卡片与列表双视图、每页条数切换，以及关键词、作者、单标签与**多标签交叉筛选**（最多同时选 5 个标签）、连载状态筛选。
- 「更多筛选条件」支持精确书名包含、站点评分区间、评分人数区间、书评数量区间、篇幅（万字）区间、**浮点书评均分区间**（如 `3.5`–`5.0`）、只看有评分作品。
- 作品详情展示装饰性书封、作者、状态、标签、站点评分、读者书评数、书评均分（5 分制）、好评率、累计获赞、累计回复、篇幅字数、打分分布、**年度书评趋势柱图**、首末书评日期及作者作品列表。
- 详情页支持一键「收进书架」「加入对比」，并可通过 `book_id` 精确跳转到书评长河；页内书评支持星级芯片筛选、关键词检索、按最新 / 最早 / 获赞 / 回复 / 打分排序，以及展开原始字段。

![作品详情](docs/screenshots/book-detail.png)

### 书评长河

![书评长河](docs/screenshots/comments.png)

- 174 万条书评全量分页；支持正文关键词检索（命中词自动高亮）、按书名或精确 `book_id` 限定、按读者名、打分、**最低获赞数**、北京时间发布日期区间、正文字符数区间筛选，按最新 / 最早 / 获赞 / 回复 / 打分排序。
- 从作品详情进入时显示精确作品限定横幅，避免同名作品书评混入。
- 每条书评支持长评自动折叠展开、一键复制正文、收进书架，以及展开全部原始字段（含精华、屏蔽、评审等标记）。

### 读者与作者

![读者详情](docs/screenshots/reader.png)

- 读者名录：按书评数、平均打分、好评率、获赞、被回复、评论作品数、长评数、最近 / 最早活跃排序；可按昵称、书评数下限筛选；支持加入对比或关注。
- 读者详情：头像印记、活跃时间跨度、汇总指标、年度书评轨迹、打分偏好分布、**常读题材标签 Top 12**、评论最多的作者，以及其全部书评（支持页内星级芯片筛选、关键词检索与排序）。
- 作者索引：按评论数、作品数、平均站点评分、累计评分人数、累计字数、名字排序；支持精确作者名匹配（保留原始空格）；点击直达该作者作品列表。

### 我的书架

![我的书架](docs/screenshots/shelf.png)

- 私人书房（`#/shelf`）保存你在本地浏览器中收藏的作品、收藏的书评、关注的读者，以及最近翻阅的 12 部作品。
- 支持一键导出为 Markdown 书单，或导出 / 导入 JSON 备份文件用于跨浏览器迁移。

### 标签与对比台

- 标签志：展示 2,617 个标签的关联作品数、有评分作品数、平均站点评分、评分人数、累计书评与平均书评均分；点击标签直达书库筛选。
- 对比台：最多并排对照 4 部作品或 4 位读者，数值突出项高亮标出；**作品对比新增「共同评论读者数」**与共同标签；**读者对比新增「共同评论作品矩阵」与「品味一致度」**；支持现场搜索添加、移除与清空。

![作品对比](docs/screenshots/compare.png)
![读者对比](docs/screenshots/compare-readers.png)

---

## 发行产物校验值

最新构建产物（v1.4.0，2026-12-28）。目录版与单文件版均已通过 `tests/test_exe.py` 的冷启动解压、接口、静态资源与优雅退出自检，源码版通过 `tests/test_api_regression.py`、`tests/test_ui_e2e.py` 与 `tests/test_page_close.py --source` 全量验收：

| 文件 / 目录 | 大小 | SHA256 |
| --- | --- | --- |
| `dist/onefile/优书遗存.exe` | 393,880,952 B（375.6 MiB） | `a9a827b0d84e5b36d9acc35d5723be088089bb7d10268fd783b2d5407c11e780` |
| `dist/onedir/优书遗存/优书遗存.exe` | 1,993,139 B（1.9 MiB） | `462bd466bd1846d9e577a464fe6f8ceef6f6cdb72999954b8b6eb3d702be323b` |
| `dist/onedir/优书遗存/` 整目录 | 406,439,718 B（387.6 MiB，29 个文件） | 需与 `_internal/` 一起分发 |
| `data/yousuu_reader.sqlite.zst` | 384,528,743 B（366.7 MiB） | `2a37a02b4e56ecd686e3b195690761e51194cf228fc9721f46399b1b46ffea54` |
| `data/archive_meta.json` | 17,254 B | `c43f1303f94d95e93aa9b8d59a1daa3a10d930d7c0658615a875c4b18f2abffb` |
| 解压后 SQLite（运行期缓存） | 1,095,680,000 B（1044.9 MiB） | `2a0219ed0c588762136fdc0413902296a5447fc6b2afe111a3de77b131b587c4` |

> GitHub 仓库不提交超过 100 MiB 的二进制大文件。`优书遗存.exe` 与 `yousuu_reader.sqlite.zst` 请在本仓库的 GitHub Releases 页面下载。

数据库由 1,044.9 MiB 压缩至 366.7 MiB（zstd level 12，体积减少 64.9%）。本机冷启动自检实测（空缓存解压校验至 HTTP 就绪）：单文件版约 8.5 秒，目录版约 5.7 秒；已有缓存后目录版约 1 秒就绪。两个主程序的 Windows 完整性标签均设为 Medium，避免在受限目录中无法唤起默认浏览器。

后端通过启动预加载 81,511 条读者索引到内存、复用线程本地只读 SQLite 连接以及优化排序与计数快路径，高频列表查询在热缓存下均落在 3–16 ms（如 `GET /api/books?sort=score` 中位数 4.3 ms，`GET /api/comments?score=5` 中位数 3.3 ms）。

---

## 数据口径

- **快照范围**：书评时间覆盖 `2011-01-19 11:55:13 UTC` 至 `2024-07-19 05:49:39 UTC`。界面展示时间、年度统计与日期区间筛选均按北京时间（UTC+8）计算。
- **站点评分**：10 分制，来自原始 `books.score`。35,841 部作品有评分；其余 277,818 部显示 `—`，不按 0 分参与均值、排序或分布。
- **书评均分**：5 分制，按 `comments.score` 计算，统计 1,743,375 条有归属书评；`0` 分只在打分分布中单列，不计入 1–5 分均分。
- **好评率**：4–5 分书评占全部书评（含 0 分）的比例。全库总体为 42.4%（`396,693 + 338,166` / `1,743,375`）。
- **字数**：作品详情同时展示规范化篇幅（`countWord`，用于排序和对比）与原始字数，全库累计约 2,835 亿字。
- **读者与作者**：81,511 位读者均有至少一条书评；225,384 位作者按作者名聚合。读者原始头像 ID 原样保留，界面用首字生成头像印记。
- **书评正文关键词**：采用 SQLite `LIKE` 子串匹配，不是分词全文检索；冷缓存首次全表扫描约 1–3 秒，之后更快；不支持正则或布尔语法。
- **标签**：从作品 `tags` 字段拆分归一去重，共 595,971 条作品–标签关联，少量历史格式异常标签保留归档原貌。
- **空值与极端值**：原始空字段显示为空或 `—`，筛选时不把空值当作 0；极端值保留原始记录不做篡改。

---

## 数据库结构与体量

`data/yousuu_reader.sqlite`（发行时压缩为 `data/yousuu_reader.sqlite.zst`）在原始 3 张表全部行与字段原样保留的基础上，补充派生列、索引和汇总表。读库时使用 `mode=ro&immutable=1` 并启用 `query_only`，程序不修改数据库文件。

| 表 | 行数 | 说明 |
| --- | ---: | --- |
| `books` | 313,659 | 作品主表（`bookId` 主键、状态、标签文本、站点评分、评分人数、书名、字数、作者、封面占位、更新时间、caseId） |
| `comments` | 1,743,375 | 书评主表（`_id` 主键、`bookId`、`createrId`、正文、时间、评分、获赞、回复、原始标记及派生列 `created_ts`） |
| `users` | 81,511 | 读者主表（`id`、`avatarId`、`userName`） |
| `book_tags` | 595,971 | 作品–标签关联 |
| `book_stats` | 121,394 | 有书评作品的派生统计（书评数、均分、好评率、0–5 分分布、去重读者数、首末书评时间、获赞 / 回复合计、长评数） |
| `user_stats` | 81,511 | 每位读者的派生统计（书评数、均分、好评率、0–5 分分布、去重作品数、首末书评时间、获赞 / 回复合计、长评数） |
| `tag_stats` | 2,617 | 每个标签的派生统计 |
| `author_stats` | 225,384 | 按作者名聚合的派生统计 |
| `sqlite_stat1` | — | SQLite `ANALYZE` 查询计划统计 |

---

## 目录结构

```text
20261228-优书遗存/
├─ app/
│  ├─ server.py                  # 本地 HTTP 服务、只读 SQLite API、zstd 解压缓存与浏览器启动器
│  └─ web/                       # 离线前端（index.html / css/style.css / js/app.js / favicon.svg）
├─ assets/                       # Windows 图标 app.ico 与应用图标 PNG
├─ data/
│  ├─ archive_meta.json          # 归档元数据、压缩信息与首页图表数据
│  └─ yousuu_reader.sqlite.zst   # zstd 压缩归档库（366.7 MiB，发布于 GitHub Release）
├─ docs/screenshots/             # README 界面截图
├─ scripts/
│  ├─ build_database.py          # 从公开原始库构建阅读器数据库与 meta
│  ├─ build_exe.py               # PyInstaller 单文件 / 目录版打包脚本
│  └─ make_icon.py               # 生成 app.ico
├─ tests/
│  ├─ test_api_regression.py     # 后端接口回归、参数边界、安全校验与延迟基准测试
│  ├─ test_ui_e2e.py             # Playwright 端到端功能与移动端零溢出测试
│  ├─ ui_smoke.py                # 全站冒烟与桌面 / 平板 / 手机截图
│  ├─ test_exe.py                # 打包产物冷启动解压、接口与优雅退出自检
│  ├─ test_page_close.py         # 关最后标签页 / 刷新 / 多标签页的自动退出验收
│  ├─ test_default_cache.py      # 默认解压缓存落盘位置验收
│  └─ make_docs_shots.py         # 生成 docs/screenshots/ 文档截图
├─ requirements-build.txt        # PyInstaller / zstandard 构建依赖
└─ dist/                         # 本地打包输出目录（不入 Git，单文件 exe 发布于 GitHub Release）
```

---

## 重新构建与验证

### 1. 构建数据库

原始归档位于同级目录 `../20261228-优书网GitHub遗迹/yousuu.sqlite`（693,817,344 bytes，SHA256 `6c7bc6671a4600582eeb1db3c428cb0a4fa09443dd4ec56b3945a88c1a290a8f`）：

```bash
python scripts/build_database.py
python scripts/build_database.py --keep-raw          # 建库后保留未压缩 SQLite
python scripts/build_database.py --compress-only     # 只重压已有原始库并更新 meta
python scripts/build_database.py --level 15          # 调整 zstd 压缩等级（默认 12）
```

### 2. 构建 Windows 独立可执行文件

需要 Python 3.12 + PyInstaller + zstandard（见 `requirements-build.txt`）：

```bash
python scripts/build_exe.py            # dist/onefile/优书遗存.exe（单文件）
python scripts/build_exe.py --onedir   # dist/onedir/优书遗存/（目录版）
```

单文件版传入 `--runtime-tmpdir .`，把 PyInstaller 临时解压目录放在启动目录，避开受限环境无法写 `%TEMP%` 的问题。

### 3. 回归与验收测试

```bash
# 后端接口回归、安全校验与延迟基准
python tests/test_api_regression.py

# 打包产物冷启动与接口自检
python tests/test_exe.py               # 单文件版
python tests/test_exe.py --onedir      # 目录版

# 默认缓存落盘位置验收
python tests/test_default_cache.py

# 前端端到端 UI 与移动端零溢出验收（需要带 Playwright 的 Python）
python tests/test_ui_e2e.py

# 关闭页面自动退出验收
python tests/test_page_close.py --source
python tests/test_page_close.py --onedir
python tests/test_page_close.py --onefile
```

---

## 数据来源与使用说明

- 原始归档来自 GitHub 公开仓库 [`HeliumOctahelide/yousuu-database`](https://github.com/HeliumOctahelide/yousuu-database) 的 Release `yousuu.zip`（`yousuu.sqlite`，数据抓取于 2024-07）。该仓库没有附带许可证，上游书评、书名与作者信息的权利属于原作者与原平台。
- 本项目是独立的本地阅读工具，与优书网及上述仓库无隶属关系。归档仅用于个人离线阅读、检索与研究；公开再分发数据库或衍生内容前，请自行确认上游授权与合规要求。程序不含爬虫、不访问外网、不绕过任何访问控制。

---

## 已知取舍

- 书评正文关键词检索采用 `LIKE` 子串扫描而非 FTS5，换取更小体积与零分词偏差，冷缓存全表扫描为秒级。
- 书封为程序生成的占位风格书封，不抓取或嵌入外部封面图片。
- 站点评分缺失与真实低分严格区分，排序时未评分作品排在已评分作品之后。
- 字体使用系统回退栈（优先 Noto Serif SC / 宋体 / 霞鹜文楷等），不内嵌大体积字体文件。
- 我的书架、阅读足迹、对比台清单、日夜主题与字号偏好保存在浏览器 `localStorage` 中，不写入只读数据库；需要跨浏览器保留时可在「我的书架」导出 JSON 备份。
- 数据库以 zstd level 12 压缩存储，发行体积减少约 65%，首次启动需耗时数秒解压校验并占用约 1.1 GB 本地缓存空间。
