# Grant Binder v0.1.4 发布证据

- 发布日期：2026-12-01
- tag：`v0.1.4`
- tag 对象：`c9764d9d87aa63a727616fb8583a5ca126b409ed`
- tag 指向提交：`5831829333d43afbfc13a5efea79c66c3fa788e9`
- 上一版本：`v0.1.3` 指向 `d5e1f51b907e1ec8cf3c1b5b88dbf8d4b7ee72fb`，未移动、未重推。

## 本次变更

- 新增设置页 3 张真实浏览器截图：`14-settings-saved-1280.png`、`15-settings-390.png`、`16-settings-refreshed-1280.png`。
- 新增 `docs/SETTINGS-SAVE-EVIDENCE.json`：真实 `POST /app/settings` 返回 303，保存后刷新仍保留 `本机用户` / `件` / `Asia/Shanghai`。
- 新增设置保存/刷新回归测试，测试从 25 增至 26；业务代码与 v0.1.3 相同。
- 截图总数 13 → 16，全部按 v0.1.4 重拍；README、UI 证据说明同步。

## 本地检查

```text
uv run ruff check .                          All checks passed!
uv run ruff format --check grant_binder migrations tests
                                             28 files already formatted
uv run pytest -q                             26 passed
uv run --with mypy==1.18.2 mypy grant_binder Success: no issues found in 20 source files
uv lock --check                              Resolved 50 packages
```

## GitHub Actions

- master CI run：`46589850105`
- master URL：https://github.com/wushiyi105-jpg/grant-binder/actions/runs/46589850105
- 结论：success；Python 3.10 `142444717108`、Python 3.12 `142444717351`、Docker / health `142444992733`，Release assets 在分支 skipped。
- tag CI run：`46590105216`
- tag URL：https://github.com/wushiyi105-jpg/grant-binder/actions/runs/46590105216
- 结论：success；Python 3.10 `142445570966`、Python 3.12 `142445570545`、Docker / health `142445884842`、Release assets `142446217947`。

### CI JUnit

两个矩阵的产物已下载解析：

| 矩阵 | tests | failures | errors | skipped | time |
| --- | --- | --- | --- | --- | --- |
| Python 3.10 | 26 | 0 | 0 | 0 | 3.472s |
| Python 3.12 | 26 | 0 | 0 | 0 | 4.705s |

本仓未配置 coverage，本轮不声称覆盖率。

## Release 与镜像

- Release：https://github.com/wushiyi105-jpg/grant-binder/releases/tag/v0.1.4
- Release ID：`464364021`
- 资产：
  - `grant-binder-v0.1.4.zip`，5,983,104 bytes，SHA-256 `018c0ccb8da3c33b1feeb0cab3ee28f526f3077aa82bcf754624dfcd89532816`
  - `grant-binder-v0.1.4.sha256`，98 bytes
- 已下载 ZIP 复算 SHA-256 一致；ZIP 39 个条目，包含设置页 3 张截图、`docs/SETTINGS-SAVE-EVIDENCE.json` 与 `docs/HELP-0.1.3.html`。
- GHCR：`ghcr.io/wushiyi105-jpg/grant-binder:0.1.4`
- manifest digest：`sha256:1880e565a5f969b95b774f803ef23d507a05a10725e916b2651be6b02beebc14`

## 运行证据

- `/health`：200，`{"status":"ok","version":"0.1.4","calls":2,"requirements":14,"attachments":5,"checks":1}`
- 设置页：POST 303 到 `?saved=1`，页面显示“设置已保存。”；去掉查询参数重新打开，三个值仍在，成功提示消失。
- 16 张截图全部由 Playwright + Microsoft Edge 访问 `127.0.0.1:8127` 实拍；HTTP 状态 200/404/409，`scrollWidth` 均等于视口宽度。
- 409 截图使用真实 `POST /app/application/edit`，提交过期 `base_revision=0`，未产生写操作。

## 边界

- 未配置 coverage，不能把“CI 通过”说成“覆盖率达标”。
- 真实模型 Key、真实用户试用、弱网、真机、Safari/Firefox 仍未验证。
- v0.1.4 只补设置页证据与回归测试，不改变业务规则、数据库迁移或页面结构。
