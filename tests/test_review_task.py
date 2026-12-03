"""复核任务：检查点重放、取消、幂等、并发、预算与任务页。"""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete
from test_review import FakeReviewModel, _configured_web

from grant_binder.adapters import db
from grant_binder.app import review as review_mod
from grant_binder.app import review_task
from grant_binder.iface import web
from grant_binder.ports.model_client import ModelError


def _fp() -> str:
    from grant_binder.iface import web

    return web.review_task.config_fingerprint(web.settings_store.ai_config() or {})


CONFIG = {"base_url": "https://api.example.com/v1", "model": "fake-model", "api_key": "sk-test"}
APPLICATION = "APP-MICRO-2027"


@pytest.fixture(autouse=True)
def clear_tasks():
    with db.SessionLocal.begin() as session:
        session.execute(delete(db.Record).where(db.Record.kind == "grant-task"))
    yield


class FlakyModel(FakeReviewModel):
    def __init__(self, fail_times: int = 1) -> None:
        self.fail_times = fail_times
        self.plan_calls = 0

    def plan_review(self, context, history):
        self.plan_calls += 1
        if self.plan_calls <= self.fail_times:
            raise ModelError("timeout", "模型请求超过 20 秒")
        return super().plan_review(context, history)


class FailThenFinish(FakeReviewModel):
    def __init__(self) -> None:
        self.plan_calls = 0

    def plan_review(self, context, history):
        self.plan_calls += 1
        if self.plan_calls == 1:
            raise ModelError("timeout", "模型请求超过 20 秒")
        if self.plan_calls == 2:
            return {"action": "blocking_items", "args": {}, "reason": "先看阻断项"}
        return {"action": "finish", "args": {}, "reason": "资料已足够"}


class CountingModel(FakeReviewModel):
    def __init__(self) -> None:
        self.calls = 0

    def plan_review(self, context, history):
        self.calls += 1
        return super().plan_review(context, history)

    def judge_review(self, context, trace):
        self.calls += 1
        return super().judge_review(context, trace)

    def explain_review(self, context, judgment, trace):
        self.calls += 1
        return super().explain_review(context, judgment, trace)

    def generate_review_memo(self, context, judgment, trace):
        self.calls += 1
        return super().generate_review_memo(context, judgment, trace)


def _context() -> dict:
    return review_mod.build_context(APPLICATION)


def _drive(state: dict, client) -> dict:
    state = review_task.drive(state, {"id": APPLICATION}, client, CONFIG, review_task.save_task)
    expected = int(state["version"])
    state["version"] = expected + 1
    review_task.save_task(state, expected)
    return state


def _task(key: str) -> dict:
    context = _context()
    application = context["application"]
    token = str(application.get("updated_at") or application.get("revision") or application["id"])
    state = review_task.new_task(application, CONFIG, key, token)
    created, _ = review_task.create_task(state)
    return created


def test_failure_resumes_without_replaying_finished_tool(monkeypatch):
    executed: list[str] = []
    real = review_mod.execute_tool

    def spy(context, name, args=None):
        executed.append(name)
        return real(context, name, args)

    monkeypatch.setattr(review_mod, "execute_tool", spy)
    model = FailThenFinish()
    state = _task("resume-key")
    state = _drive(state, model)
    assert state["status"] == "paused"
    assert executed == []

    state = review_task.resume_task(state)
    state = _drive(state, model)
    assert state["status"] == "done", state.get("last_error")
    assert "blocking_items" in executed
    assert executed.count("blocking_items") == 1
    assert model.plan_calls > 2


def test_cancel_stops_before_next_call():
    state = _task("cancel-key")
    state = _drive(state, FlakyModel(fail_times=1))
    cancelled = review_task.cancel_task(state, int(state["version"]))
    model = CountingModel()
    after = _drive(cancelled, model)
    assert after["status"] == "cancelled"
    assert model.calls == 0


def test_idempotency_key_reuses_task():
    first = _task("same-key")
    context = _context()
    application = context["application"]
    token = str(application.get("updated_at") or application.get("revision") or application["id"])
    again, is_new = review_task.create_task(review_task.new_task(application, CONFIG, "same-key", token))
    assert is_new is False
    assert again["task_id"] == first["task_id"]


def test_concurrent_checkpoint_single_writer():
    state = _task("concurrent-key")
    state = review_task.drive(state, {"id": APPLICATION}, FlakyModel(fail_times=1), CONFIG, review_task.save_task)
    expected = int(state["version"])

    def write(mark: str):
        copy = json.loads(json.dumps(state))
        copy["last_error"] = mark
        copy["version"] = expected + 1
        try:
            review_task.save_task(copy, expected)
            return "ok"
        except review_task.TaskConflict:
            return "conflict"

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(write, ["a", "b"])) == ["conflict", "ok"]


def test_budget_stops_before_model_call():
    state = _task("budget-key")
    state["model_calls"] = review_task.MAX_MODEL_CALLS
    model = CountingModel()
    state = _drive(state, model)
    assert state["status"] == "paused"
    assert model.calls == 0


class RecoverAfterOne(FakeReviewModel):
    def __init__(self) -> None:
        self.failed = False

    def plan_review(self, context, history):
        if not self.failed:
            self.failed = True
            raise ModelError("timeout", "模型请求超过 20 秒")
        return super().plan_review(context, history)


def test_web_resume_finishes_and_saves_review(tmp_path, monkeypatch):
    _configured_web(tmp_path, monkeypatch, FailThenFinish())
    client = TestClient(web.app, follow_redirects=False)

    consent = client.get(f"/app/applications/{APPLICATION}/review")
    assert consent.status_code == 200
    assert "本次请求目的地" in consent.text
    assert "example.com" in consent.text

    started = client.post(
        f"/app/applications/{APPLICATION}/review", data={"confirm_send": "1", "config_fingerprint": _fp()}
    )
    assert started.status_code == 303
    location = started.headers["location"]
    assert "/app/review-tasks/" in location
    page = client.get(location)
    assert page.status_code == 200
    assert "复核已暂停" in page.text

    resumed = client.post(f"{location}/resume")
    assert resumed.status_code == 303
    state = review_task.get_task(location.rsplit("/", 1)[-1])
    assert state is not None and state["status"] == "done", state and state.get("last_error")
    assert state["review_id"]
    assert client.get(f"/app/reviews/{state['review_id']}").status_code == 200


def test_web_cancel_reconfirm_and_missing(tmp_path, monkeypatch):
    _configured_web(tmp_path, monkeypatch, FlakyModel(fail_times=99))
    client = TestClient(web.app, follow_redirects=False)
    started = client.post(
        f"/app/applications/{APPLICATION}/review", data={"confirm_send": "1", "config_fingerprint": _fp()}
    )
    task_id = started.headers["location"].rsplit("/", 1)[-1]

    assert review_task.get_task(task_id)["status"] == "paused"
    assert client.post(f"/app/review-tasks/{task_id}/cancel").status_code == 303
    assert review_task.get_task(task_id)["status"] == "cancelled"

    store = web.settings_store
    store.save_ai("https://other.example.com/v1", "other-model", "sk-test")
    mismatch = client.post(f"/app/review-tasks/{task_id}/resume")
    assert mismatch.status_code == 409
    assert "模型目的地或模型名已改变" in mismatch.text
    assert client.post(f"/app/review-tasks/{task_id}/reconfirm").status_code == 303

    assert client.get("/app/review-tasks/T-NOPE").status_code == 404
    assert client.post("/app/review-tasks/T-NOPE/advance").status_code == 303
    assert client.post("/app/review-tasks/T-NOPE/cancel").status_code == 303
    assert client.post("/app/review-tasks/T-NOPE/resume").status_code == 303
    assert client.post("/app/review-tasks/T-NOPE/reconfirm").status_code == 303


def test_advance_marks_task_stale(tmp_path, monkeypatch):
    _configured_web(tmp_path, monkeypatch, FlakyModel(fail_times=99))
    client = TestClient(web.app, follow_redirects=False)
    context = _context()
    application = context["application"]
    state = review_task.new_task(application, CONFIG, "stale-key", "old-application-token")
    created, _ = review_task.create_task(state)
    response = client.post(f"/app/review-tasks/{created['task_id']}/advance")
    assert response.status_code == 303
    assert review_task.get_task(created["task_id"])["status"] == "stale"
