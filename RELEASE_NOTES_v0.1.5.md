# Grant Binder v0.1.5

**在完整申报材料工作台上增加四项只读 AI 复核能力：复核判断、解释、四段式复核单、只读工具规划。**

## 这次多了什么

- **复核判断**：基于申请、通知版本、截止、7 项应提交材料、核验单 revision 生成 `ready / attention / blocked` 与 `none / low / medium / high`。领域层先算风险下限，模型只能保持或升高。
- **解释**：只引用 `summary`、`metric:<计数>`、`item:<条款编号>`、`tool:<步号>`；解析不到写“来源未定位”。
- **四段式复核单**：`当前申请 / 提交前必须处理 / 交给复核人 / 边界`。阻断时行动段由领域动作覆盖，拦截“可以直接提交”“已经齐套”等表述。
- **只读工具规划**：最多 5 步，只允许 `application_context / blocking_items / item_context / submission_basis / finish`；未知工具、额外参数、越界条款编号、重复动作都拒绝。阻断档案 5 步，干净上下文 2 步。

## 真实档案上的结果

`APP-MICRO-2027` r3，通知 `CALL-MICRO-2027-V2`，最近核验单 `CHK-MICRO-2027-R2`：

- 7 项应提交：3 齐套、2 缺件、2 待核实、1 可选未交、1 无负责人。
- 阻断：`A04` 缺预算明细、`A06` 缺合作意向书、`A02` 旧确认因 v2 失效、`A07` 缺负责人且场地证明早于计划提交日。
- 复核结果：`blocked / high`，5 步工具轨迹，复核单明确“不能直接提交”。

## 工程

- 新增 `grant_binder/app/review.py`、4 个提示词、`grant_reviews` 表与 Alembic `0003`（索引 `ix_grant_reviews_application_id`）。
- 新增确认页、复核页、保存 409、Markdown 导出；申请总览增加“AI 复核本申请”。
- **36 passed**，coverage **81.91%**（门槛 75%），mypy 21 源文件 0 问题，ruff check/format 通过。
- 7 张真实 Chromium 截图，**39 项 DOM 检查全部 true**；1280/390 无横向溢出。
- 阻断/干净分支、CLI `seed/demo/export/doctor`、`0002 → 0003` 迁移均有原始证据。

## 边界

- UI 证据使用本地 OpenAI 兼容测试桩，不是真实模型质量证明；真实模型 Key、费用、用户试用、资助方系统受理未验证。
- 只读工具不改数据，但解释仍可能不准确；复核单需要人工复核。
- 不替代原件、盖章页、签字与资助方申报系统的最终校验。
