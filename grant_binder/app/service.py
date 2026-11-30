"""Grant Binder 应用用例：通知、条款、附件、齐套检查和提交包。"""

from __future__ import annotations

import csv
import io
from datetime import date, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from grant_binder.adapters import db
from grant_binder.domain.completeness import (
    APPLIES_LABELS,
    CHANNEL_LABELS,
    DEFAULT_TZ,
    TYPE_LABELS,
    build_packet,
    packet_rows,
    section_rank,
    version_diff,
)
from grant_binder.domain.engine import run as legacy_run
from grant_binder.domain.reconcile import DomainError

ROOT = Path(__file__).resolve().parents[2]


def _display(value: str) -> str:
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return dt.strftime("%Y-%m-%d %H:%M")
    except ValueError:
        return str(value or "")


def _date_display(value: str) -> str:
    try:
        return date.fromisoformat(str(value)).strftime("%Y-%m-%d")
    except ValueError:
        return str(value or "")


def _app_with_display(app: dict[str, Any]) -> dict[str, Any]:
    data = dict(app)
    data["target_display"] = _display(str(app.get("target_submit_at") or ""))
    data["type_label"] = "首次申请" if app.get("applicant_type") == "first_time" else "续期申请"
    data["channel_label"] = CHANNEL_LABELS.get(str(app.get("submission_channel")), "线上系统")
    return data


def _call_with_display(call: dict[str, Any]) -> dict[str, Any]:
    data = dict(call)
    data["deadline_display"] = _display(str(call.get("deadline_at") or ""))
    data["published_display"] = _date_display(str(call.get("published_on") or ""))
    return data


def _diff_for_call(call_id: str) -> dict[str, Any] | None:
    current = db.call(call_id)
    if not current.get("supersedes_id"):
        return None
    old = db.call(str(current["supersedes_id"]))
    return version_diff(old, current, old["requirements"], current["requirements"])


def _items_with_display(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    for item in items:
        item["due_display"] = _date_display(str(item.get("due_at") or "")) if item.get("due_at") else "无单独截止"
        item["attachments"] = [
            {
                **attachment,
                "created_display": _display(str(attachment.get("created_at") or "")),
                "expires_display": _date_display(str(attachment.get("expires_at") or ""))
                if attachment.get("expires_at")
                else "",
            }
            for attachment in item.get("attachments", [])
        ]
    return items


def _groups(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    groups: list[dict[str, Any]] = []
    for item in items:
        if not item.get("applies"):
            continue
        name = str(item.get("section") or "其他材料")
        group = next((g for g in groups if g["name"] == name), None)
        if group is None:
            group = {"name": name, "items": [], "missing": 0, "review": 0, "ok": 0, "index": len(groups) + 1}
            groups.append(group)
        group["items"].append(item)
        if item["status"] == "missing":
            group["missing"] += 1
        elif item["status"] == "review":
            group["review"] += 1
        elif item["status"] == "ok":
            group["ok"] += 1
    groups.sort(key=lambda group: (section_rank(group["name"]), group["name"]))
    for index, group in enumerate(groups, 1):
        group["index"] = index
    return groups


def _packet_preview(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    groups: list[dict[str, Any]] = []
    for row in rows:
        section = row["section"]
        group = next((g for g in groups if g["name"] == section), None)
        if group is None:
            group = {"name": section, "rows": [], "index": len(groups) + 1}
            groups.append(group)
        group["rows"].append(row)
    return groups


def _snapshot_context(snap: dict[str, Any], app_id: str = "") -> dict[str, Any]:
    app = _app_with_display(snap["application"])
    call = _call_with_display(snap["call"])
    items = _items_with_display(snap["items"])
    rows = packet_rows(items)
    diff = _diff_for_call(str(app["call_version_id"]))
    checks = db.checks(8)
    last_check = checks[0] if checks else None
    check_stale = bool(last_check and last_check.get("application_revision") != app.get("revision"))
    return {
        "application": app,
        "call": call,
        "items": items,
        "counts": snap["counts"],
        "summary": snap["summary"],
        "ready": snap["ready"],
        "as_of": snap["as_of"],
        "as_of_display": _display(str(snap["as_of"])),
        "deadline_at": snap["deadline_at"],
        "deadline_display": _display(str(snap["deadline_at"])),
        "deadline_days": snap["deadline_days"],
        "deadline_label": snap["deadline_label"],
        "target_submit_at": snap["target_submit_at"],
        "target_display": _display(str(snap["target_submit_at"])),
        "target_days": snap["target_days"],
        "target_label": snap["target_label"],
        "timezone": snap["timezone"],
        "channel_label": snap["channel_label"],
        "groups": _groups(items),
        "packet_rows": rows,
        "packet_groups": _packet_preview(rows),
        "checks": checks,
        "last_check": last_check,
        "check_stale": check_stale,
        "diff": diff,
        "affected_count": len(diff["affected_ids"]) if diff else 0,
        "applied_ids": set(diff["affected_ids"]) if diff else set(),
        "calls": db.calls(),
        "legacy": db.legacy_records(4),
    }


def dashboard(application_id: str = "", as_of: datetime | None = None) -> dict[str, Any]:
    snap = db.snapshot(application_id, as_of=as_of)
    context = _snapshot_context(snap, application_id)
    context["next_due"] = next(
        (item for item in context["items"] if item["applies"] and item["status"] in ("missing", "review")),
        None,
    )
    context["ownerless"] = [item for item in context["items"] if item["applies"] and item["owner_missing"]]
    context["actions"] = [
        item for item in context["items"] if item["applies"] and item["status"] in ("missing", "review")
    ][:5]
    return context


def requirements_page(state: str = "all") -> dict[str, Any]:
    context = dashboard()
    allowed = {"all", "missing", "review", "ok", "optional"}
    if state not in allowed:
        state = "all"
    items = context["items"]
    if state == "optional":
        items = [item for item in items if item["status"] == "optional_open"]
    elif state != "all":
        items = [item for item in items if item["status"] == state]
    return {**context, "filtered": items, "filter_state": state}


def requirement_detail(req_id: str) -> dict[str, Any]:
    req = db.requirement(req_id)
    call = db.call(str(req["call_version_id"]))
    app = db.application()
    attachments = db.attachments(req_id)
    confirmations = db.confirmations(str(app["id"]))
    confirmation = next((c for c in confirmations if c["requirement_id"] == req_id), None)
    snap = db.snapshot(str(app["id"]))
    item = next((i for i in snap["items"] if i["id"] == req_id), None)
    events = [event for event in db.confirmation_events(str(app["id"]), 100) if event["requirement_id"] == req_id]
    return {
        "requirement": {
            **req,
            "due_display": _date_display(str(req.get("due_at") or "")) if req.get("due_at") else "无单独截止",
            "type_label": TYPE_LABELS.get(str(req.get("requirement_type")), "必备"),
            "applies_label": APPLIES_LABELS.get(str(req.get("applies_to")), "全部申请者"),
        },
        "call": _call_with_display(call),
        "application": _app_with_display(app),
        "attachments": attachments,
        "item": item,
        "confirmation": confirmation,
        "events": events,
        "base_revision": app["revision"],
        "req_revision": req["revision"],
    }


def attachment_list() -> dict[str, Any]:
    context = dashboard()
    requirements = {item["id"]: item for item in context["items"]}
    attachments = db.attachments()
    for attachment in attachments:
        req = requirements.get(str(attachment["requirement_id"]), {})
        attachment["requirement_code"] = req.get("code", "")
        attachment["requirement_title"] = req.get("title", "")
        attachment["requirement_status"] = req.get("status", "")
        attachment["created_display"] = _display(str(attachment.get("created_at") or ""))
    return {**context, "attachments": attachments}


def calls_page() -> dict[str, Any]:
    rows = []
    for call in db.calls():
        item = _call_with_display(call)
        item["requirement_count"] = len(db.requirements(str(call["id"])))
        item["diff"] = _diff_for_call(str(call["id"]))
        rows.append(item)
    return {"calls": rows, "application": _app_with_display(db.application())}


def call_detail(call_id: str) -> dict[str, Any]:
    call = db.call(call_id)
    app = db.application()
    return {
        "call": _call_with_display(call),
        "requirements": [
            {**req, "due_display": _date_display(str(req.get("due_at") or "")) if req.get("due_at") else "无单独截止"}
            for req in call["requirements"]
        ],
        "application": _app_with_display(app),
        "diff": _diff_for_call(call_id),
        "is_current": call.get("id") == app.get("call_version_id"),
    }


def versions_page() -> dict[str, Any]:
    call_list = db.calls()
    latest = call_list[0] if call_list else None
    diff = _diff_for_call(str(latest["id"])) if latest else None
    return {
        "calls": [_call_with_display(call) for call in call_list],
        "diff": diff,
        "application": _app_with_display(db.application()),
    }


def application_detail() -> dict[str, Any]:
    context = dashboard()
    context["events"] = db.confirmation_events(str(context["application"]["id"]), 40)
    context["confirmations"] = db.confirmations(str(context["application"]["id"]))
    return context


def application_edit_context() -> dict[str, Any]:
    context = dashboard()
    app = context["application"]
    local_target = str(app.get("target_submit_at") or "")[:16]
    context["form"] = {**app, "target_local": local_target}
    return context


def check_list() -> list[dict[str, Any]]:
    rows = db.checks(40)
    for row in rows:
        row["checked_display"] = _display(str(row.get("checked_at") or ""))
    return rows


def check_detail(check_id: str) -> dict[str, Any]:
    rec = db.check(check_id)
    snap = rec["snapshot"]
    rows = packet_rows(snap["items"])
    return {
        "check": {**rec, "checked_display": _display(str(rec.get("checked_at") or ""))},
        "snapshot": snap,
        "rows": rows,
        "groups": _packet_preview(rows),
        "counts": snap["counts"],
        "application": _app_with_display(snap["application"]),
        "call": _call_with_display(snap["call"]),
    }


def _load_contents(snapshot: dict[str, Any]) -> dict[str, bytes]:
    contents: dict[str, bytes] = {}
    for item in snapshot.get("items", []):
        for attachment in item.get("attachments", []):
            contents[str(attachment["id"])] = db.load_attachment_bytes(attachment)
    return contents


def packet_for_check(check_id: str) -> tuple[bytes, str, dict[str, bytes]]:
    rec = db.check(check_id)
    snap = rec["snapshot"]
    built = build_packet(snap, _load_contents(snap), generated_at=str(rec.get("checked_at") or ""))
    filename = f"grant-binder-{check_id}.zip"
    return built["packet"], filename, built["files"]


def export_for_check(check_id: str, suffix: str) -> tuple[bytes, str]:
    packet, _, files = packet_for_check(check_id)
    if suffix == "zip":
        return packet, f"grant-binder-{check_id}.zip"
    wanted = "submission-manifest.csv" if suffix == "csv" else "submission-checklist.md"
    for name, content in files.items():
        if name.endswith("/" + wanted):
            return content, f"grant-binder-{check_id}-{wanted}"
    raise DomainError("核验单的导出文件不存在")


def create_check(application_id: str = "") -> dict[str, Any]:
    return db.create_check(application_id)


def update_application(app_id: str, base_revision: int, payload: dict[str, Any]) -> dict[str, Any]:
    return db.update_application(app_id, base_revision, payload)


def update_owner(req_id: str, base_revision: int, owner: str) -> dict[str, Any]:
    return db.update_requirement_owner(req_id, base_revision, owner)


def confirm(app_id: str, req_id: str, state: str, note: str, actor: str, base_revision: int) -> dict[str, Any]:
    return db.save_confirmation(app_id, req_id, state, note, actor, base_revision)


def upload(req_id: str, filename: str, content: bytes, content_type: str = "", note: str = "") -> dict[str, Any]:
    return db.save_attachment(req_id, filename, content, content_type, note)


def verify(attachment_id: str, verified: bool = True, note: str = "") -> dict[str, Any]:
    return db.verify_attachment(attachment_id, verified, note)


def draft_values(payload: dict[str, Any]) -> dict[str, str]:
    values = dict(payload.get("fields") or {})
    values.setdefault("title", "")
    values.setdefault("funder", "")
    values.setdefault("version_label", "通知草稿")
    values.setdefault("deadline_date", "")
    values.setdefault("deadline_time", "17:00")
    values.setdefault("deadline_tz", DEFAULT_TZ)
    values.setdefault("requirements_text", "")
    values.setdefault("source_text", "")
    return values


def parse_requirements_text(text: str) -> list[dict[str, Any]]:
    text = text.strip()
    if not text:
        raise DomainError("申报条款为空")
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise DomainError("申报条款缺少表头")
    required = {"code", "title", "section"}
    missing = [name for name in required if name not in reader.fieldnames]
    if missing:
        raise DomainError(f"申报条款缺少列：{', '.join(missing)}")
    rows = []
    for index, row in enumerate(reader, 2):
        clean = {(key or "").strip(): (value or "").strip() for key, value in row.items()}
        if not clean.get("code") or not clean.get("title"):
            raise DomainError(f"第 {index} 行缺少 code 或 title")
        if clean.get("due_at"):
            try:
                date.fromisoformat(clean["due_at"])
            except ValueError as exc:
                raise DomainError(f"第 {index} 行截止日期格式错误") from exc
        if clean.get("requirement_type", "required") not in ("required", "conditional", "optional"):
            raise DomainError(f"第 {index} 行材料类型无效")
        if clean.get("applies_to", "all") not in ("all", "first_time", "renewal", "has_partner"):
            raise DomainError(f"第 {index} 行适用条件无效")
        clean.setdefault("requirement_type", "required")
        clean.setdefault("applies_to", "all")
        clean.setdefault("owner", "")
        clean.setdefault("source_quote", "")
        clean.setdefault("source_location", "")
        rows.append(clean)
    if not rows:
        raise DomainError("申报条款没有数据行")
    codes = [str(row.get("code") or "") for row in rows]
    if len(codes) != len(set(codes)):
        raise DomainError("申报条款 code 重复")
    return rows


def create_call(payload: dict[str, Any]) -> dict[str, Any]:
    reqs = parse_requirements_text(str(payload.get("requirements_text") or ""))
    deadline_date = str(payload.get("deadline_date") or "").strip()
    deadline_time = str(payload.get("deadline_time") or "17:00").strip()
    if not deadline_date:
        raise DomainError("请填写截止日期")
    try:
        deadline_date_value = date.fromisoformat(deadline_date)
    except ValueError as exc:
        raise DomainError("截止日期格式应为 YYYY-MM-DD") from exc
    try:
        time_value = datetime.strptime(deadline_time, "%H:%M").time()
    except ValueError as exc:
        raise DomainError("截止时间格式应为 HH:MM") from exc
    tz_name = str(payload.get("deadline_tz") or DEFAULT_TZ)
    try:
        zone = ZoneInfo(tz_name)
    except Exception as exc:  # zoneinfo raises multiple errors for invalid keys
        raise DomainError(f"时区不可识别：{tz_name}") from exc
    deadline = datetime.combine(deadline_date_value, time_value, zone)
    call_payload = {
        **payload,
        "deadline_at": deadline.isoformat(),
        "deadline_tz": tz_name,
    }
    return db.create_call_draft(call_payload, reqs)


def legacy_execute(fields: dict[str, Any]) -> dict[str, Any]:
    result = legacy_run(fields)
    record_id = __import__("uuid").uuid4().hex[:12]
    db.save_legacy(fields, result, record_id)
    return {"id": record_id, "result": result, "summary": result.get("summary", "")}


def legacy_detail(record_id: str) -> dict[str, Any] | None:
    return db.get_record(record_id)


__all__ = [
    "application_detail",
    "application_edit_context",
    "attachment_list",
    "call_detail",
    "calls_page",
    "check_detail",
    "check_list",
    "confirm",
    "create_call",
    "create_check",
    "dashboard",
    "draft_values",
    "export_for_check",
    "legacy_detail",
    "legacy_execute",
    "packet_for_check",
    "parse_requirements_text",
    "requirement_detail",
    "requirements_page",
    "update_application",
    "update_owner",
    "upload",
    "verify",
    "versions_page",
]
