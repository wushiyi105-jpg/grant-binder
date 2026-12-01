# UI 证据

本仓 16 张真实浏览器截图 + 1 段真实浏览器录屏 GIF，均由 Playwright 驱动本机 Microsoft Edge（Chromium）无头窗口，按 CSS 视口尺寸截取。页面连接的是本仓 `data/grant-binder.db`，不是静态效果图。逐张的 HTTP 状态、视口和 `scrollWidth` 记录在 `assets/shots-metrics.json`。

2026-12-01 随 `v0.1.4` 证据补件重新截取全部 16 张，页脚与版本徽标均为 `v0.1.4`；16 张的 `scrollWidth` 均等于视口宽度。`v0.1.3` 是包级 mypy 工程补丁，`v0.1.4` 只补设置页证据与回归测试，业务代码不变。409 截图使用真实 `POST /app/application/edit`，提交过期的 `base_revision=0`，数据库当前为 r3，页面未覆盖任何内容。

| 文件 | 视口 | 页面 | 说明 |
| --- | --- | --- | --- |
| `assets/shots/01-landing-1280.png` | 1280×900 | 落地页 | 当前申请、截止 21 天、7/3/2/2、目录预览 |
| `assets/shots/02-workbench-1280.png` | 1280×900 | 申报总览 | 分组条款、实际提交目录、行动清单 |
| `assets/shots/03-requirements-1280.png` | 1280×900 | 条款与缺件 | 8 条、2 缺件、2 待核实、1 无负责人 |
| `assets/shots/04-requirement-1280.png` | 1280×900 | 条款详情 A02 | 原文依据、附件、待核实原因、负责人、确认 |
| `assets/shots/05-check-1280.png` | 1280×900 | 核验单 | 快照、核验章、实际目录、CSV/MD/ZIP 下载 |
| `assets/shots/06-calls-1280.png` | 1280×900 | 通知版本 | v2 当前、v1 归档、各自截止与条款数 |
| `assets/shots/07-versions-1280.png` | 1280×900 | 版本差异 | A02 截止变化、A07/A08 新增、3 项受影响 |
| `assets/shots/08-workbench-768.png` | 768×900 | 申报总览 | 平板单栏，导航横向 |
| `assets/shots/09-workbench-390.png` | 390×900 | 申报总览 | 手机单列，四指标折成两行 |
| `assets/shots/10-check-390.png` | 390×900 | 核验单 | 手机核验章、摘要、目录横滑 |
| `assets/shots/11-404-390.png` | 390×900 | 404 | 手机错误页 |
| `assets/shots/12-workbench-360.png` | 360×900 | 申报总览 | 360 窄屏，标题折行，无横向溢出 |
| `assets/shots/13-conflict-409-1280.png` | 1280×900 | 409 | 过期 `base_revision=0` 提交，真实收到 409，数据库当前 r3 |
| `assets/shots/14-settings-saved-1280.png` | 1280×900 | 设置 | 真实 POST 303 后显示“设置已保存。”，显示名/单位/时区回填 |
| `assets/shots/15-settings-390.png` | 390×900 | 设置 | 刷新后仍为 `本机用户` / `件` / `Asia/Shanghai`，单列无横溢 |
| `assets/shots/16-settings-refreshed-1280.png` | 1280×900 | 设置 | 去掉 `saved=1` 后重新打开，成功提示消失、保存值仍在 |
| `assets/demo.gif` | 960×600 | 主流程 | 真实浏览器录屏，11.5 秒：落地 → 总览 → 条款 → v2 → 核验 → 差异 |

## 已核对的交互

- 落地页、总览、条款详情、核验页读取同一 SQLite 档案；计数与 `check.json`、manifest CSV 一致。
- 条款上传真实 `.txt` 后，附件 SHA-256 变化，状态从「缺件」进入「待核实」；再由人工确认后进入「齐套」（测试覆盖）。
- 旧页面提交 409，页面显示数据库当前 r3，且申请名没有被旧页面覆盖。
- 设置页真实 `POST /app/settings` 返回 303 到 `?saved=1`，页面显示“设置已保存。”；去掉查询参数后重新打开，`本机用户` / `件` / `Asia/Shanghai` 仍在，成功提示消失。逐字段记录见 `docs/SETTINGS-SAVE-EVIDENCE.json`。
- 1280/768/390/360 的 `document.documentElement.scrollWidth` 等于视口宽度；表格在自身容器横向滚动，不撑破页面。
- 核验页目录表改为全宽后，材料名称、状态、目录、文件、说明五列均可读，不再逐字换行。

## 未覆盖

- 真实用户试用、真实模型 Key、弱网、手机键盘展开、打印纸张实测尚未进行。
- 截图是 Chromium 内核 Edge；Safari/Firefox 未测。
- 409 截图的数据库当前 r3；提交的是过期 `base_revision=0`，没有产生写操作。
