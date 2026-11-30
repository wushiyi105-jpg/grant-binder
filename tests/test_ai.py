from __future__ import annotations

import re

from fastapi.testclient import TestClient

from grant_binder.iface import web
from grant_binder.iface.settings_store import SettingsStore
from grant_binder.ports.model_client import ModelError

AI_FIELDS = {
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
}


class FakeModel:
    def __init__(self, fields):
        self.fields = fields

    def propose_fields(self, text: str):
        assert text.strip()
        return {"fields": {key: str(value) for key, value in self.fields.items()}, "model": "fake-model"}

    def test_connection(self):
        return None


class FailingModel:
    def propose_fields(self, text: str):
        raise ModelError("timeout", "模型请求超过 20 秒")

    def test_connection(self):
        raise ModelError("http", "Key 无效或没有权限")


def _store(tmp_path):
    return SettingsStore(tmp_path / "settings.json")


def test_settings_save_encrypts_key_without_calling_model(tmp_path, monkeypatch):
    store = _store(tmp_path)
    monkeypatch.setattr(web, "settings_store", store)

    def should_not_call(config):
        raise AssertionError("保存配置不应请求模型")

    monkeypatch.setattr(web, "_build_model_client", should_not_call)
    c = TestClient(web.app)
    response = c.post(
        "/app/settings/ai",
        follow_redirects=False,
        data={
            "base_url": "https://example.com/v1",
            "model": "fake-model",
            "api_key": "sk-test-1234",
        },
    )
    assert response.status_code == 303
    raw = (tmp_path / "settings.json").read_text("utf-8")
    assert "sk-test-1234" not in raw
    assert store.ai_view()["key_mask"].endswith("1234")
    assert "••••1234" in c.get("/app/settings/ai").text


def test_model_failure_keeps_text_and_writes_no_draft(tmp_path, monkeypatch):
    store = _store(tmp_path)
    store.save_ai("https://example.com/v1", "fake-model", "sk-test-1234")
    monkeypatch.setattr(web, "settings_store", store)
    monkeypatch.setattr(web, "_build_model_client", lambda config: FailingModel())
    c = TestClient(web.app)
    text = "这是一段不能丢的原文"
    response = c.post("/app/assistant", data={"text": text})
    assert response.status_code == 200
    assert text in response.text
    assert "模型请求超过 20 秒" in response.text
    assert "回填到表单" not in response.text


def test_unconfigured_assistant_does_not_use_local_rules(tmp_path, monkeypatch):
    store = _store(tmp_path)
    monkeypatch.setattr(web, "settings_store", store)
    c = TestClient(web.app)
    text = "没有模型也不能假装成功"
    response = c.post("/app/assistant", data={"text": text})
    assert response.status_code == 200
    assert "尚未保存完整的 Base URL" in response.text
    assert text in response.text


def test_draft_previews_and_applies_to_call_form(tmp_path, monkeypatch):
    store = _store(tmp_path)
    store.save_ai("https://example.com/v1", "fake-model", "sk-test-1234")
    monkeypatch.setattr(web, "settings_store", store)
    monkeypatch.setattr(web, "_build_model_client", lambda config: FakeModel(AI_FIELDS))
    c = TestClient(web.app)
    response = c.post("/app/assistant", data={"text": "样例通知原文"})
    assert response.status_code == 200
    assert "待确认" in response.text
    match = re.search(r"/app/calls/new\?draft=([0-9a-f]+)", response.text)
    assert match, response.text
    filled = c.get(f"/app/calls/new?draft={match.group(1)}")
    assert filled.status_code == 200
    assert "2028 社区文化计划" in filled.text
    saved = c.post(
        "/app/calls/new",
        data={
            "draft_id": match.group(1),
            "title": AI_FIELDS["title"],
            "funder": AI_FIELDS["funder"],
            "version_label": AI_FIELDS["version_label"],
            "deadline_date": AI_FIELDS["deadline_date"],
            "deadline_time": AI_FIELDS["deadline_time"],
            "deadline_tz": AI_FIELDS["deadline_tz"],
            "requirements_text": AI_FIELDS["requirements_text"],
            "source_text": "样例通知原文",
        },
        follow_redirects=False,
    )
    assert saved.status_code == 303
    assert "draft=" not in saved.headers["location"]
