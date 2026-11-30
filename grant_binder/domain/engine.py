"""申报材料齐套：条件、负责人、附件和截止。"""

from __future__ import annotations

from datetime import date
from typing import Any

from ._base import DomainError, finish, list_section, rows, table_section


def run(fields: dict[str, Any]) -> dict[str, Any]:
    reqs = rows(str(fields.get("reqs", "")), ("req", "required", "owner", "section", "deadline"), "申报条件")
    files = rows(str(fields.get("files", "")), ("req", "file"), "附件")
    try:
        as_of = date.fromisoformat(str(fields.get("as_of", "")).strip())
    except ValueError:
        raise DomainError("核对日期格式应为 YYYY-MM-DD")
    have = {f["req"] for f in files}
    out, missing, no_owner = [], [], []
    for r in reqs:
        try:
            deadline = date.fromisoformat(r["deadline"])
        except ValueError:
            raise DomainError(f"截止日期格式错误：{r['req']}")
        required = r["required"].lower() in {"yes", "y", "true"}
        satisfied = r["req"] in have or not required
        days = (deadline - as_of).days
        if required and not satisfied:
            missing.append(f"{r['req']}：{r['section']}，截止 {deadline}（还剩 {days} 天）")
        if required and not r["owner"].strip():
            no_owner.append(r["req"])
        out.append(
            [
                r["req"],
                "必备" if required else "可选",
                r["owner"] or "缺负责人",
                f"{days} 天",
                "已交" if satisfied else "缺材料",
            ]
        )
    status = "partial" if missing else "ok"
    summary = f"{len(missing)} 件材料缺失，{len(no_owner)} 项没有负责人。"
    sections = [
        table_section("材料目录", ["条件", "类型", "负责人", "距截止", "状态"], out),
        list_section("缺件", missing or ["材料齐套。"]),
    ]
    return finish(
        status,
        "申报材料齐套",
        summary,
        [
            {"label": "条件", "value": str(len(reqs))},
            {"label": "缺件", "value": str(len(missing)), "tone": "bad" if missing else "good"},
            {"label": "无负责人", "value": str(len(no_owner)), "tone": "bad" if no_owner else "good"},
        ],
        sections,
        "材料目录.csv",
        ["req", "type", "owner", "days", "status"],
        out,
    )
