# AGENTS

本仓遵守 `docs/PRODUCT_STANDARD.md`（《新项目立项与商用交付标准 v1.3》）。

- 业务规则只在 `domain/` 的纯函数；Web、CLI、页面、CSV、Markdown 和 ZIP 共用 `app/service` 的同一份核验快照。
- 通知版本不可原地改写：新版本单独插入，旧版 `superseded`，旧确认不覆盖。
- 申请编辑必须带 `base_revision`；冲突返回 409，不静默覆盖。
- 附件必须真实落盘并记录 SHA-256；未核验、过期、缺负责人都进入「待核实」，不能算齐套。
- 助手只给字段草稿，用户确认后走原表单；不把模型输出直接写正式记录。
- 第三方参考只记思路，不复制代码、历史或整套界面。
- 提交前：`uv run ruff check .`、`uv run ruff format --check grant_binder migrations tests`、`uv run pytest`。
