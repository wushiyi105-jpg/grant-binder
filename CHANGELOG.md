# 变更记录

## 0.1.13 · 2026-12-04

- D2：`claim_attempt` 增加显式执行者 owner，执行者身份只来自本次执行令牌，不再从数据库快照的 `lease_owner` 继承；活跃租约下第二执行者直接冲突，过期才可接管。
- 执行者令牌不写入持久化 payload；paused/cancelled 清租约；`save_task` 用同一令牌做运行态回写门禁；`drive` 不再用进程内锁串行化租约判定。
- 新增 `tests/test_lease_owner.py`：A 持租约时 B 重载后零推进、到期接管与旧 owner 回写拒绝、失败/取消释放、attempts 预算。远端 CI 结果见本 tag JUnit。

## 0.1.7 · 2026-12-03

- R3 并发补证：两条独立 SQLite 连接以同一 revision 同时保存复核备忘录，只一条成功，另一条返回可恢复冲突；数据库保留成功内容。仅测试与证据变更，业务代码不变。
- 版本 0.1.7。

# 变更记录

## 0.1.12 · 2026-12-03

- 修复 `ruff format --check` 未通过文件；不改变 D1–D5 行为与页面口径。
- 版本 0.1.12。

## 0.1.11 · 2026-12-03

- D1 任务页暂停/失败表单改为提交 `/resume`，advance 在暂停态先做恢复状态转换，按钮不再静默无效。
- D2 模型调用前抢占改为带 owner 的租约 CAS：未到期租约拒绝第二个执行者，过期租约才可接管；只有持有者能续租或写运行态结果。
- D3 `/reconfirm` 绑定页面配置指纹并展示旧/新目的地与模型；页面打开后配置再变返回 409，不再自动采用最新配置。
- D4 复核结果 ID 改为由 task_id 决定的稳定值，column-map 完成态补写引用且保存幂等。
- D5 任务页截图改为同提交 uvicorn 真实路由 + SQLite 持久化任务 + Playwright 实际访问，记录 URL、任务 ID 与动作状态。
- 版本 0.1.11。## 0.1.10 · 2026-12-03

- C1 重放检查点新增工具名、规范化参数和源版本绑定；复用前逐项比对，参数不一致直接拒绝，避免跨任务或改参后误用旧结果。
- C10 完成态与固定结果 ID 按同一顺序落库；config-map 增加“结果已写、引用未写”恢复路径，任务页可补引用且不重跑模型；取消任务不再被复核入口自动改回运行。
- 回归覆盖重放元数据、暂停后真实 `/resume` 端点和完成态补引用；版本 0.1.10。

## 0.1.9 · 2026-12-03

- 修复 v0.1.8 的 CI 阻塞：测试格式、mypy rowcount 类型、锁文件索引与 pypi 不一致；业务行为不变。
- 版本 0.1.9。

## 0.1.8 · 2026-12-03

- 按 Codex C1–C10 复验整改：工具执行改为显式注入，避免并发任务串线；模型调用前在数据库抢占执行权并预留 attempt，失败调用也计入 8 次预算；恢复、取消、配置指纹和确认页过期校验补齐。
- 复核完成时先落结果再写完成态，任务 ID 派生固定结果 ID，重复恢复不会重复生成复核单；任务页恢复真实产品用语和返回路由，补 1280/768/390/360 截图。
- 版本 0.1.8。

## 0.1.6 · 2026-12-03

- 按 R2 增加可恢复的 AI 复核任务：每次模型/工具调用成功即写 `records`（kind=`grant-task`）检查点；进程退出或请求中断后从第一个未完成调用继续，已完成的工具步骤不重复执行。
- 任务支持暂停恢复、取消、幂等键（申请 id + 申请 revision）、并发 `version` 条件写、8 次成功模型调用/15 分钟预算；申请变化停在 `stale`，目的地/模型/Key 指纹变化停在 `config_changed`。
- 按 R3 把 `update_review` 改为带 `memo_revision` 条件的原子 UPDATE，并发保存只允许一个写入者成功，冲突方拿到最新 revision。
- 按 R5 新增「同一决策器因 observation 改变下一步」的行为测试；按 R8 在确认页和任务页显示本次请求目的地主机与模型名。
- 测试库重置时同步清空旧 `records`，避免任务幂等键跨用例复用已完成任务。
- 版本 `0.1.5 → 0.1.6`。

## 0.1.5 · 2026-12-02

**在 v0.1.4 的申报材料工作台上增加四项只读 AI 复核能力：复核判断、解释、四段式复核单、只读工具规划。**

### 业务

- 新增 `app/review.py`：受控上下文、领域风险下限、5 步只读工具轨迹、引用白名单、四段式复核单。
- 有缺件、无负责人、旧确认失效、核验单落后当前申请、截止已过时强制 `high`；只有待核实至少 `medium`；只有可选未交 `low`；全齐套且核验单不落后才 `none`。模型只能保持或升高，不能降级。
- 工具只允许 `application_context / blocking_items / item_context / submission_basis / finish`；未知工具、额外参数、越界条款编号、重复动作都拒绝。阻断档案 5 步，干净上下文 2 步。
- 引用只允许 `summary`、`metric:<计数>`、`item:<条款编号>`、`tool:<步号>`；解析不到写“来源未定位”。
- 复核单固定 `## 当前申请`、`## 提交前必须处理`、`## 交给复核人`、`## 边界`；阻断时行动段由领域动作覆盖，拦截“可以直接提交”“已经齐套”等表述。

### 数据与迁移

- 新增 `GrantReview` / `grant_reviews` 表，复核单 revision 独立；旧页面保存冲突返回 409，不覆盖新内容。
- Alembic `0003_grant_reviews`（`down_revision=0002`），索引 `ix_grant_reviews_application_id`；已实测 `0002 → 0003` 降级/升级，原申请行保留。

### Web

- 新增 `GET/POST /app/applications/{application_id}/review` 确认与生成入口。
- 新增 `GET /app/reviews/{review_id}` 判断、解释、工具轨迹、可编辑复核单。
- 新增 `POST /app/reviews/{review_id}/memo`（`base_revision` 冲突 409）、`GET /app/reviews/{review_id}/export.md`。
- 申请总览右上角新增“AI 复核本申请”；新增 `review_consent.html`、`review.html`，修复复核页 1280/390 横向溢出。

### 测试与证据

- 新增 `tests/test_review.py` 10 项；测试从 26 增至 **36 passed**；coverage **81.91%**（门槛 75%）；mypy 21 源文件 0 问题；ruff check/format 通过。
- 新增 7 张真实 Chromium 截图，`assets/evidence/grant-binder-v0.1.5-review-ui.json` 的 **39 项 DOM 检查全部 true**；导出 `assets/evidence/grant-binder-v0.1.5-review.md`。
- 新增阻断/干净分支证据、CLI `seed/demo/export/doctor` 证据、迁移证据。
- 新增 `docs/AI-CAPABILITIES.md`、`docs/V0.1.5-VERIFICATION.md`、`RELEASE_NOTES_v0.1.5.md`。

### 边界

- UI 证据使用本地 OpenAI 兼容测试桩，不是真实模型质量证据；真实模型 Key、费用、用户试用、资助方系统受理未验证。
- 不替代原件、盖章页、签字与资助方申报系统的最终校验。

## 0.1.4 · 2026-12-01

**证据补件：补设置页桌面/手机截图与“保存后刷新仍保留”的真实记录；业务代码不变。**

- 新增 `assets/shots/14-settings-saved-1280.png`、`15-settings-390.png`、`16-settings-refreshed-1280.png`，均为真实浏览器请求。
- 新增 `docs/SETTINGS-SAVE-EVIDENCE.json`：`POST /app/settings` 返回 303 到 `?saved=1`，保存后 `本机用户` / `件` / `Asia/Shanghai` 在去掉查询参数重新打开后仍在；390 视口 `scrollWidth=390`。
- 新增设置保存/刷新回归测试，测试从 25 增至 26。
- 截图总数 13 → 16；README、UI 证据说明同步。
- 旧 `v0.1.3` tag/Release 未移动。

## 0.1.3 · 2026-12-01

**工程补丁：把包级 mypy 纳入 CI，并修正 11 个真实类型问题；业务规则、迁移、页面与既有样例不变。**

- `domain/completeness.py` 的 `build_packet` 返回类型改为 `dict[str, Any]`，覆盖 packet、manifest、files 三种返回键。
- `iface/config.py` 的 `PRODUCT` 显式标注 `dict[str, Any]`，让模板与 AI 字段读取有稳定类型。
- `iface/web.py` 两处上传入口改为 `isinstance(upload, UploadFile)`，拒绝表单里的普通字符串；上传行为不变。
- CI 新增 `uv run --with mypy==1.18.2 mypy grant_binder`；本地 20 个源文件 0 问题。
- 版本号同步 `0.1.3`；旧 `v0.1.2` tag/Release 未移动。

## 0.1.2 · 2026-11-30

**从「采购申报清单 CSV 校验器」重做为「通知版本 → 条件适用性 → 负责人/附件 → 停留时区与截止 → 齐套核验 → 实际提交目录」的完整工作台。**

### 业务

- 新增 `domain/completeness.py`：四类适用条件（全部、首次、续期、有合作单位）、五类状态（齐套、缺件、待核实、可选未交、不适用/豁免）、截止时区、负责人缺失、附件未核验/有效期早于计划提交、旧版本确认 stale、条款歧义。
- 新增版本差异：v1 → v2 的截止变化、新增/删除条款、受影响项；旧确认保留，只有「受影响且旧版本确认」才标 stale。
- 提交目录固定按「资格 → 运营 → 项目 → 财务 → 合作 → 展示」编号；缺件和待核验项各自生成 `_缺件说明.txt` / `_待核验说明.txt`，不会被静默跳过。
- 同一核验单的 ZIP 使用固定时间戳和条目顺序，重复导出字节一致。
- 申请编辑增加 revision 冲突：旧页面提交返回 409，不覆盖另一个页面刚保存的申请。

### 数据与迁移

- SQLite 新增 `call_versions`、`requirements`、`attachments`、`applications`、`requirement_confirmations`、`confirmation_events`、`submission_checks`、`assistant_drafts` 八张业务表，保留旧 `records`。
- Alembic `0002`：旧 v0.1.1 库只有 `records` 时先 `stamp 0001` 再升级；旧记录保留，`tests/test_migrations.py` 覆盖。
- 种子：两版通知、14 条条款、5 份真实 `.txt` 附件、1 份核验快照；当前结论 7 项应提交，3 齐套、2 缺件、2 待核实、1 可选未交。

### Web

- 新增 25 个模板和完整档案夹视觉：落地页、申报总览、条款列表/详情、附件、通知版本、版本差异、申请设置、核验记录/结果、AI、设置、旧版兼容、409/404/错误页。
- 桌面 1280、平板 768、手机 390/360 均有真实截图；核验页目录表改为全宽，避免窄列逐字换行。
- CSV/Markdown/ZIP 下载带 RFC 5987 中文文件名；附件下载保留原始内容与 SHA-256。

### 工程

- CLI：`web / seed / demo / export / doctor`；`export` 从核验快照生成真实 CSV、Markdown、ZIP。
- 测试从旧 v0.1.1 API 重写为领域、Web、上传/确认、409、导出、AI 失败、旧库迁移七组；共 25 项通过。
- 新增 Dockerfile、`.dockerignore`、CI 质量/健康检查/GHCR/Release 任务。

### 边界

- 真实模型连接仍需用户用自己的 Key 验证；CI 不调用第三方模型。
- 真实用户试用、弱网、手机键盘展开未实测。
- 只核对已录条款与已上传附件，不替代原件、盖章页和申报系统最终校验。

## 0.1.1 · 2026-11-29

- 新增独立模型设置页 `/app/settings/ai`：OpenAI 兼容 Base URL、模型名、Key；Key 以 Fernet 密文本机保存，页面只显示末四位。
- 保存配置不请求模型；测试连接才发一次最小请求，失败码进页面。
- AI 助手改为真实模型适配器：只提出字段候选，每条标「待确认」；无模型/超时/JSON 错误保留原文，不再用本地规则假装 AI。
- 工作台顶部显示最近处理摘要，并加入「让 AI 帮我填」入口。
- CI 使用 `set -o pipefail`，pytest 失败码不被 `tee` 吞掉；同提交 JUnit 写入 job summary 和公开日志。
- 边界：真实模型连接与真实用户试用仍需你用自己的 Key/真实任务验证；不以开发者 Key 代验。

## 0.1.0 · 2026-11-28

- 首个可运行版本：申报材料册主流程、Web 工作台、CLI、SQLite 持久化与导出。
- 样例：2 件材料缺失。
