from __future__ import annotations

import io
import json
import zipfile
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from grant_binder.adapters import db
from grant_binder.app import service
from grant_binder.domain.completeness import (
    DomainError,
    build_packet,
    evaluate,
    packet_rows,
    version_diff,
)

TZ = ZoneInfo("Asia/Shanghai")
T0 = datetime(2026, 11, 30, 10, 0, tzinfo=TZ)


def bundle():
    app = db.application("APP-MICRO-2027")
    call = db.call(app["call_version_id"])
    return (
        app,
        call,
        db.requirements(app["call_version_id"]),
        db.attachments(),
        db.confirmations(app["id"]),
    )


def test_seed_business_expectation_and_readiness():
    snap = db.snapshot("APP-MICRO-2027", as_of=T0)
    assert snap["counts"]["required"] == 7
    assert snap["counts"]["ok"] == 3
    assert snap["counts"]["missing"] == 2
    assert snap["counts"]["review"] == 2
    assert snap["counts"]["optional_open"] == 1
    assert snap["counts"]["no_owner"] == 1
    assert snap["counts"]["stale"] == 1
    assert snap["ready"] is False
    assert "3 项齐套" in snap["summary"]
    stored = db.check("CHK-MICRO-2027-R2")
    assert stored["application_revision"] == 2
    assert stored["snapshot"]["application"]["revision"] == 2
    assert db.application("APP-MICRO-2027")["revision"] == 3


def test_version_diff_marks_changed_and_added_without_losing_old_confirmation():
    current = db.call("CALL-MICRO-2027-V2")
    old = db.call("CALL-MICRO-2027-V1")
    diff = version_diff(old, current, old["requirements"], current["requirements"])
    assert diff["added"]
    assert any(change["code"] == "A02" for change in diff["changed"])
    assert "A07" in diff["affected_codes"]
    assert "A02" in [row["code"] for row in diff["changed"]]
    # The v1 confirmation still exists in the confirmation table.
    confirms = db.confirmations("APP-MICRO-2027")
    a02 = next(row for row in confirms if row["requirement_id"] == "REQ-A02")
    assert a02["confirmed_version_id"] == "CALL-MICRO-2027-V1"
    assert a02["state"] == "confirmed"


def test_renewal_applicant_does_not_require_first_time_declaration():
    app, call, reqs, atts, confirms = bundle()
    app = {**app, "applicant_type": "renewal"}
    result = evaluate(app, call, reqs, atts, confirms, as_of=T0)
    a05 = next(item for item in result["items"] if item["code"] == "A05")
    assert a05["status"] == "not_applicable"
    assert result["counts"]["required"] == 6


def test_optional_and_required_distinction():
    snap = db.snapshot("APP-MICRO-2027", as_of=T0)
    a08 = next(item for item in snap["items"] if item["code"] == "A08")
    a04 = next(item for item in snap["items"] if item["code"] == "A04")
    assert a08["status"] == "optional_open"
    assert a04["status"] == "missing"
    assert a04["owner"] == "陈禾"


def test_expired_attachment_and_missing_owner_are_review_reasons():
    snap = db.snapshot("APP-MICRO-2027", as_of=T0)
    a07 = next(item for item in snap["items"] if item["code"] == "A07")
    assert a07["status"] == "review"
    assert any("早于计划提交日" in reason for reason in a07["reasons"])
    assert a07["owner_missing"] is True
    assert any("没有负责人" in reason for reason in a07["reasons"])


def test_packet_has_logical_section_order_and_actual_notes():
    snap = db.snapshot("APP-MICRO-2027", as_of=T0)
    rows = packet_rows(snap["items"])
    assert rows[0]["folder"].startswith("01_资格材料/")
    assert rows[-1]["folder"].startswith("06_展示材料/")
    missing = next(row for row in rows if row["code"] == "A04")
    assert "_缺件说明.txt" in missing["files"]
    assert "还没有已上传" in missing["note"]


def test_packet_is_deterministic_and_contains_manifest_and_seed_file():
    snap = db.snapshot("APP-MICRO-2027", as_of=T0)
    contents = service._load_contents(snap)
    first = build_packet(snap, contents)["packet"]
    second = build_packet(snap, contents)["packet"]
    assert first == second
    with zipfile.ZipFile(io.BytesIO(first)) as archive:
        names = archive.namelist()
        assert any(name.endswith("manifest.json") for name in names)
        assert any("A04_预算明细/_缺件说明.txt" in name for name in names)
        assert any("A01_主体资格证明" in name for name in names)
        manifest = json.loads(archive.read(next(name for name in names if name.endswith("manifest.json"))))
        assert manifest["counts"]["missing"] == 2
        assert manifest["ready"] is False


def test_export_csv_and_markdown_match_snapshot():
    rec = db.create_check("APP-MICRO-2027", as_of=T0)
    csv_bytes, csv_name = service.export_for_check(rec["id"], "csv")
    md_bytes, md_name = service.export_for_check(rec["id"], "md")
    assert csv_name.endswith(".csv")
    assert md_name.endswith(".md")
    assert "预算明细" in csv_bytes.decode("utf-8")
    assert "申报材料核对表" in md_bytes.decode("utf-8")
    packet, _, _ = service.packet_for_check(rec["id"])
    assert packet.startswith(b"PK")


def test_parse_requirements_rejects_bad_csv():
    with pytest.raises(DomainError):
        service.parse_requirements_text("code,title\nA01,主体资格")
    with pytest.raises(DomainError):
        service.parse_requirements_text("code,title,section\nA01,主体资格,资格材料\nA01,重复,资格材料")


def test_domain_datetime_handles_date_only():
    app, call, reqs, atts, confirms = bundle()
    result = evaluate(app, call, reqs, atts, confirms, as_of=T0)
    assert result["deadline_at"].startswith("2026-12-22T17:00:00")
    assert result["target_submit_at"].startswith("2026-12-20T15:00:00")
    assert result["timezone"] == "Asia/Shanghai"


def test_missing_attachment_can_be_waived_only_if_not_required():
    from grant_binder.adapters import db as db_module

    with pytest.raises(DomainError, match="必备材料不能"):
        db_module.save_confirmation("APP-MICRO-2027", "REQ-A04", "waived", "不适用", "测试", 3)
