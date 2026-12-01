# Grant Binder v0.1.3 发布证据

- 发布日期：2026-12-01
- tag：`v0.1.3`
- tag 对象：`2aa1a3bd86d08d49306b8419e43bc8dbac9870e4`
- tag 指向提交：`d5e1f51b907e1ec8cf3c1b5b88dbf8d4b7ee72fb`
- 上一版本：`v0.1.2` 指向 `5d916e70bef100f2496b3744edfdfb7d005df27f`，未移动、未重推。

## 本次变更

- 修复 `grant_binder/domain/completeness.py` 的 `build_packet` 返回类型：`dict[str, bytes]` → `dict[str, Any]`，覆盖 packet、manifest、files 三种返回键。
- `grant_binder/iface/config.py` 的 `PRODUCT` 显式标注 `dict[str, Any]`，版本升到 `0.1.3`。
- `grant_binder/iface/web.py` 两处上传入口改用 `isinstance(upload, UploadFile)`，拒绝表单里的普通字符串；上传行为未变。
- CI 新增包级 mypy：`uv run --with mypy==1.18.2 mypy grant_binder`；Docker 健康检查的版本断言同步 `0.1.3`。
- 重截 13 张真实浏览器截图，页脚与版本徽标均为 `v0.1.3`；新增 `docs/HELP-0.1.3.html` 与 `docs/HEALTH-0.1.3.json`。

## 本地检查

命令均在仓库根目录执行：

```text
uv run ruff check .                          All checks passed!
uv run ruff format --check grant_binder migrations tests
                                             28 files already formatted
uv run pytest -q                             25 passed
uv run --with mypy==1.18.2 mypy grant_binder Success: no issues found in 20 source files
uv lock --check                              Resolved 50 packages
uv sync --locked --dry-run                   Resolved 50 packages
```

## GitHub Actions

### master CI

- run：`46588112965`
- URL：https://github.com/wushiyi105-jpg/grant-binder/actions/runs/46588112965
- 提交：`d5e1f51b907e1ec8cf3c1b5b88dbf8d4b7ee72fb`
- 结论：success
- jobs：Python 3.10 `142438893298`、Python 3.12 `142438893618`、Docker / health `142439109876`，均 success；Release assets 按规则 skipped。

### tag CI

- run：`46588385738`
- URL：https://github.com/wushiyi105-jpg/grant-binder/actions/runs/46588385738
- tag：`v0.1.3`
- 结论：success
- jobs：Python 3.10 `142439803696`、Python 3.12 `142439803986`、Docker / health `142440021475`、Release assets `142440330051`，均 success。

### CI JUnit

两个 Python 矩阵的上传产物 `evidence-py3.10` / `evidence-py3.12` 均已下载复算：

| 矩阵 | tests | failures | errors | skipped | time |
| --- | --- | --- | --- | --- | --- |
| Python 3.10 | 25 | 0 | 0 | 0 | 2.181s |
| Python 3.12 | 25 | 0 | 0 | 0 | 3.533s |

本仓未配置 coverage 统计，本轮不声称覆盖率。

## Release 与镜像

- Release：https://github.com/wushiyi105-jpg/grant-binder/releases/tag/v0.1.3
- Release ID：`464353124`
- 资产：
  - `grant-binder-v0.1.3.zip`，5,777,913 bytes，SHA-256 `5234e452b80c8723c0458eb5af6234839759e7e21b997e767a7bba51afd2da3f`
  - `grant-binder-v0.1.3.sha256`，98 bytes
- 已下载 ZIP 复算 SHA-256，与资产一致；ZIP 34 个条目，包含 `docs/HELP-0.1.3.html`、`docs/HEALTH-0.1.3.json` 和 13 张截图。
- GHCR：`ghcr.io/wushiyi105-jpg/grant-binder:0.1.3`
- manifest digest：`sha256:76c3511d9ffac261dbcd74333cacbc3d1e7f48443546cdaea7d87c1295ffabda`

## 运行证据

- `/health`：200，`{"status":"ok","version":"0.1.3","calls":2,"requirements":14,"attachments":5,"checks":1}`
- `/help`：200，5,696 bytes，页面版本 `0.1.3`
- 13 张截图全部由 Playwright + Microsoft Edge 访问 `127.0.0.1:8127` 实拍，HTTP 状态为 200/404/409；`scrollWidth` 均等于视口宽度（1280/768/390/360）。
- 409 截图使用真实 `POST /app/application/edit`，提交过期 `base_revision=0`，数据库当前 r3，未产生写操作。
- 页面文案与截图指标见 `docs/UI-EVIDENCE.md`、`assets/shots-metrics.json`。

## 边界

- 未配置 coverage，不能把“CI 通过”说成“覆盖率达标”。
- 真实模型 Key、真实用户试用、弱网、真机、Safari/Firefox 仍未验证。
- 本补丁只处理类型标注、上传联合类型收窄和 CI，不改变业务规则、数据库迁移或页面结构。
