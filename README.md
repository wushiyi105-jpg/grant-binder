# Grant Binder

**申报材料册。把一份通知拆成版本、条件、负责人、附件和截止，最后生成一个真正能打开、能核对的提交目录。**

Grant Binder 处理的是申报截止前最具体的一刻：通知改过一版，旧确认还算不算；哪些条款只对首次申请或有合作单位的人生效；哪一个附件在计划提交日已经过期；缺件到底由谁补；点下“生成”之后，文件夹里到底有什么。

## 这次交付的真实样例

内置一份两版通知的真实档案：

- `CALL-MICRO-2027-V1`：2027 社区文化微光计划，通知 v1，截止 **2026-12-20 17:00 Asia/Shanghai**，6 条材料。
- `CALL-MICRO-2027-V2`：通知 v2，截止 **2026-12-22 17:00 Asia/Shanghai**，8 条材料；新增 A07 场地使用证明、A08 活动照片，A02 的单独截止从 12-18 提前到 12-16。
- 申请 `APP-MICRO-2027`：微光阅读社，首次申请、有合作单位、线上提交，计划 **2026-12-20 15:00 +08:00** 提交，申请版本 r3。

当前结论是可复算的：

> **7 项应提交：3 项齐套、2 项缺件、2 项待核实；1 项可选未交。**

其中 A02 在 v1 已确认，但 v2 改了截止，旧确认被标为「需复核」；A07 有真实附件，但有效期只到 2026-12-19，早于计划提交日，同时负责人为空；A04/A06 是真实缺件。不是用成功截图倒推出来的结果。

v0.1.5 又在这份真实档案上增加了四项只读 AI 能力：**复核判断、解释、四段式复核单、只读工具规划**。模型只能按 `application_context / blocking_items / item_context / submission_basis / finish` 五个只读工具推进；风险下限由领域层先算，模型不能降级。阻断档案的真实轨迹是 5 步，干净上下文是 2 步；复核单是可编辑的，旧页面保存冲突返回 409。

## 跑起来

```powershell
uv sync --locked
uv run python -m grant_binder seed
uv run python -m grant_binder web --port 8000
```

打开 `http://127.0.0.1:8000`。

- 数据库默认 `data/grant-binder.db`，环境变量 `GRANT_BINDER_DB` 可覆盖。
- 附件默认 `data/attachments`，环境变量 `GRANT_BINDER_ATTACHMENTS` 可覆盖。
- 设置默认 `data/settings.json`，密钥文件默认 `data/.settings.key`。

其他命令：

```powershell
uv run python -m grant_binder demo
uv run python -m grant_binder demo --json
uv run python -m grant_binder export --out-dir examples
uv run python -m grant_binder doctor
```

## 一条完整路径

1. **通知版本**：导入通知，保留 v1/v2；旧版只读，当前版由申请绑定。`/app/calls`、`/app/versions`。
2. **条件与适用性**：每条材料有 `requirement_type`（必备/条件必备/可选）、`applies_to`（全部/首次/续期/有合作单位）、单独截止、原文依据和位置。`/app/requirements`。
3. **负责人和附件**：条款可绑定负责人、上传原文件；附件有 SHA-256、核验状态、有效期；所有上传动作立即落盘。`/app/requirements/{id}`、`/app/attachments`。
4. **确认与版本冲突**：人工确认会创建新申请版本；另一个页面已经改过时返回 **409**，不覆盖。`/app/application/edit`。
5. **齐套核验**：按计划提交日判断缺件、待核实、可选未交、无负责人、旧确认 stale、条款截止早于提交日。`/app/checks`。
6. **实际提交目录**：核验单固定当时的申请版本和通知版本；生成编号文件夹、缺件/待核验说明、`manifest.json`、`submission-manifest.csv`、`submission-checklist.md` 和 ZIP。`/app/checks/{id}`。

## 真实产物

`examples/` 是当前数据库的 `CHK-MICRO-2027-R2` 快照导出的，不是手写样例：

- `submission-manifest.csv`：11 列逐项清单，含目录、文件、状态、说明。
- `submission-checklist.md`：人读的核对表与待处理项。
- `grant-binder-CHK-MICRO-2027-R2.zip`：可直接打开的提交目录；缺件也有 `_缺件说明.txt`，不会静默跳过。
- `check.json`：核验单摘要与计数。
- `SHA256SUMS.txt`：上述文件的 SHA-256。

同一核验单重复导出 ZIP 使用固定时间戳和固定条目顺序，字节一致；测试里对此有断言。

## 页面

| 页面 | 路径 | 用途 |
| --- | --- | --- |
| 落地页 | `/` | 当前申请、截止、缺件数、目录预览 |
| 申报总览 | `/app` | 四类计数、按材料段分组的条款、提交目录、行动清单 |
| 条款与缺件 | `/app/requirements` | 筛选、排序、逐项状态 |
| 条款详情 | `/app/requirements/{id}` | 原文、附件、负责人、确认、历史 |
| 附件档案 | `/app/attachments` | 真实文件、SHA-256、核验与有效期 |
| 通知版本 | `/app/calls`、`/app/calls/{id}` | v1/v2、导入草稿、切换当前版 |
| 版本差异 | `/app/versions` | 截止变化、新增条款、受影响项，旧确认保留 |
| 申请设置 | `/app/application` | 申请类型、合作单位、计划提交时间、409 冲突 |
| 核验记录 | `/app/checks`、`/app/checks/{id}` | 快照、核验章、目录、CSV/MD/ZIP |
| AI 读通知 | `/app/assistant` | 只生成待确认候选；不直接写正式档案 |
| AI 复核确认 | `/app/applications/{id}/review` | 列出会发送/不会发送，勾选后生成复核记录 |
| 复核单 | `/app/reviews/{id}` | 判断、解释、5 步内工具轨迹、可编辑四段复核单、Markdown 导出 |
| 旧版核对 | `/app/legacy` | v0.1.1 的 reqs/files 表格核对器仍可用 |
| 设置 | `/app/settings`、`/app/settings/ai` | 本机身份、时区、模型 Key 密文 |
| 帮助 | `/help` | 数据位置、恢复方式、边界 |
| 健康检查 | `/health` | 版本与真实计数 |

## AI 边界

AI 做两类只读工作。

**读通知**：从通知原文提出 `title / funder / version_label / deadline_* / requirements_text` 候选，每条标「待确认」，并保留用户原文。模型输出不直接落正式表；用户仍需在新建通知表单检查并提交。

**复核本申请**：只发送申请、通知、截止、计数、条款状态、负责人、附件数量与到期日、最近核验单 revision；不发送通知原文、`source_quote`、附件文件名/内容、申请备注、确认备注、联系人、API Key、Base URL 或本机路径。模型只能在五个只读工具内规划，最多 5 步；风险下限由领域层先算，模型不能降级；复核单的行动段由领域动作兜底，出现“可以直接提交”“已经齐套”等表述会被拦截。生成前有确认页，未勾选不生成记录；复核单是可编辑的，旧页面保存冲突返回 409。

未配置、鉴权失败、限流、超时、JSON 不合法时保留原文/确认页，用户可以手填或重试；不会用本地规则假装模型成功。模型 Key 用 Fernet 在本机加密保存，页面只显示末四位；保存设置不请求模型，测试连接才发一次最小请求。

**真实模型连接没有在本机用真实 Key 验证。** CI 不调用第三方模型；UI 证据使用本地 OpenAI 兼容测试桩，不是真实模型质量证据。这条只能由用户用自己的 Key 验证。

## 工程

FastAPI + Jinja2 + SQLite + SQLAlchemy 2.0 + Alembic + Pydantic + Typer，Python ≥3.10。

```powershell
uv run ruff check .
uv run ruff format --check grant_binder migrations tests
uv run --with mypy==1.18.2 mypy grant_binder
uv run pytest
uv run alembic upgrade head
```

- 分层：`domain/` 纯规则，`app/` 用例，`ports/` 契约，`adapters/` SQLite/HTTP，`iface/` Web/CLI。
- 数据库：新库 `alembic upgrade head`；旧 v0.1.1 库只有 `records` 时先 `stamp 0001` 再升级；`0002` 增加申报表，`0003` 增加独立复核表 `grant_reviews` 与 `ix_grant_reviews_application_id`；旧记录保留，测试 `tests/test_migrations.py` 覆盖。
- Web 与 CLI 共用同一 `app/service` 和同一套快照导出；页面、CSV、ZIP 不会各算一遍。
- `v0.1.3` 起 CI 跑包级 mypy；v0.1.5 为 21 个源文件 0 问题。CI 用 `--cov=grant_binder --cov-fail-under=75`，v0.1.5 本地为 **81.91%**；测试从 26 增至 **36 passed**。

## 已知边界

- 单机本地版，没有多用户登录和权限；身份、时区、模型配置存本机。
- 只核对已录条款和已上传附件，不替代原件、盖章页和申报系统的最终校验，也不构成法律意见。
- 真实用户试用、真实模型 Key、弱网、手机键盘展开尚未实测。
- AI 抽取质量取决于模型和原文；页面展示的是候选，不是已确认事实。
- AI 复核的风险下限、引用和工具边界有测试与 DOM 证据，但解释质量仍取决于模型；UI 证据使用本地测试桩，不能当成真实模型质量证明。
- Docker/GHCR、CI 与 Release 以仓库当前提交为准；真实模型和真实用户证据仍为空。

## 界面证据

以下截图来自本机真实数据库与真实浏览器（Playwright + Chromium 内核 Edge），不是效果图。

![申报总览 1280](assets/shots/02-workbench-1280.png)

![核验单 1280](assets/shots/05-check-1280.png)

![手机申报总览 390](assets/shots/09-workbench-390.png)

![AI 复核页 1280](assets/shots/grant-binder-v0.1.5-review-1280.png)

![AI 复核页手机 390](assets/shots/grant-binder-v0.1.5-review-390.png)

完整 23 张截图、设置保存/刷新记录、申请 409、复核 409 和 11.5 秒主流程 GIF 见 `assets/shots/` 与 `docs/UI-EVIDENCE.md`；v0.1.5 的 7 张截图和 39 项 DOM 检查见 `assets/evidence/grant-binder-v0.1.5-review-ui.json`。

## 许可

MIT。

## 作者

Victoria Parrett · 邮箱 VictoriaParrett@outlook.com
