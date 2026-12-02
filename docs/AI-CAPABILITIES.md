# Grant Binder v0.1.5 · AI 复核能力

v0.1.5 在 v0.1.4 的申报材料工作台上增加四项**只读**能力：复核判断、解释、四段式复核单、只读工具规划。它们不修改申请、条款、附件、确认或核验单；用户确认后才生成一条独立的复核记录。

## 1. 复核判断

`grant_binder/app/review.py` 先构造一个受控上下文，再调用模型输出 `status`、`severity`、`findings`、`citations`。

- `status`：`ready` / `attention` / `blocked`
- `severity`：`none` / `low` / `medium` / `high`
- 领域层先算出风险下限，模型只能保持或升高，不能降低。
- 有缺件、无负责人、旧确认失效、核验单落后当前申请、截止已过时，强制 `high`。
- 只有待核实项时至少 `medium`；只有可选未交时 `low`；全部齐套且核验单不落后才是 `none`。
- 模型返回的 `status` / `severity` 会被领域层覆盖，页面显示的是最终判断。

## 2. 解释

解释只引用白名单：

- `summary`
- `metric:<计数名>`
- `item:<条款编号>`
- `tool:<步号>`

解析不到的引用写“来源未定位”，不编造来源。解释可以指出“A04 缺预算明细”“A02 的旧确认已因通知 v2 失效”，但不能把模型常识当成档案事实。

## 3. 四段式复核单

复核单固定四段：

1. `## 当前申请`
2. `## 提交前必须处理`
3. `## 交给复核人`
4. `## 边界`

有阻断时，行动段由领域动作覆盖，确保页面不会出现“可以直接提交”“可以先提交”“已经齐套”“无缺件”等与档案矛盾的表述。复核单是可编辑的，保存时使用独立 `revision`；旧页面提交 `base_revision` 不匹配返回 409，不覆盖另一个页面刚保存的内容。

## 4. 只读工具规划

模型最多规划 5 步，只能调用以下五个工具：

| 工具 | 作用 | 约束 |
| --- | --- | --- |
| `application_context` | 当前申请、通知、截止、计数 | 第一步优先；无额外参数 |
| `blocking_items` | 缺件、待核实、无负责人、旧确认失效 | 只读 |
| `item_context` | 单个条款的负责人、状态、原因、附件数量、到期日 | 只接受当前申请内的条款编号 |
| `submission_basis` | 最近核验单和提交依据 | 只读 |
| `finish` | 结束规划 | 必须调用 |

未知工具、额外参数、越界条款编号、重复动作都会被拒绝。阻断上下文的真实轨迹是 5 步：`application_context → blocking_items → item_context → submission_basis → finish`；干净上下文是 2 步：`application_context → finish`。

## 发送边界

会发送：

- 申请编号、名称、类型、是否合作单位、提交渠道、revision
- 通知编号、标题、资助方、版本标签
- 截止时间、计划提交时间、时区、剩余天数
- 应提交 / 齐套 / 缺件 / 待核实 / 无负责人 / 可选未交计数
- 条款编号、标题、材料段、类型、适用条件、负责人、状态、原因、附件数量、到期日
- 最近核验单编号与 revision

不会发送：

- 通知原文、`source_quote`
- 附件文件名、附件内容
- 申请备注、确认备注、联系人
- API Key、Base URL、本机路径

确认页在生成前明确列出“会发送什么 / 不会发送”，用户必须勾选确认；未勾选不会生成复核记录。

## 失败语义

模型未配置、鉴权失败、限流、超时、JSON 不合法时，确认页保留，不写假记录；页面可以重试。复核单保存冲突返回 409，保留用户正在编辑的标题和正文。

## 证据

- `assets/evidence/grant-binder-v0.1.5-review-ui.json`：7 张真实 Chromium 截图、39 项 DOM 检查全部通过。
- `assets/evidence/grant-binder-v0.1.5-review.md`：真实导出的四段复核单、工具轨迹、引用与边界。
- `assets/evidence/grant-binder-v0.1.5-review-branches.json`：阻断 5 步 / 干净 2 步两条真实模型桩轨迹。
- `assets/evidence/grant-binder-v0.1.5-migration.json`：`0002 → 0003` 真实降级/升级记录。
- `assets/evidence/grant-binder-v0.1.5-cli.json`：`seed / demo / export / doctor` 真实输出。

## 边界

- 证据使用本地 OpenAI 兼容测试桩，不是真实语言模型；真实模型质量、费用、真实用户试用未验证。
- 只读工具不会改数据，但模型解释仍可能不准确；复核单需要人工复核。
- 不替代原件、盖章页、签字和资助方申报系统的最终校验。
