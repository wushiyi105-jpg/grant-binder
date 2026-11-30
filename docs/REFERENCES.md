# 参考记录

本仓从 `wushiyi105-jpg` 的空仓起步，没有 fork、没有导入上游历史、没有复制第三方整套代码或界面。

## 1. 申报材料册的产品结构

- 参考对象：公开的基金会/社区文化项目申报通知写法（申报主体、必备材料、截止时间、材料编号与线上目录）。
- 查阅时间：2026-11-28 至 2026-11-30。
- 借鉴：把「通知条款」作为第一等对象；材料有独立截止、负责人、原文依据和适用条件；提交目录按材料段编号。
- 本仓实现：字段、规则、页面、配色、示例和导出均为自有；所有示例附件为自写 `.txt` 占位原文，不是真实机构材料。

## 2. FastAPI 官方全栈项目 · 工程结构

- 仓库：https://github.com/fastapi/full-stack-fastapi-template
- 许可：MIT。
- 查阅位置：`backend/app/api/`、`backend/app/tests/`、`.github/workflows/`（默认分支快照）。
- 借鉴：路由只装配输入、用例承接业务、CI 锁依赖后跑检查；SQLAlchemy 2.0 + Alembic 迁移。
- 本仓实现：`domain/app/ports/adapters/iface` 分层，临时 SQLite 测试，`uv sync --locked`。

## 3. Alembic 批处理迁移

- 文档：https://alembic.sqlalchemy.org/en/latest/batch.html
- 借鉴：SQLite 使用 `render_as_batch=True`；旧库先 stamp 再 upgrade，避免重建表时丢失旧 `records`。
- 本仓实现：`migrations/env.py` 尊重 `sqlalchemy.url`，`0002_grant_workbench` 只新增业务表。

## 依赖许可

FastAPI（MIT）、Uvicorn（BSD-3-Clause）、Jinja2（BSD-3-Clause）、SQLAlchemy（MIT）、Alembic（MIT）、Pydantic（MIT）、Typer（MIT）、cryptography（Apache-2.0/BSD）、tzdata（Apache-2.0）。无第三方图片、字体或数据集，界面使用系统字体。
