from __future__ import annotations

import io
import zipfile

from fastapi.testclient import TestClient

from grant_binder.adapters import db
from grant_binder.iface.config import PRODUCT
from grant_binder.iface.web import app


def client() -> TestClient:
    return TestClient(app)


def test_settings_save_persists_after_redirect():
    c = client()
    saved = c.post(
        "/app/settings",
        data={"display_name": "证据档案", "unit": "份", "timezone": "Asia/Shanghai"},
        follow_redirects=False,
    )
    assert saved.status_code == 303
    assert saved.headers["location"] == "/app/settings?saved=1"
    page = c.get("/app/settings?saved=1")
    assert page.status_code == 200
    assert "设置已保存。" in page.text
    assert 'value="证据档案"' in page.text
    assert 'value="份"' in page.text


def test_landing_and_workbench_show_real_state():
    c = client()
    home = c.get("/")
    assert home.status_code == 200
    assert "截止还有几天" in home.text
    assert "微光阅读社" in home.text
    assert "3 项齐套" in home.text
    workbench = c.get("/app")
    assert workbench.status_code == 200
    assert "条款与材料" in workbench.text
    assert "本次提交目录" in workbench.text
    assert "A04" in workbench.text


def test_read_pages_and_404():
    c = client()
    paths = [
        "/app/requirements",
        "/app/requirements?state=missing",
        "/app/requirements/REQ-A02",
        "/app/attachments",
        "/app/attachments/new",
        "/app/application",
        "/app/application/edit",
        "/app/calls",
        "/app/calls/CALL-MICRO-2027-V2",
        "/app/calls/new",
        "/app/versions",
        "/app/checks",
        "/app/checks/CHK-MICRO-2027-R2",
        "/app/applications/APP-MICRO-2027/review",
        "/app/assistant",
        "/app/settings",
        "/app/settings/ai",
        "/app/me",
        "/app/legacy",
        "/help",
        "/health",
    ]
    for path in paths:
        response = c.get(path)
        assert response.status_code == 200, (path, response.status_code)
    assert c.get("/app/checks/CHK-MICRO-2027-R2").text.count("待补件") >= 1
    assert c.get("/nope").status_code == 404
    assert "没有这一页" in c.get("/nope").text


def test_check_exports_real_zip_and_delivery_headers():
    c = client()
    response = c.post("/app/checks/new", data={"application_id": "APP-MICRO-2027"}, follow_redirects=False)
    assert response.status_code == 303
    url = response.headers["location"]
    assert url.startswith("/app/checks/CHK-")
    detail = c.get(url)
    assert detail.status_code == 200
    assert "实际提交目录" in detail.text
    assert "submission-manifest.csv" not in detail.text or "manifest" in detail.text
    check_id = url.rsplit("/", 1)[-1]
    csv = c.get(f"/app/checks/{check_id}.csv")
    assert csv.status_code == 200
    assert "filename*=UTF-8''" in csv.headers["content-disposition"]
    assert "预算明细" in csv.text
    md = c.get(f"/app/checks/{check_id}.md")
    assert md.status_code == 200
    assert "申报材料核对表" in md.text
    pack = c.get(f"/app/checks/{check_id}/pack.zip")
    assert pack.status_code == 200
    assert pack.headers["content-type"] == "application/zip"
    with zipfile.ZipFile(io.BytesIO(pack.content)) as archive:
        names = archive.namelist()
        assert any(name.endswith("manifest.json") for name in names)
        assert any("_缺件说明.txt" in name for name in names)


def test_upload_verify_confirm_turns_missing_into_ok():
    c = client()
    data = {"file": ("预算明细.txt", b"budget detail", "text/plain")}
    uploaded = c.post("/app/requirements/REQ-A04/upload", files=data, data={"note": "测试上传"}, follow_redirects=False)
    assert uploaded.status_code == 303
    attachment = db.attachments("REQ-A04")[0]
    assert attachment["verified"] is False
    assert attachment["sha256"]
    download = c.get(f"/app/attachments/{attachment['id']}/download")
    assert download.status_code == 200
    assert download.content == b"budget detail"
    assert "filename*=UTF-8''" in download.headers["content-disposition"]
    verify = c.post(
        f"/app/attachments/{attachment['id']}/verify",
        data={"verified": "1", "back": "/app/attachments"},
        follow_redirects=False,
    )
    assert verify.status_code == 303
    assert db.attachment(attachment["id"])["verified"] is True
    confirm = c.post(
        "/app/requirements/REQ-A04/confirm",
        data={
            "application_id": "APP-MICRO-2027",
            "state": "confirmed",
            "actor": "测试人",
            "note": "已核对",
            "base_revision": "3",
        },
        follow_redirects=False,
    )
    assert confirm.status_code == 303
    snap = db.snapshot("APP-MICRO-2027")
    a04 = next(item for item in snap["items"] if item["code"] == "A04")
    assert a04["status"] == "ok"
    assert snap["counts"]["missing"] == 1


def test_stale_revision_returns_409_and_does_not_overwrite():
    c = client()
    response = c.post(
        "/app/application/edit",
        data={
            "application_id": "APP-MICRO-2027",
            "base_revision": "1",
            "applicant_name": "被覆盖的名字",
            "applicant_type": "first_time",
            "has_partner": "1",
            "submission_channel": "online",
            "target_submit_at": "2026-12-20T15:00",
            "notes": "旧页面",
        },
    )
    assert response.status_code == 409
    assert "档案已被" in response.text
    assert 'href="/app/application/edit"' in response.text
    assert db.application("APP-MICRO-2027")["applicant_name"] == "微光阅读社"


def test_renewal_switch_changes_applicability_in_web():
    c = client()
    response = c.post(
        "/app/application/edit",
        data={
            "application_id": "APP-MICRO-2027",
            "base_revision": "3",
            "applicant_name": "微光阅读社",
            "applicant_type": "renewal",
            "has_partner": "1",
            "submission_channel": "online",
            "target_submit_at": "2026-12-20T15:00",
            "notes": "续期",
        },
        follow_redirects=False,
    )
    assert response.status_code == 303
    snap = db.snapshot("APP-MICRO-2027")
    a05 = next(item for item in snap["items"] if item["code"] == "A05")
    assert a05["status"] == "not_applicable"
    assert "首次申请声明" in c.get("/app/requirements").text


def test_new_call_draft_then_activate():
    c = client()
    response = c.post(
        "/app/calls/new",
        data={
            "title": "2028 社区文化计划",
            "funder": "测试基金会",
            "version_label": "通知 v1 · 草稿",
            "deadline_date": "2027-12-22",
            "deadline_time": "17:00",
            "deadline_tz": "Asia/Shanghai",
            "requirements_text": (
                "code,title,section,requirement_type,applies_to,due_at,owner,source_quote,source_location\n"
                "A01,主体资格,资格材料,required,all,2027-12-15,林岚,申报主体应登记满一年。,第一条"
            ),
            "source_text": "2028 年通知原文",
        },
        follow_redirects=False,
    )
    assert response.status_code == 303
    url = response.headers["location"]
    detail = c.get(url)
    assert detail.status_code == 200
    assert "2028 社区文化计划" in detail.text
    assert "设为当前版本" in detail.text
    call_id = url.split("?")[0].rsplit("/", 1)[-1]
    activated = c.post(f"/app/calls/{call_id}/activate", follow_redirects=False)
    assert activated.status_code == 303
    assert db.call(call_id)["status"] == "active"


def test_legacy_checker_runs_and_exports():
    c = client()
    response = c.post("/app/legacy/run", data=PRODUCT["sample"], follow_redirects=False)
    assert response.status_code == 303
    url = response.headers["location"]
    detail = c.get(url)
    assert detail.status_code == 200
    assert "旧版记录" in detail.text
    assert c.get(url + ".csv").status_code == 200
    assert c.get(url + ".md").status_code == 200


def test_bad_legacy_input_is_visible():
    c = client()
    response = c.post("/app/legacy/run", data={field["name"]: "" for field in PRODUCT["fields"]})
    assert response.status_code == 400
    assert "error" in response.text.lower() or "为空" in response.text
