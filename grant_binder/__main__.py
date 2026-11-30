"""CLI 入口：python -m grant_binder web / seed / demo / export / doctor。"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import typer
import uvicorn

from grant_binder.adapters import db
from grant_binder.adapters.db import init_db
from grant_binder.app import service
from grant_binder.iface.config import PRODUCT

ROOT = Path(__file__).resolve().parents[1]
app = typer.Typer(help="Grant Binder：通知版本、缺件、负责人和实际提交目录")


@app.command()
def web(host: str = "127.0.0.1", port: int = 8000) -> None:
    """启动 Web 工作台。"""
    init_db()
    uvicorn.run("grant_binder.iface.web:app", host=host, port=port, reload=False)


@app.command()
def seed() -> None:
    """执行 Alembic 迁移并写入演示档案（已有数据不覆盖）。"""
    init_db()
    typer.echo(json.dumps(db.counts_for_health(), ensure_ascii=False))


@app.command()
def demo(json_out: bool = typer.Option(False, "--json", help="输出完整 JSON 快照")) -> None:
    """用当前真实 SQLite 档案跑一次齐套结论。"""
    init_db()
    data = service.dashboard()
    if json_out:
        typer.echo(
            json.dumps(
                {
                    "summary": data["summary"],
                    "counts": data["counts"],
                    "items": data["items"],
                    "packet_rows": data["packet_rows"],
                },
                ensure_ascii=False,
                indent=2,
                default=str,
            )
        )
        return
    typer.echo(data["summary"])
    typer.echo("")
    for row in data["packet_rows"]:
        typer.echo(f"{row['code']:<4} {row['status_label']:<6} {row['title']}  → {row['folder']}")


@app.command("export")
def export(
    check_id: str = typer.Option("", "--check", help="核验单 ID；留空用最近一份"),
    out_dir: Path = typer.Option(ROOT / "examples", "--out-dir", help="导出目录"),
) -> None:
    """从同一份核验快照导出 manifest CSV、Markdown 和 ZIP。"""
    init_db()
    if not check_id:
        latest = db.latest_check()
        if latest is None:
            raise typer.BadParameter("还没有核验单，先在 Web 工作台生成一份")
        check_id = str(latest["id"])
    out_dir.mkdir(parents=True, exist_ok=True)
    content, filename, files = service.packet_for_check(check_id)
    (out_dir / filename).write_bytes(content)
    for name, payload in files.items():
        if name.endswith("submission-manifest.csv"):
            (out_dir / "submission-manifest.csv").write_bytes(payload)
        if name.endswith("submission-checklist.md"):
            (out_dir / "submission-checklist.md").write_bytes(payload)
    check = db.check(check_id)
    (out_dir / "check.json").write_text(
        json.dumps(
            {
                key: check[key]
                for key in ("id", "application_id", "application_revision", "checked_at", "status", "summary", "counts")
            },
            ensure_ascii=False,
            indent=2,
        ),
        "utf-8",
    )
    exported = sorted(path for path in out_dir.iterdir() if path.name != "SHA256SUMS.txt" and path.is_file())
    (out_dir / "SHA256SUMS.txt").write_text(
        "\n".join(f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}" for path in exported) + "\n",
        "utf-8",
    )
    typer.echo(f"核验单：{check_id}")
    typer.echo(f"材料包：{(out_dir / filename).resolve()} ({len(content)} bytes)")
    typer.echo(f"manifest：{(out_dir / 'submission-manifest.csv').resolve()}")
    typer.echo(f"核对表：{(out_dir / 'submission-checklist.md').resolve()}")
    typer.echo(f"校验和：{(out_dir / 'SHA256SUMS.txt').resolve()}")


@app.command()
def doctor() -> None:
    """检查数据库、附件目录和核验数量。"""
    init_db()
    counts = db.counts_for_health()
    typer.echo(f"version={PRODUCT['version']} status=ok")
    for key, value in counts.items():
        typer.echo(f"{key}={value}")
    typer.echo(f"database={db.DB_PATH}")
    typer.echo(f"attachments={db.ATTACHMENT_DIR}")


if __name__ == "__main__":
    app()
