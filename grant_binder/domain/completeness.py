"""申报条款的适用性、齐套判断、版本差异与提交目录。

这个模块只做业务判断，不访问数据库、文件系统或 Web 层。
"""

from __future__ import annotations

import csv
import io
import json
import re
import zipfile
from datetime import date, datetime, time
from typing import Any
from zoneinfo import ZoneInfo

from ._base import DomainError, NotFound, RevisionConflict

DEFAULT_TZ = "Asia/Shanghai"
TZ = ZoneInfo(DEFAULT_TZ)
STATUS_LABELS = {
    "ok": "已齐套",
    "missing": "缺材料",
    "review": "待核实",
    "optional_open": "可选未交",
    "waived": "已豁免",
    "not_applicable": "不适用",
}
STATUS_TONES = {
    "ok": "good",
    "missing": "bad",
    "review": "warn",
    "optional_open": "muted",
    "waived": "muted",
    "not_applicable": "muted",
}
TYPE_LABELS = {"required": "必备", "conditional": "条件必备", "optional": "可选"}
APPLIES_LABELS = {
    "all": "全部申请者",
    "first_time": "首次申请者",
    "renewal": "续期申请者",
    "has_partner": "有合作单位",
}
CHANNEL_LABELS = {"online": "线上系统", "email": "邮件", "in_person": "现场递交"}
PRIORITY = {"missing": 0, "review": 1, "optional_open": 2, "waived": 3, "ok": 4, "not_applicable": 5}
SECTION_ORDER = ["资格材料", "运营材料", "项目材料", "财务材料", "合作材料", "展示材料"]


def section_rank(name: str) -> int:
    try:
        return SECTION_ORDER.index(name)
    except ValueError:
        return len(SECTION_ORDER) + 1


def as_datetime(value: Any, tz: str = DEFAULT_TZ) -> datetime:
    """把数据库值、日期或 ISO 字符串统一为带时区的时间。"""
    zone = ZoneInfo(tz or DEFAULT_TZ)
    if isinstance(value, datetime):
        return value.replace(tzinfo=zone) if value.tzinfo is None else value.astimezone(zone)
    if isinstance(value, date):
        return datetime.combine(value, time(17, 0), zone)
    raw = str(value or "").strip()
    if not raw:
        raise DomainError("缺少日期时间")
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError as exc:
        raise DomainError(f"日期时间格式不正确：{raw}") from exc
    return parsed.replace(tzinfo=zone) if parsed.tzinfo is None else parsed.astimezone(zone)


def as_date(value: Any) -> date | None:
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value).strip())
    except ValueError as exc:
        raise DomainError(f"日期格式不正确：{value}") from exc


def _applies(requirement: dict[str, Any], application: dict[str, Any]) -> tuple[bool, str]:
    applies_to = str(requirement.get("applies_to") or "all")
    applicant_type = str(application.get("applicant_type") or "first_time")
    has_partner = bool(application.get("has_partner"))
    if applies_to == "all":
        return True, "所有申请者"
    if applies_to == "first_time":
        return (applicant_type == "first_time", "仅首次申请者")
    if applies_to == "renewal":
        return (applicant_type == "renewal", "仅续期申请者")
    if applies_to == "has_partner":
        return (has_partner, "仅限有合作单位")
    return False, f"未知适用范围：{applies_to}"


def _attachment_ok(attachment: dict[str, Any], target_date: date) -> tuple[bool, str]:
    if not attachment.get("verified"):
        return False, "附件尚未核验"
    expires = as_date(attachment.get("expires_at"))
    if expires and expires < target_date:
        return False, f"附件有效期到 {expires.isoformat()}，早于计划提交日"
    return True, "附件已核验"


def _deadline_label(delta_days: int) -> str:
    if delta_days < 0:
        return f"已超 {abs(delta_days)} 天"
    if delta_days == 0:
        return "今天截止"
    return f"还剩 {delta_days} 天"


def evaluate(
    application: dict[str, Any],
    call: dict[str, Any],
    requirements: list[dict[str, Any]],
    attachments: list[dict[str, Any]],
    confirmations: list[dict[str, Any]],
    as_of: datetime | None = None,
    stale_ids: set[str] | None = None,
) -> dict[str, Any]:
    """按已录条件生成一份可解释的齐套结论。"""
    tz = str(application.get("timezone") or call.get("deadline_tz") or DEFAULT_TZ)
    current = as_of or datetime.now(ZoneInfo(tz))
    current = current.astimezone(ZoneInfo(tz)) if current.tzinfo else current.replace(tzinfo=ZoneInfo(tz))
    target = as_datetime(application.get("target_submit_at") or call.get("deadline_at"), tz)
    deadline = as_datetime(call.get("deadline_at"), tz)
    target_date = target.date()
    stale_ids = stale_ids or set()

    by_req: dict[str, list[dict[str, Any]]] = {}
    for attachment in attachments:
        by_req.setdefault(str(attachment.get("requirement_id")), []).append(attachment)
    confirm_by_req = {str(item.get("requirement_id")): item for item in confirmations}

    items: list[dict[str, Any]] = []
    for requirement in requirements:
        applies, applies_reason = _applies(requirement, application)
        req_id = str(requirement["id"])
        req_attachments = sorted(
            by_req.get(req_id, []),
            key=lambda item: (bool(item.get("verified")), str(item.get("created_at") or "")),
            reverse=True,
        )
        confirmation = confirm_by_req.get(req_id, {})
        confirmation_state = str(confirmation.get("state") or "open")
        stale = (
            req_id in stale_ids
            and confirmation_state == "confirmed"
            and str(confirmation.get("confirmed_version_id") or "") not in ("", str(application.get("call_version_id")))
        )
        reasons: list[str] = []
        files = [str(item.get("filename") or "") for item in req_attachments if item.get("filename")]
        status = "ok"

        if not applies:
            status = "not_applicable"
            reasons.append(applies_reason)
        elif not req_attachments and str(requirement.get("requirement_type")) == "optional":
            status = "optional_open"
            reasons.append("可选材料尚未上传")
        elif not req_attachments:
            status = "missing"
            reasons.append("还没有已上传的附件")
        else:
            valid_files = []
            for attachment in req_attachments:
                ok, reason = _attachment_ok(attachment, target_date)
                if ok:
                    valid_files.append(attachment)
                else:
                    reasons.append(reason)
            if not valid_files:
                status = "review"
            if confirmation_state == "waived" and str(requirement.get("requirement_type")) != "required":
                status = "waived"
                reasons.append("已登记豁免，保留原因")
            elif not confirmation or confirmation_state == "open":
                status = "review"
                reasons.append("尚未人工确认")
            elif stale:
                status = "review"
                reasons.append("通知版本已变化，旧确认需复核")
            elif confirmation_state != "confirmed":
                status = "review"
                reasons.append("确认状态不是已确认")

        if str(requirement.get("status")) == "needs_review" and status not in ("not_applicable", "optional_open"):
            status = "review"
            reasons.append("通知原文的条件仍有歧义")
        owner = str(requirement.get("owner") or "").strip()
        owner_missing = applies and not owner
        if owner_missing:
            reasons.append("没有负责人")
            if status in ("ok", "waived"):
                status = "review"
        due = as_date(requirement.get("due_at"))
        days_left = (due - current.date()).days if due else None
        if due and due < target_date and status in ("missing", "review"):
            reasons.append(f"条款截止 {due.isoformat()} 早于计划提交日")
        if due and due < current.date() and status in ("missing", "review"):
            reasons.append("条款截止已过")

        items.append(
            {
                **requirement,
                "applies": applies,
                "applies_reason": applies_reason,
                "attachments": req_attachments,
                "confirmation": confirmation,
                "confirmation_state": confirmation_state,
                "stale_confirmation": stale,
                "status": status,
                "status_label": STATUS_LABELS[status],
                "tone": STATUS_TONES[status],
                "reasons": list(dict.fromkeys(reasons)),
                "owner_missing": owner_missing,
                "due_date": due.isoformat() if due else "",
                "days_left": days_left,
                "days_label": _deadline_label(days_left) if days_left is not None else "无单独截止",
                "files": files,
                "type_label": TYPE_LABELS.get(str(requirement.get("requirement_type")), "必备"),
                "applies_label": APPLIES_LABELS.get(str(requirement.get("applies_to")), "全部申请者"),
            }
        )

    items.sort(key=lambda item: (PRIORITY.get(item["status"], 9), item.get("due_date") or "9999-12-31", item["code"]))
    applicable = [item for item in items if item["applies"]]
    counts = {
        "total": len(items),
        "applicable": len(applicable),
        "required": len([item for item in applicable if item["requirement_type"] in ("required", "conditional")]),
        "ok": len([item for item in applicable if item["status"] == "ok"]),
        "missing": len([item for item in applicable if item["status"] == "missing"]),
        "review": len([item for item in applicable if item["status"] == "review"]),
        "optional_open": len([item for item in applicable if item["status"] == "optional_open"]),
        "waived": len([item for item in applicable if item["status"] == "waived"]),
        "not_applicable": len([item for item in items if not item["applies"]]),
        "no_owner": len([item for item in applicable if item["owner_missing"]]),
        "stale": len([item for item in applicable if item["stale_confirmation"]]),
    }
    deadline_days = (deadline.date() - current.date()).days
    target_days = (target.date() - current.date()).days
    ready = counts["missing"] == 0 and counts["review"] == 0 and counts["no_owner"] == 0
    summary = (
        f"{counts['required']} 项应提交：{counts['ok']} 项齐套、{counts['missing']} 项缺件、"
        f"{counts['review']} 项待核实；{counts['optional_open']} 项可选未交。"
    )
    return {
        "items": items,
        "counts": counts,
        "ready": ready,
        "summary": summary,
        "as_of": current.isoformat(),
        "deadline_at": deadline.isoformat(),
        "target_submit_at": target.isoformat(),
        "deadline_days": deadline_days,
        "target_days": target_days,
        "deadline_label": _deadline_label(deadline_days),
        "target_label": _deadline_label(target_days),
        "timezone": tz,
        "channel_label": CHANNEL_LABELS.get(str(application.get("submission_channel")), "线上系统"),
    }


def version_diff(
    old_call: dict[str, Any],
    new_call: dict[str, Any],
    old_requirements: list[dict[str, Any]],
    new_requirements: list[dict[str, Any]],
) -> dict[str, Any]:
    """对比两版通知，标出新增、删除和字段变化。"""
    old = {str(item["code"]): item for item in old_requirements}
    new = {str(item["code"]): item for item in new_requirements}
    fields = [
        ("title", "材料名称"),
        ("requirement_type", "类型"),
        ("applies_to", "适用条件"),
        ("condition_key", "条件键"),
        ("due_at", "截止日期"),
        ("owner", "负责人"),
        ("source_location", "原文位置"),
        ("status", "条款状态"),
    ]
    changes: list[dict[str, Any]] = []
    for code in sorted(set(old) & set(new)):
        changed = []
        for field, label in fields:
            left, right = str(old[code].get(field) or ""), str(new[code].get(field) or "")
            if left != right:
                changed.append({"field": field, "label": label, "old": left, "new": right})
        if changed:
            changes.append(
                {
                    "id": new[code]["id"],
                    "old_id": old[code]["id"],
                    "code": new[code]["code"],
                    "title": new[code]["title"],
                    "changes": changed,
                }
            )
    return {
        "old_call": old_call,
        "new_call": new_call,
        "added": [new[key] for key in sorted(set(new) - set(old))],
        "removed": [old[key] for key in sorted(set(old) - set(new))],
        "changed": changes,
        "call_changes": [
            {
                "label": "截止时间",
                "old": str(old_call.get("deadline_at") or ""),
                "new": str(new_call.get("deadline_at") or ""),
            },
            {
                "label": "发布日期",
                "old": str(old_call.get("published_on") or ""),
                "new": str(new_call.get("published_on") or ""),
            },
        ],
        "affected_codes": [item["code"] for item in changes]
        + [item["code"] for item in new.values() if item["code"] not in old],
        "affected_ids": [item["id"] for item in changes]
        + [item["id"] for item in new.values() if item["code"] not in old],
    }


def _safe_name(value: str, limit: int = 48) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|\r\n]+', "_", value).strip(" ._")
    return (cleaned or "未命名")[:limit]


def packet_rows(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """把已评估条款变成实际目录行，缺件也有可打开的说明文件。"""
    rows = []
    sections = sorted(
        {str(item.get("section") or "其他材料") for item in items if item["applies"]},
        key=lambda name: (section_rank(name), name),
    )
    for section in sections:
        section_no = sections.index(section) + 1
        for item in [
            entry for entry in items if entry["applies"] and str(entry.get("section") or "其他材料") == section
        ]:
            folder = f"{section_no:02d}_{_safe_name(section)}/{_safe_name(item['code'] + '_' + item['title'])}"
            files = [str(att.get("filename") or "") for att in item.get("attachments", []) if att.get("filename")]
            note = "；".join(item.get("reasons", []))
            if item["status"] in ("missing", "review", "optional_open"):
                note_name = "_缺件说明.txt" if item["status"] == "missing" else "_待核验说明.txt"
                files.append(note_name)
            rows.append(
                {
                    "section": section,
                    "folder": folder,
                    "code": item["code"],
                    "title": item["title"],
                    "type_label": item["type_label"],
                    "applies_label": item["applies_label"],
                    "owner": item.get("owner") or "缺负责人",
                    "due_date": item.get("due_date") or "无单独截止",
                    "status": item["status"],
                    "status_label": item["status_label"],
                    "files": files,
                    "note": note or "已核验，可直接提交",
                }
            )
    return rows


def _manifest_csv(rows: list[dict[str, Any]]) -> str:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(
        ["序号", "材料编号", "材料名称", "类型", "适用条件", "负责人", "截止日期", "状态", "目录", "文件", "说明"]
    )
    for index, row in enumerate(rows, 1):
        writer.writerow(
            [
                index,
                row["code"],
                row["title"],
                row["type_label"],
                row["applies_label"],
                row["owner"],
                row["due_date"],
                row["status_label"],
                row["folder"],
                "；".join(row["files"]),
                row["note"],
            ]
        )
    return out.getvalue()


def _manifest_md(snapshot: dict[str, Any], rows: list[dict[str, Any]]) -> str:
    application = snapshot["application"]
    call = snapshot["call"]
    counts = snapshot["counts"]
    lines = [
        f"# {application['applicant_name']} · 申报材料核对表",
        "",
        f"- 通知：{call['title']}（{call['version_label']}）",
        f"- 依据版本：{call['id']}；申请版本：r{application['revision']}",
        f"- 截止：{snapshot['deadline_at']}（{snapshot['timezone']}）",
        f"- 计划提交：{snapshot['target_submit_at']}（{snapshot['timezone']}）",
        f"- 核对时间：{snapshot['as_of']}",
        f"- 结论：{counts['required']} 项应提交，{counts['ok']} 齐套，{counts['missing']} 缺件，{counts['review']} 待核实。",
        "",
        "## 实际提交目录",
        "",
        "| 序号 | 材料 | 状态 | 目录 | 文件 |",
        "| ---: | --- | --- | --- | --- |",
    ]
    for index, row in enumerate(rows, 1):
        lines.append(
            f"| {index} | {row['code']} {row['title']} | {row['status_label']} | {row['folder']} | {'；'.join(row['files'])} |"
        )
    lines += ["", "## 待处理", ""]
    issues = [row for row in rows if row["status"] in ("missing", "review")]
    if issues:
        for row in issues:
            lines.append(f"- **{row['code']} {row['title']}**：{row['note']}")
    else:
        lines.append("- 无缺件；所有应提交材料已核验。")
    lines += ["", "> 本表由 Grant Binder 的同一份核对结果生成，页面、CSV 与材料包使用同一快照。"]
    return "\n".join(lines) + "\n"


def _note_text(snapshot: dict[str, Any], row: dict[str, Any]) -> str:
    return "\n".join(
        [
            f"材料：{row['code']} {row['title']}",
            f"状态：{row['status_label']}",
            f"负责人：{row['owner']}",
            f"截止：{row['due_date']}",
            f"说明：{row['note']}",
            f"申报：{snapshot['application']['applicant_name']}",
            f"依据：{snapshot['call']['title']} / {snapshot['call']['version_label']}",
            "请补齐或核验后重新生成提交目录。",
            "",
        ]
    )


def build_packet(
    snapshot: dict[str, Any],
    attachment_contents: dict[str, bytes] | None = None,
    generated_at: str | None = None,
) -> dict[str, bytes]:
    """生成可实际解压的提交目录 ZIP，固定时间戳便于同版本复算。"""
    attachment_contents = attachment_contents or {}
    rows = packet_rows(snapshot["items"])
    root = _safe_name(
        f"{snapshot['application']['id']}_{snapshot['call']['version_label']}_r{snapshot['application']['revision']}"
    )
    stamp = generated_at or str(snapshot.get("as_of") or "2026-11-30T10:30:00+08:00")
    files: dict[str, bytes] = {}
    notice = [
        f"{snapshot['application']['applicant_name']} · 申报提交目录",
        "",
        f"通知：{snapshot['call']['title']}",
        f"通知版本：{snapshot['call']['version_label']} / {snapshot['call']['id']}",
        f"申请：{snapshot['application']['id']} / r{snapshot['application']['revision']}",
        f"计划提交：{snapshot['target_submit_at']}（{snapshot['timezone']}）",
        f"核对时间：{stamp}",
        f"结论：{snapshot['summary']}",
        "",
        "目录中的 _缺件说明.txt 和 _待核验说明.txt 是待处理提示，不是已提交材料。",
        "正式提交前请按 manifest 再核对一次文件名、版本和盖章页。",
        "",
    ]
    files[f"{root}/00_提交说明.txt"] = "\n".join(notice).encode("utf-8")
    for row in rows:
        base = f"{root}/{row['folder']}"
        item = next(item for item in snapshot["items"] if item["code"] == row["code"])
        for attachment in item.get("attachments", []):
            filename = str(attachment.get("filename") or "")
            if not filename:
                continue
            content = attachment_contents.get(str(attachment.get("id")))
            target = f"{base}/{_safe_name(filename, 96)}"
            files[target] = content if content is not None else f"附件原文件未找到：{filename}\n".encode("utf-8")
        if row["status"] in ("missing", "review", "optional_open"):
            note_name = "_缺件说明.txt" if row["status"] == "missing" else "_待核验说明.txt"
            files[f"{base}/{note_name}"] = _note_text(snapshot, row).encode("utf-8")

    manifest = {
        "application": snapshot["application"],
        "call": snapshot["call"],
        "counts": snapshot["counts"],
        "summary": snapshot["summary"],
        "ready": snapshot["ready"],
        "as_of": snapshot["as_of"],
        "generated_at": stamp,
        "root": root,
        "rows": rows,
    }
    files[f"{root}/manifest.json"] = json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2).encode("utf-8")
    files[f"{root}/submission-manifest.csv"] = _manifest_csv(rows).encode("utf-8")
    files[f"{root}/submission-checklist.md"] = _manifest_md(snapshot, rows).encode("utf-8")

    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for name in sorted(files):
            info = zipfile.ZipInfo(name, date_time=(2026, 11, 30, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            archive.writestr(info, files[name])
    return {"packet": out.getvalue(), "manifest": manifest, "files": files}


__all__ = [
    "APPLIES_LABELS",
    "CHANNEL_LABELS",
    "DEFAULT_TZ",
    "DomainError",
    "NotFound",
    "RevisionConflict",
    "STATUS_LABELS",
    "TYPE_LABELS",
    "as_date",
    "as_datetime",
    "build_packet",
    "evaluate",
    "packet_rows",
    "version_diff",
]
