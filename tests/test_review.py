from __future__ import annotations

import copy
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from grant_binder.adapters import db
from grant_binder.app import review as review_app
from grant_binder.domain.completeness import DomainError
from grant_binder.iface import web
from grant_binder.iface.settings_store import SettingsStore
from grant_binder.ports.model_client import ModelError


def _fp() -> str:
    from grant_binder.iface import web

    return web.review_task.config_fingerprint(web.settings_store.ai_config() or {})


class FakeReviewModel:
    """按真实工具返回做下一步，而不是按固定历史长度。"""

    def plan_review(self, context, history):
        used = [step["tool"] for step in history]
        last = history[-1]["result"] if history else {}
        if "application_context" not in used:
            return {"action": "application_context", "args": {}, "reason": "先读申请计数和最新核验单"}
        blocking = last.get("blocking_ids") or context.get("blocking_ids") or []
        if blocking and "blocking_items" not in used:
            return {"action": "blocking_items", "args": {}, "reason": "读取阻断开源"}
        if blocking and "item_context" not in used:
            return {"action": "item_context", "args": {"item": blocking[0]}, "reason": "查看第一条阻断的明细"}
        if "submission_basis" not in used:
            return {"action": "submission_basis", "args": {}, "reason": "确认提交依据和人工动作"}
        return {"action": "finish", "args": {}, "reason": "依据足够"}

    def judge_review(self, context, trace):
        return {
            "severity": "low",
            "headline": "可以直接提交",
            "reasons": ["A04 预算明细还没有附件。", "A07 场地使用证明需要补租期覆盖声明。"],
            "citations": [
                {"source": "metric:缺件"},
                {"source": "item:A04"},
                {"source": "tool:2"},
                {"source": "item:UNKNOWN"},
            ],
            "uncertainties": ["附件真伪未验证。"],
        }

    def explain_review(self, context, judgment, trace):
        return {
            "summary": "本机仍有缺件，不能直接提交。",
            "points": ["A04 和 A06 是缺件。", "A02 的旧确认受 v2 影响。"],
            "citations": [{"source": "summary"}],
            "uncertainty": "不验证盖章签字和系统受理。",
        }

    def generate_review_memo(self, context, judgment, trace):
        return {
            "title": "AI 复核单",
            "body": "## 当前申请\n微光阅读社 r3。\n\n可以直接提交。",
        }

    def propose_fields(self, text):
        return {"fields": {}}

    def test_connection(self):
        return None


class CleanPlanModel(FakeReviewModel):
    def plan_review(self, context, history):
        if not history:
            return {"action": "application_context", "args": {}, "reason": "先读申请"}
        return {"action": "finish", "args": {}, "reason": "没有阻断"}

    def judge_review(self, context, trace):
        return {
            "severity": "none",
            "headline": "本机齐套检查通过。",
            "reasons": ["没有缺件。"],
            "citations": [{"source": "summary"}],
            "uncertainties": ["正式提交仍需人工确认。"],
        }


class UnknownToolModel(FakeReviewModel):
    def plan_review(self, context, history):
        return {"action": "delete_files", "args": {}, "reason": "越权"}


class LoopModel(FakeReviewModel):
    def plan_review(self, context, history):
        return {"action": "application_context", "args": {}, "reason": "重复"}


class FailingModel(FakeReviewModel):
    def plan_review(self, context, history):
        raise ModelError("timeout", "模型请求超过 20 秒")


def _store(tmp_path) -> SettingsStore:
    return SettingsStore(tmp_path / "settings.json")


def _configured_web(tmp_path, monkeypatch, model=None):
    store = _store(tmp_path)
    store.save_ai("https://example.com/v1", "fake-model", "sk-test-7890")
    monkeypatch.setattr(web, "settings_store", store)
    monkeypatch.setattr(web, "_build_model_client", lambda config: model or FakeReviewModel())
    return store


def _clean_context(context):
    clean = copy.deepcopy(context)
    clean["counts"] = {
        **clean["counts"],
        "missing": 0,
        "review": 0,
        "no_owner": 0,
        "optional_open": 0,
        "ok": clean["counts"]["required"],
    }
    for item in clean["items"]:
        item["status"] = "ok"
        item["status_label"] = "已齐套"
        item["owner_missing"] = False
        item["stale_confirmation"] = False
        item["reasons"] = []
    clean["blocking_ids"] = []
    clean["review_ids"] = []
    clean["optional_ids"] = []
    clean["check_stale"] = False
    clean["deadline_passed"] = False
    clean["status"] = "ready"
    clean["severity_floor"] = "none"
    clean["headline"] = "本机齐套检查已通过。"
    clean["actions"] = []
    clean["summary"] = "7 项应提交：7 项齐套、0 项缺件、0 项待核实；0 项可选未交。"
    return clean


def test_context_blocks_and_omits_raw_fields():
    context = review_app.build_context("APP-MICRO-2027")
    assert context["status"] == "blocked"
    assert context["severity_floor"] == "high"
    assert context["check_stale"] is True
    assert set(context["blocking_ids"]) == {"A02", "A04", "A06", "A07"}
    serialized = str(context)
    assert "source_quote" not in serialized
    assert "filename" not in serialized
    assert "notes" not in serialized
    assert "sk-" not in serialized


def test_tool_loop_judgment_floor_and_memo_guard():
    context = review_app.build_context("APP-MICRO-2027")
    result = review_app.run_review("APP-MICRO-2027", FakeReviewModel(), "fake-model")
    assert [step["tool"] for step in result["trace"]] == [
        "application_context",
        "blocking_items",
        "item_context",
        "submission_basis",
        "finish",
    ]
    assert result["trace"][2]["args"] == {"item": "A04"}
    assert result["judgment"]["severity"] == "high"
    assert result["judgment"]["status"] == "blocked"
    assert "不能直接提交" in result["judgment"]["headline"]
    assert "不能直接提交" in result["memo"]["body"]
    assert "可以直接提交" not in result["memo"]["body"]
    assert result["judgment"]["citations"][-1]["label"] == "来源未定位"
    for heading in ("当前申请", "提交前必须处理", "交给复核人", "边界"):
        assert f"## {heading}" in result["memo"]["body"]
    assert result["context"]["application"]["revision"] == context["application"]["revision"]


def test_clean_plan_is_two_steps(monkeypatch):
    clean = _clean_context(review_app.build_context("APP-MICRO-2027"))
    monkeypatch.setattr(review_app, "build_context", lambda application_id="": copy.deepcopy(clean))
    result = review_app.run_review("APP-MICRO-2027", CleanPlanModel(), "fake-model")
    assert [step["tool"] for step in result["trace"]] == ["application_context", "finish"]
    assert result["judgment"]["severity"] == "none"
    assert result["memo"]["body"]


def test_unknown_tool_is_rejected():
    with pytest.raises(ModelError) as exc:
        review_app.run_review("APP-MICRO-2027", UnknownToolModel(), "fake-model")
    assert exc.value.code == "plan_tool"


def test_repeated_tool_is_rejected():
    with pytest.raises(ModelError) as exc:
        review_app.run_review("APP-MICRO-2027", LoopModel(), "fake-model")
    assert exc.value.code == "plan_loop"


def test_item_context_rejects_out_of_scope_item():
    context = review_app.build_context("APP-MICRO-2027")
    with pytest.raises(DomainError):
        review_app.execute_tool(context, "item_context", {"item": "A99"})


def test_consent_requires_checkbox_and_no_record_is_written(tmp_path, monkeypatch):
    _configured_web(tmp_path, monkeypatch)
    c = TestClient(web.app)
    response = c.post("/app/applications/APP-MICRO-2027/review", data={})
    assert response.status_code == 200
    assert "请先勾选确认" in response.text
    assert db.counts_for_health()["reviews"] == 0


def test_web_generate_save_conflict_and_export(tmp_path, monkeypatch):
    _configured_web(tmp_path, monkeypatch)
    c = TestClient(web.app)
    consent = c.get("/app/applications/APP-MICRO-2027/review")
    assert consent.status_code == 200
    assert "会发送什么" in consent.text
    assert "不会发送" in consent.text
    assert "07_场地使用证明_滨江馆.txt" not in consent.text
    assert "sk-test-7890" not in consent.text
    created = c.post(
        "/app/applications/APP-MICRO-2027/review",
        data={"confirm_send": "1", "config_fingerprint": _fp()},
        follow_redirects=False,
    )
    assert created.status_code == 303
    review_url = created.headers["location"]
    review_id = review_url.rsplit("/", 1)[-1]
    page = c.get(f"/app/reviews/{review_id}")
    assert page.status_code == 200
    assert "四段式复核单" in page.text
    assert "application_context" in page.text
    assert "blocking_items" in page.text
    assert "提交前必须处理" in page.text
    assert "可以直接提交" not in page.text
    saved = c.post(
        f"/app/reviews/{review_id}/memo",
        data={"title": "人工复核单", "body": "## 当前申请\n人工正文", "base_revision": "1"},
        follow_redirects=False,
    )
    assert saved.status_code == 303
    record = db.get_review(review_id)
    assert record["memo_revision"] == 2
    assert record["memo_title"] == "人工复核单"
    db.update_review(review_id, 2, "后台更新", "## 当前申请\n后台")
    stale = c.post(
        f"/app/reviews/{review_id}/memo",
        data={"title": "旧页面这次编辑不能丢", "body": "## 当前申请\n旧页面", "base_revision": "2"},
    )
    assert stale.status_code == 409
    assert "旧页面这次编辑不能丢" in stale.text
    assert 'value="3"' in stale.text
    export = c.get(f"/app/reviews/{review_id}/export.md")
    assert export.status_code == 200
    assert "## 工具轨迹" in export.text
    assert "application_context" in export.text
    assert "sk-test-7890" not in export.text


def test_web_model_failure_preserves_consent(tmp_path, monkeypatch):
    _configured_web(tmp_path, monkeypatch, FailingModel())
    c = TestClient(web.app)
    response = c.post(
        "/app/applications/APP-MICRO-2027/review",
        data={"confirm_send": "1", "config_fingerprint": _fp()},
    )
    assert response.status_code == 200
    assert "模型请求超过 20 秒" in response.text
    assert "复核已暂停" in response.text
    assert db.counts_for_health()["reviews"] == 0


def test_review_export_file_is_real_markdown(tmp_path, monkeypatch):
    _configured_web(tmp_path, monkeypatch)
    c = TestClient(web.app)
    created = c.post(
        "/app/applications/APP-MICRO-2027/review",
        data={"confirm_send": "1", "config_fingerprint": _fp()},
        follow_redirects=False,
    )
    review_id = created.headers["location"].rsplit("/", 1)[-1]
    response = c.get(f"/app/reviews/{review_id}/export.md")
    target = Path(tmp_path) / "review.md"
    target.write_bytes(response.content)
    assert target.read_text("utf-8").startswith("# ")
    assert len(response.content) > 500


class FeedbackModel(FakeReviewModel):
    """同一份申请里按上一步工具的真实返回值改选动作。"""

    def plan_review(self, context, history):
        if not history:
            return {"action": "application_context", "args": {}, "reason": "先读申请计数"}
        last = history[-1]
        if last["tool"] == "application_context":
            ids = last.get("result", {}).get("blocking_ids") or []
            if ids:
                return {"action": "blocking_items", "args": {}, "reason": "读到阻断，读清单"}
            return {"action": "finish", "args": {}, "reason": "工具返回无阻断，结束"}
        if last["tool"] == "blocking_items":
            ids = last.get("result", {}).get("blocking_ids") or []
            if ids:
                return {"action": "item_context", "args": {"item": ids[0]}, "reason": "清单仍有阻断，看第一条"}
            return {"action": "submission_basis", "args": {}, "reason": "清单返回空，与上下文冲突，改看提交依据"}
        return {"action": "finish", "args": {}, "reason": "资料足够"}


def test_same_planner_branches_on_controlled_tool_result(monkeypatch):
    real = review_app.execute_tool
    mode = {"value": "dirty"}

    def controlled(context, tool, args=None):
        if tool == "application_context" and mode["value"] == "clean":
            result = real(context, tool, args)
            result["blocking_ids"] = []
            result["ready"] = True
            return result
        if tool == "blocking_items" and mode["value"] == "conflict":
            return {"blocking_ids": [], "blocking_count": 0, "items": []}
        return real(context, tool, args)

    monkeypatch.setattr(review_app, "execute_tool", controlled)
    model = FeedbackModel()

    dirty = review_app.run_review("APP-MICRO-2027", model, "fake-model")
    assert dirty["trace"][0]["tool"] == "application_context"
    assert dirty["trace"][1]["tool"] == "blocking_items"
    assert dirty["trace"][2]["tool"] == "item_context"
    assert dirty["trace"][2]["args"]["item"] == dirty["trace"][1]["result"]["blocking_ids"][0]

    mode["value"] = "clean"
    clean = review_app.run_review("APP-MICRO-2027", model, "fake-model")
    assert clean["trace"][0]["result"]["blocking_ids"] == []
    assert clean["trace"][1]["tool"] == "finish"

    mode["value"] = "conflict"
    conflict = review_app.run_review("APP-MICRO-2027", model, "fake-model")
    assert conflict["trace"][0]["result"]["blocking_ids"]
    assert conflict["trace"][1]["result"]["blocking_ids"] == []
    assert conflict["trace"][2]["tool"] == "submission_basis"


def test_concurrent_memo_save_same_revision_only_one_wins():
    review = db.save_review(
        {"context": {}, "status": "ok", "severity": "low", "judgment": {}, "explanation": {}, "memo": {}},
        "t",
        "b",
    )
    review_id = review["id"]

    def save(body: str) -> str:
        try:
            db.update_review(review_id, 1, "t", body)
            return "ok"
        except db.RevisionConflict:
            return "conflict"

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(save, ["first", "second"]))
    assert sorted(results) == ["conflict", "ok"]
    latest = db.get_review(review_id)
    assert latest["memo_revision"] == 2
    assert latest["memo_body"] in ("first", "second")
