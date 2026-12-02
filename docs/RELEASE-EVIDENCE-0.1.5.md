# Grant Binder v0.1.5 发布证据

日期：2026-12-02（Asia/Shanghai）
代码/证据提交：`ffec49899b2cdd86d9dc9596b1187d6c17bb457d`
tag：`v0.1.5`，附注 tag object `870e46b75e0e8d24f2e729da63e2aab2a60babdc`，target `ffec498`
远端基线：`54c556f`，tag `v0.1.4`

## CI

- master CI：`46837252361`，success
  - Python 3.12：success
  - Python 3.10：success
  - Docker / health：success
- tag CI：`46837529937`，success
  - Python 3.12：success
  - Python 3.10：success
  - Docker / health：success
  - Release assets：success
- 运行页：`https://github.com/wushiyi105-jpg/grant-binder/actions/runs/46837529937`

## Release

- Release：`https://github.com/wushiyi105-jpg/grant-binder/releases/tag/v0.1.5`
- release id：`465981726`
- 工作流资产：
  - `grant-binder-v0.1.5.zip`：8,581,721 bytes，asset id `821238896`，digest `sha256:850aafb2cb0758be2ef0900897a60c30a05d9736eb69e52a1a68845eee365256`
  - `grant-binder-v0.1.5.sha256`：98 bytes，asset id `821238898`，digest `sha256:d5ed7539279c8c84f6106a0362337f8467bb5fa66f373fb6a1d44ad4fdfe0e98`
- GHCR：工作流 Docker 登录/镜像推送步骤在 tag CI 中执行；本文件只记录工作流成功，不把镜像 digest 写成额外已验证事实。

## 本地验证

- `36 passed`，coverage `81.91%`（门槛 75%）
- mypy `21 source files`，0 issues
- ruff check / format 通过
- `uv sync --locked` 通过
- 迁移 `0002 → 0003`，`grant_reviews` 与 `ix_grant_reviews_application_id` 存在，原申请行保留
- CLI `seed / demo / export / doctor` 真实执行
- 7 张真实 Chromium 截图，**39/39 DOM 检查 true**
- 最终 review id：`grant-review-70880f268717`
- 1280/390 无横向溢出

## 证据

- `assets/evidence/grant-binder-v0.1.5-pytest.txt`
- `assets/evidence/grant-binder-v0.1.5-review-ui.json`
- `assets/evidence/grant-binder-v0.1.5-review.md`
- `assets/evidence/grant-binder-v0.1.5-review-branches.json`
- `assets/evidence/grant-binder-v0.1.5-migration.json`
- `assets/evidence/grant-binder-v0.1.5-cli.json`
- `assets/evidence/grant-binder-v0.1.5-context.json`

## 边界

UI 与分支证据使用本地 OpenAI 兼容测试桩，不是真实语言模型质量、费用或延迟证据；真实模型 Key、真实用户试用、资助方申报系统受理、附件真伪/盖章/签字未验证。`v0.1.5` tag 不含本文件；本文件在发布后补入 master，属于 post-release docs 提交。
