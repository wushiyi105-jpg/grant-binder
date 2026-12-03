"""FastAPI + Jinja 页面装配：申报材料册工作台。"""

from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote
from uuid import uuid4

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.datastructures import UploadFile
from starlette.exceptions import HTTPException as StarletteHTTPException

from grant_binder.adapters import db
from grant_binder.adapters.model_api import OpenAICompatibleClient
from grant_binder.app import review as review_app
from grant_binder.app import review_task, service
from grant_binder.app.assistant import generate_draft
from grant_binder.app.review import review_markdown
from grant_binder.domain._base import DomainError, NotFound, RevisionConflict
from grant_binder.iface.config import PRODUCT
from grant_binder.iface.settings_store import SettingsError, SettingsStore
from grant_binder.ports.model_client import ModelClient, ModelError

ROOT = Path(__file__).resolve().parents[2]
SLUG = PRODUCT["slug"]
SETTINGS_PATH = Path(os.getenv("GRANT_BINDER_SETTINGS", str(ROOT / "data" / "settings.json")))
settings_store = SettingsStore(SETTINGS_PATH, default_unit="项")
TEMPLATES = Jinja2Templates(directory=str(ROOT / "templates"))
TEMPLATES.env.globals["config_fingerprint"] = lambda: review_task.config_fingerprint(settings_store.ai_config() or {})
TEMPLATES.env.globals["current_destination"] = lambda: review_task.destination_label(settings_store.ai_config() or {})
TEMPLATES.env.globals["current_model"] = lambda: (settings_store.ai_config() or {}).get("model", "")
TEMPLATES.env.globals["p"] = PRODUCT
try:
    _dist_version = __import__("importlib.metadata", fromlist=["version"]).version
    PRODUCT["version"] = _dist_version(PRODUCT.get("slug") or PRODUCT["name"].lower())
except Exception:
    pass
TEMPLATES.env.globals["type_labels"] = {"required": "必备", "conditional": "条件必备", "optional": "可选"}
TEMPLATES.env.globals["applies_labels"] = {
    "all": "全部申请者",
    "first_time": "首次申请者",
    "renewal": "续期申请者",
    "has_partner": "有合作单位",
}


def _filesize(value: Any) -> str:
    try:
        size = int(value or 0)
    except (TypeError, ValueError):
        return "0 B"
    if size < 1024:
        return f"{size} B"
    if size < 1024 * 1024:
        return f"{size / 1024:.1f} KB"
    return f"{size / 1024 / 1024:.1f} MB"


TEMPLATES.env.filters["filesize"] = _filesize

app = FastAPI(title=PRODUCT["name"])
app.mount("/static", StaticFiles(directory=str(ROOT / "static")), name="static")
db.init_db()


def _render(request: Request, name: str, context: dict[str, Any] | None = None, status_code: int = 200):
    payload: dict[str, Any] = {"p": PRODUCT, "active": "", "error": "", "notice": ""}
    payload.update(context or {})
    return TEMPLATES.TemplateResponse(request, name, payload, status_code=status_code)


def _attachment_headers(filename: str) -> dict[str, str]:
    """中文文件名下载同时给出 ASCII 回退和 RFC 5987 的 UTF-8 名。"""
    fallback = filename.encode("ascii", "ignore").decode("ascii").replace('"', "_").strip() or "download.txt"
    return {"Content-Disposition": f"attachment; filename=\"{fallback}\"; filename*=UTF-8''{quote(filename, safe='')}"}


def _int(value: Any, default: int = 0) -> int:
    try:
        return int(str(value))
    except (TypeError, ValueError):
        return default


def _bool(value: Any) -> bool:
    return str(value or "").strip().lower() in {"1", "true", "yes", "on", "是"}


def _build_model_client(config: dict[str, str]) -> ModelClient:
    return OpenAICompatibleClient(
        config["base_url"], config["model"], config["api_key"], ROOT / "prompts" / f"{SLUG}_extract.md"
    )


def _save_draft(text: str) -> dict[str, Any]:
    config = settings_store.ai_config()
    if config is None:
        raise SettingsError("尚未保存完整的 Base URL、模型名和 Key")
    draft = generate_draft(text, _build_model_client(config), PRODUCT["ai_fields"], config["model"])
    draft_id = uuid4().hex[:12]
    db.save_draft(draft, draft_id)
    draft["draft_id"] = draft_id
    return draft


def _consent_context(application_id: str, error: str = "") -> dict[str, Any]:
    return {
        "review_context": review_app.build_context(application_id),
        "ai": settings_store.ai_view(),
        "error": error,
        "active": "review",
        "destination": review_task.destination_label(settings_store.ai_config() or {}),
    }


def _application_token(context: dict[str, Any]) -> str:
    application = context.get("application") or {}
    return str(application.get("updated_at") or application.get("revision") or application.get("id") or "")


def _drive_task(state: dict[str, Any], application_id: str, config: dict[str, str]) -> dict[str, Any]:
    state = review_task.drive(
        state,
        {"id": application_id},
        _build_model_client(config),
        config,
        lambda st, expected: review_task.save_task(st, expected),
    )
    expected = int(state["version"])
    state["version"] = expected + 1
    if state["status"] == "done" and not state.get("review_id"):
        payload = state["result"]
        record = db.save_review(
            payload, payload["memo"]["title"], payload["memo"]["body"], f"review-{state['task_id']}"
        )
        state["review_id"] = record["id"]
    review_task.save_task(state, expected)
    return state


def _render_review(
    request: Request,
    review_id: str,
    *,
    draft_title: str = "",
    draft_body: str = "",
    base_revision: int | None = None,
    error: str = "",
    notice: str = "",
    status_code: int = 200,
):
    record = db.get_review(review_id)
    payload = record["payload"]
    context = payload.get("context") or {}
    return _render(
        request,
        "review.html",
        {
            "review": record,
            "context": context,
            "judgment": payload.get("judgment") or {},
            "explanation": payload.get("explanation") or {},
            "trace": payload.get("trace") or [],
            "draft_title": draft_title or record["memo_title"],
            "draft_body": draft_body or record["memo_body"],
            "base_revision": base_revision if base_revision is not None else record["memo_revision"],
            "error": error,
            "notice": notice,
            "active": "review",
        },
        status_code=status_code,
    )


@app.exception_handler(StarletteHTTPException)
async def not_found_handler(request: Request, exc: StarletteHTTPException):
    if exc.status_code == 404:
        return _render(request, "not_found.html", {"message": str(exc.detail)}, status_code=404)
    return _render(request, "error.html", {"message": str(exc.detail)}, status_code=exc.status_code)


def _conflict(request: Request, exc: RevisionConflict, back_url: str, active: str = ""):
    return _render(
        request,
        "conflict.html",
        {
            "message": str(exc),
            "current_revision": exc.current_revision,
            "back_url": back_url,
            "active": active,
        },
        status_code=409,
    )


@app.get("/health", response_class=JSONResponse)
def health():
    counts = db.counts_for_health()
    return {"status": "ok", "version": PRODUCT["version"], **counts}


@app.get("/", response_class=HTMLResponse)
def landing(request: Request):
    return _render(request, "landing.html", service.dashboard())


@app.get("/app", response_class=HTMLResponse)
def workbench(request: Request, updated: int = 0, checked: str = ""):
    context = service.dashboard()
    context.update({"active": "workbench", "notice": "已保存申请设置。" if updated else "", "checked": checked})
    return _render(request, "dashboard.html", context)


@app.get("/app/requirements", response_class=HTMLResponse)
def requirements_page(request: Request, state: str = "all"):
    context = service.requirements_page(state)
    context["active"] = "requirements"
    return _render(request, "requirements.html", context)


@app.get("/app/requirements/{req_id}", response_class=HTMLResponse)
def requirement_page(request: Request, req_id: str, uploaded: int = 0, saved: int = 0):
    try:
        context = service.requirement_detail(req_id)
    except NotFound as exc:
        raise HTTPException(404, str(exc)) from exc
    context.update(
        {"active": "requirements", "notice": "附件已上传，待核验。" if uploaded else ("已保存。" if saved else "")}
    )
    return _render(request, "requirement.html", context)


@app.post("/app/requirements/{req_id}/owner", response_class=HTMLResponse)
async def requirement_owner(request: Request, req_id: str):
    form = await request.form()
    try:
        service.update_owner(req_id, _int(form.get("base_revision")), str(form.get("owner") or ""))
    except RevisionConflict as exc:
        return _conflict(request, exc, f"/app/requirements/{req_id}", "requirements")
    except NotFound as exc:
        raise HTTPException(404, str(exc)) from exc
    return RedirectResponse(f"/app/requirements/{req_id}?saved=1", status_code=303)


@app.post("/app/requirements/{req_id}/upload", response_class=HTMLResponse)
async def requirement_upload(request: Request, req_id: str):
    form = await request.form()
    upload = form.get("file")
    try:
        if not isinstance(upload, UploadFile) or not upload.filename:
            raise DomainError("请选择一个附件文件")
        content = await upload.read()
        service.upload(
            req_id,
            upload.filename or "attachment",
            content,
            getattr(upload, "content_type", "") or "",
            str(form.get("note") or ""),
        )
    except (DomainError, NotFound) as exc:
        if isinstance(exc, NotFound):
            raise HTTPException(404, str(exc)) from exc
        context = service.requirement_detail(req_id)
        context.update({"active": "requirements", "error": str(exc)})
        return _render(request, "requirement.html", context, status_code=400)
    return RedirectResponse(f"/app/requirements/{req_id}?uploaded=1", status_code=303)


@app.post("/app/requirements/{req_id}/confirm", response_class=HTMLResponse)
async def requirement_confirm(request: Request, req_id: str):
    form = await request.form()
    app_id = str(form.get("application_id") or "")
    state = str(form.get("state") or "confirmed")
    actor = str(form.get("actor") or settings_store.read().get("display_name") or "本机用户")
    try:
        service.confirm(app_id, req_id, state, str(form.get("note") or ""), actor, _int(form.get("base_revision")))
    except RevisionConflict as exc:
        return _conflict(request, exc, f"/app/requirements/{req_id}", "requirements")
    except (DomainError, NotFound) as exc:
        if isinstance(exc, NotFound):
            raise HTTPException(404, str(exc)) from exc
        context = service.requirement_detail(req_id)
        context.update({"active": "requirements", "error": str(exc)})
        return _render(request, "requirement.html", context, status_code=400)
    return RedirectResponse(f"/app/requirements/{req_id}?saved=1", status_code=303)


@app.post("/app/attachments/{attachment_id}/verify", response_class=HTMLResponse)
async def attachment_verify(request: Request, attachment_id: str):
    form = await request.form()
    back = str(form.get("back") or "/app/attachments")
    try:
        service.verify(attachment_id, _bool(form.get("verified")), str(form.get("note") or ""))
    except NotFound as exc:
        raise HTTPException(404, str(exc)) from exc
    return RedirectResponse(back, status_code=303)


@app.get("/app/attachments", response_class=HTMLResponse)
def attachments_page(request: Request):
    context = service.attachment_list()
    context["active"] = "attachments"
    return _render(request, "attachments.html", context)


@app.get("/app/attachments/{attachment_id}/download")
def attachment_download(attachment_id: str):
    try:
        att = db.attachment(attachment_id)
    except NotFound as exc:
        raise HTTPException(404, str(exc)) from exc
    content = db.load_attachment_bytes(att)
    return Response(
        content,
        media_type=str(att.get("content_type") or "application/octet-stream"),
        headers=_attachment_headers(str(att.get("filename") or "attachment")),
    )


@app.get("/app/attachments/new", response_class=HTMLResponse)
def attachment_new(request: Request, req: str = ""):
    context = service.attachment_list()
    context.update({"active": "attachments", "selected_req": req})
    return _render(request, "attachment_form.html", context)


@app.post("/app/attachments/new", response_class=HTMLResponse)
async def attachment_new_post(request: Request):
    form = await request.form()
    req_id = str(form.get("requirement_id") or "")
    upload = form.get("file")
    try:
        if not isinstance(upload, UploadFile) or not upload.filename:
            raise DomainError("请选择一个附件文件")
        content = await upload.read()
        service.upload(
            req_id,
            upload.filename or "attachment",
            content,
            getattr(upload, "content_type", "") or "",
            str(form.get("note") or ""),
        )
    except (DomainError, NotFound) as exc:
        if isinstance(exc, NotFound):
            raise HTTPException(404, str(exc)) from exc
        context = service.attachment_list()
        context.update({"active": "attachments", "selected_req": req_id, "error": str(exc)})
        return _render(request, "attachment_form.html", context, status_code=400)
    return RedirectResponse(f"/app/requirements/{req_id}?uploaded=1", status_code=303)


@app.get("/app/application", response_class=HTMLResponse)
def application_page(request: Request, updated: int = 0):
    context = service.application_detail()
    context.update({"active": "application", "notice": "申请设置已保存。" if updated else ""})
    return _render(request, "application.html", context)


@app.get("/app/application/edit", response_class=HTMLResponse)
def application_edit(request: Request):
    context = service.application_edit_context()
    context["active"] = "application"
    return _render(request, "application_form.html", context)


@app.post("/app/application/edit", response_class=HTMLResponse)
async def application_edit_post(request: Request):
    form = await request.form()
    app_id = str(form.get("application_id") or "")
    payload = {
        "applicant_name": str(form.get("applicant_name") or ""),
        "applicant_type": str(form.get("applicant_type") or "first_time"),
        "has_partner": _bool(form.get("has_partner")),
        "submission_channel": str(form.get("submission_channel") or "online"),
        "target_submit_at": str(form.get("target_submit_at") or ""),
        "notes": str(form.get("notes") or ""),
    }
    try:
        service.update_application(app_id, _int(form.get("base_revision")), payload)
    except RevisionConflict as exc:
        return _conflict(request, exc, "/app/application/edit", "application")
    except (DomainError, NotFound) as exc:
        if isinstance(exc, NotFound):
            raise HTTPException(404, str(exc)) from exc
        context = service.application_edit_context()
        context.update({"active": "application", "error": str(exc), "form": {**context["form"], **payload}})
        return _render(request, "application_form.html", context, status_code=400)
    return RedirectResponse("/app/application?updated=1", status_code=303)


@app.get("/app/calls", response_class=HTMLResponse)
def calls_page(request: Request):
    return _render(request, "calls.html", {**service.calls_page(), "active": "calls"})


@app.get("/app/calls/new", response_class=HTMLResponse)
def call_new(request: Request, draft: str = ""):
    values = dict(PRODUCT["sample_call"])
    draft_payload = None
    if draft:
        rec = db.get_draft(draft)
        if rec is None:
            raise HTTPException(404, "AI 草稿不存在")
        draft_payload = rec
        values = service.draft_values(rec["payload"])
    return _render(
        request,
        "call_form.html",
        {
            "values": values,
            "draft": draft_payload,
            "error": "",
            "active": "calls",
        },
    )


@app.post("/app/calls/new", response_class=HTMLResponse)
async def call_new_post(request: Request):
    form = await request.form()
    values = {
        "title": str(form.get("title") or ""),
        "funder": str(form.get("funder") or ""),
        "version_label": str(form.get("version_label") or ""),
        "deadline_date": str(form.get("deadline_date") or ""),
        "deadline_time": str(form.get("deadline_time") or ""),
        "deadline_tz": str(form.get("deadline_tz") or ""),
        "requirements_text": str(form.get("requirements_text") or ""),
        "source_text": str(form.get("source_text") or ""),
    }
    try:
        created = service.create_call(values)
    except DomainError as exc:
        return _render(
            request,
            "call_form.html",
            {
                "values": values,
                "draft": None,
                "error": str(exc),
                "active": "calls",
            },
            status_code=400,
        )
    return RedirectResponse(f"/app/calls/{created['id']}?created=1", status_code=303)


@app.get("/app/calls/{call_id}", response_class=HTMLResponse)
def call_detail(request: Request, call_id: str, created: int = 0):
    try:
        context = service.call_detail(call_id)
    except NotFound as exc:
        raise HTTPException(404, str(exc)) from exc
    context.update({"active": "calls", "notice": "已保存为新版本草稿；确认后可设为当前版本。" if created else ""})
    return _render(request, "call_detail.html", context)


@app.post("/app/calls/{call_id}/activate")
def call_activate(call_id: str):
    try:
        db.activate_call(call_id)
    except NotFound as exc:
        raise HTTPException(404, str(exc)) from exc
    return RedirectResponse(f"/app/calls/{call_id}?created=1", status_code=303)


@app.get("/app/versions", response_class=HTMLResponse)
def versions_page(request: Request):
    return _render(request, "versions.html", {**service.versions_page(), "active": "versions"})


@app.get("/app/checks", response_class=HTMLResponse)
def checks_page(request: Request):
    return _render(request, "checks.html", {"checks": service.check_list(), "active": "checks"})


@app.post("/app/checks/new")
async def check_new(request: Request):
    form = await request.form()
    rec = service.create_check(str(form.get("application_id") or ""))
    return RedirectResponse(f"/app/checks/{rec['id']}", status_code=303)


@app.get("/app/checks/{check_id}.csv")
def check_csv(check_id: str):
    try:
        content, filename = service.export_for_check(check_id, "csv")
    except NotFound as exc:
        raise HTTPException(404, str(exc)) from exc
    return Response(content, media_type="text/csv; charset=utf-8", headers=_attachment_headers(filename))


@app.get("/app/checks/{check_id}.md")
def check_md(check_id: str):
    try:
        content, filename = service.export_for_check(check_id, "md")
    except NotFound as exc:
        raise HTTPException(404, str(exc)) from exc
    return Response(content, media_type="text/markdown; charset=utf-8", headers=_attachment_headers(filename))


@app.get("/app/checks/{check_id}/pack.zip")
def check_pack(check_id: str):
    try:
        content, filename, _ = service.packet_for_check(check_id)
    except NotFound as exc:
        raise HTTPException(404, str(exc)) from exc
    return Response(content, media_type="application/zip", headers=_attachment_headers(filename))


@app.get("/app/checks/{check_id}", response_class=HTMLResponse)
def check_detail(request: Request, check_id: str):
    try:
        context = service.check_detail(check_id)
    except NotFound as exc:
        raise HTTPException(404, str(exc)) from exc
    context["active"] = "checks"
    return _render(request, "check_result.html", context)


@app.get("/app/applications/{application_id}/review", response_class=HTMLResponse)
def review_consent(request: Request, application_id: str):
    try:
        context = _consent_context(application_id)
    except NotFound as exc:
        raise HTTPException(404, str(exc)) from exc
    return _render(request, "review_consent.html", context)


@app.post("/app/applications/{application_id}/review")
def review_run(request: Request, application_id: str, confirm_send: str = Form(""), config_fingerprint: str = Form("")):
    context = _consent_context(application_id)
    if not _bool(confirm_send):
        context["error"] = "请先勾选确认，AI 复核才会读取本机核验摘要。"
        return _render(request, "review_consent.html", context)
    config = settings_store.ai_config()
    if config is None or config_fingerprint != review_task.config_fingerprint(config):
        return PlainTextResponse("确认页已过期；请重新打开确认页后再发送。", status_code=409)
    if config is None:
        context["error"] = "尚未保存完整的 Base URL、模型名和 Key，先到 AI 设置保存后再复核。"
        return _render(request, "review_consent.html", context)
    review_context = context["review_context"]
    token = _application_token(review_context)
    state = review_task.new_task(review_context["application"], config, f"review:{application_id}:{token}", token)
    state, _created = review_task.create_task(state)
    if state["status"] == "done" and state.get("review_id"):
        return RedirectResponse(f"/app/reviews/{state['review_id']}", status_code=303)
    state = _drive_task(state, application_id, config)
    if state["status"] == "done" and state.get("review_id"):
        return RedirectResponse(f"/app/reviews/{state['review_id']}", status_code=303)
    return RedirectResponse(f"/app/review-tasks/{state['task_id']}", status_code=303)


@app.get("/app/review-tasks/{task_id}", response_class=HTMLResponse)
def review_task_page(request: Request, task_id: str):
    state = review_task.get_task(task_id)
    if state is None:
        raise HTTPException(404, "复核任务不存在")
    return _render(
        request,
        "review_task.html",
        {
            "task": state,
            "ai": settings_store.ai_view(),
            "error": "",
            "destination": state.get("destination", ""),
            "active": "review",
        },
    )


@app.post("/app/review-tasks/{task_id}/advance")
def review_task_advance(request: Request, task_id: str):
    state = review_task.get_task(task_id)
    if state is None:
        return RedirectResponse("/app", status_code=303)
    application_id = str(state.get("run_id", ""))
    config = settings_store.ai_config()
    if config is None:
        return RedirectResponse(f"/app/review-tasks/{task_id}", status_code=303)
    if state["status"] in ("done", "cancelled"):
        return RedirectResponse(f"/app/review-tasks/{task_id}", status_code=303)
    try:
        token = _application_token(review_app.build_context(application_id))
    except NotFound:
        return RedirectResponse(f"/app/review-tasks/{task_id}", status_code=303)
    if state["source_version"] != token:
        expected = int(state["version"])
        state["version"] = expected + 1
        state["status"] = "stale"
        state["last_error"] = "源申请在任务开始后发生变化；请重新发起复核"
        review_task.save_task(state, expected)
        return RedirectResponse(f"/app/review-tasks/{task_id}", status_code=303)
    if state["status"] in ("paused", "failed"):
        expected = int(state["version"])
        state["version"] = expected + 1
        state["status"] = "running"
        state["last_error"] = ""
        state["deadline_at"] = (datetime.now(timezone.utc) + review_task.TASK_TTL).isoformat()
        review_task.save_task(state, expected)
    state = _drive_task(state, application_id, config)
    return RedirectResponse(f"/app/review-tasks/{task_id}", status_code=303)


@app.post("/app/review-tasks/{task_id}/cancel")
def review_task_cancel(request: Request, task_id: str):
    state = review_task.get_task(task_id)
    if state is not None:
        try:
            review_task.cancel_task(state, int(state["version"]))
        except review_task.TaskConflict:
            pass
    return RedirectResponse(f"/app/review-tasks/{task_id}", status_code=303)


@app.post("/app/review-tasks/{task_id}/resume")
def review_task_resume(request: Request, task_id: str):
    state = review_task.get_task(task_id)
    if state is None:
        return RedirectResponse("/app", status_code=303)
    config = settings_store.ai_config()
    if config is None:
        return RedirectResponse(f"/app/review-tasks/{task_id}", status_code=303)
    if review_task.config_fingerprint(config) != state["config_fingerprint"]:
        return _render(
            request,
            "review_task.html",
            {
                "task": state,
                "ai": settings_store.ai_view(),
                "error": "模型目的地或模型名已改变；请确认新目的地后再继续。",
                "destination": state.get("destination", ""),
                "active": "review",
            },
            status_code=409,
        )
    expected = int(state["version"])
    state["version"] = expected + 1
    state["status"] = "running"
    state["last_error"] = ""
    state["deadline_at"] = (datetime.now(timezone.utc) + review_task.TASK_TTL).isoformat()
    review_task.save_task(state, expected)
    state = _drive_task(state, str(state.get("run_id", "")), config)
    return RedirectResponse(f"/app/review-tasks/{task_id}", status_code=303)


@app.post("/app/review-tasks/{task_id}/reconfirm")
def review_task_reconfirm(request: Request, task_id: str, config_fingerprint: str = Form("")):
    state = review_task.get_task(task_id)
    if state is None:
        return RedirectResponse("/app", status_code=303)
    config = settings_store.ai_config()
    if config is None:
        return RedirectResponse(f"/app/review-tasks/{task_id}", status_code=303)
    state["config_fingerprint"] = review_task.config_fingerprint(config)
    state["destination"] = review_task.destination_label(config)
    state["model_label"] = config["model"]
    if state["status"] != "config_changed":
        return RedirectResponse(f"/app/review-tasks/{task_id}", status_code=303)
    if config_fingerprint != review_task.config_fingerprint(config):
        return PlainTextResponse("确认页已过期；请重新打开任务页后再确认。", status_code=409)
    expected = int(state["version"])
    state["version"] = expected + 1
    state["status"] = "running"
    state["last_error"] = ""
    state["deadline_at"] = (datetime.now(timezone.utc) + review_task.TASK_TTL).isoformat()
    review_task.save_task(state, expected)
    return RedirectResponse(f"/app/review-tasks/{task_id}", status_code=303)


@app.get("/app/reviews/{review_id}", response_class=HTMLResponse)
def review_page(request: Request, review_id: str, saved: int = 0):
    try:
        return _render_review(request, review_id, notice="复核单已保存。" if saved else "")
    except NotFound as exc:
        raise HTTPException(404, str(exc)) from exc


@app.post("/app/reviews/{review_id}/memo", response_class=HTMLResponse)
def review_memo(
    request: Request, review_id: str, title: str = Form(""), body: str = Form(""), base_revision: int = Form(0)
):
    try:
        db.update_review(review_id, base_revision, title, body)
    except NotFound as exc:
        raise HTTPException(404, str(exc)) from exc
    except RevisionConflict as exc:
        return _render_review(
            request,
            review_id,
            draft_title=title,
            draft_body=body,
            base_revision=exc.current_revision,
            error=str(exc),
            status_code=409,
        )
    return RedirectResponse(f"/app/reviews/{review_id}?saved=1", status_code=303)


@app.get("/app/reviews/{review_id}/export.md")
def review_export(review_id: str):
    try:
        record = db.get_review(review_id)
    except NotFound as exc:
        raise HTTPException(404, str(exc)) from exc
    content = review_markdown(record).encode("utf-8")
    return Response(
        content,
        media_type="text/markdown; charset=utf-8",
        headers=_attachment_headers(f"{review_id}.md"),
    )


@app.get("/app/assistant", response_class=HTMLResponse)
def assistant_page(request: Request):
    return _render(
        request,
        "assistant.html",
        {
            "ai": settings_store.ai_view(),
            "text": "",
            "proposal": None,
            "draft_id": "",
            "error": "",
            "active": "assistant",
        },
    )


@app.post("/app/assistant", response_class=HTMLResponse)
def assistant_run(request: Request, text: str = Form("")):
    ai = settings_store.ai_view()
    try:
        draft = _save_draft(text)
    except SettingsError as exc:
        return _render(
            request,
            "assistant.html",
            {
                "ai": ai,
                "text": text,
                "proposal": None,
                "draft_id": "",
                "error": str(exc),
                "active": "assistant",
            },
        )
    except ModelError as exc:
        return _render(
            request,
            "assistant.html",
            {
                "ai": ai,
                "text": text,
                "proposal": None,
                "draft_id": "",
                "error": exc.message,
                "active": "assistant",
            },
        )
    return _render(
        request,
        "assistant.html",
        {
            "ai": ai,
            "text": text,
            "proposal": draft,
            "draft_id": draft["draft_id"],
            "error": "",
            "active": "assistant",
        },
    )


@app.get("/app/me", response_class=HTMLResponse)
def me(request: Request):
    context = service.dashboard()
    context.update({"settings": settings_store.read(), "active": "me"})
    return _render(request, "me.html", context)


@app.get("/app/settings", response_class=HTMLResponse)
def settings_page(request: Request, saved: int = 0):
    return _render(
        request,
        "settings.html",
        {
            "settings": settings_store.read(),
            "ai": settings_store.ai_view(),
            "saved": bool(saved),
            "active": "settings",
        },
    )


@app.post("/app/settings")
def save_profile(
    request: Request,
    display_name: str = Form("本机用户"),
    unit: str = Form("项"),
    timezone: str = Form("Asia/Shanghai"),
):
    settings_store.save_profile(display_name, unit, timezone)
    return RedirectResponse("/app/settings?saved=1", status_code=303)


@app.get("/app/settings/ai")
def ai_settings_page(request: Request, saved: int = 0):
    return _render(
        request,
        "settings_ai.html",
        {
            "ai": settings_store.ai_view(),
            "error": "",
            "saved": bool(saved),
            "active": "settings",
        },
    )


@app.post("/app/settings/ai")
def save_ai(request: Request, base_url: str = Form(""), model: str = Form(""), api_key: str = Form("")):
    settings_store.save_ai(base_url, model, api_key)
    return RedirectResponse("/app/settings/ai?saved=1", status_code=303)


@app.post("/app/settings/ai/test")
def test_ai(request: Request):
    config = settings_store.ai_config()
    if config is None:
        return _render(
            request,
            "settings_ai.html",
            {
                "ai": settings_store.ai_view(),
                "error": "先保存 Base URL、模型名和 Key，再测试",
                "saved": False,
                "active": "settings",
            },
        )
    try:
        _build_model_client(config).test_connection()
    except (ModelError, SettingsError) as exc:
        message = exc.message if isinstance(exc, ModelError) else str(exc)
        settings_store.mark_test(False, message)
        return _render(
            request,
            "settings_ai.html",
            {
                "ai": settings_store.ai_view(),
                "error": message,
                "saved": False,
                "active": "settings",
            },
        )
    settings_store.mark_test(True)
    return RedirectResponse("/app/settings/ai?saved=1", status_code=303)


@app.post("/app/settings/ai/delete-key")
def delete_ai_key():
    settings_store.delete_key()
    return RedirectResponse("/app/settings/ai?saved=1", status_code=303)


@app.get("/app/legacy", response_class=HTMLResponse)
def legacy_page(request: Request):
    return _render(
        request,
        "legacy.html",
        {
            "records": db.legacy_records(20),
            "values": PRODUCT["sample"],
            "error": "",
            "active": "legacy",
        },
    )


@app.post("/app/legacy/run", response_class=HTMLResponse)
async def legacy_run(request: Request):
    form = await request.form()
    fields = {field["name"]: str(form.get(field["name"]) or "") for field in PRODUCT["fields"]}
    try:
        data = service.legacy_execute(fields)
    except DomainError as exc:
        return _render(
            request,
            "legacy.html",
            {
                "records": db.legacy_records(20),
                "values": fields,
                "error": str(exc),
                "active": "legacy",
            },
            status_code=400,
        )
    return RedirectResponse(f"/app/legacy/records/{data['id']}", status_code=303)


@app.get("/app/legacy/records/{record_id}.csv")
def legacy_csv(record_id: str):
    rec = service.legacy_detail(record_id)
    if rec is None:
        raise HTTPException(404, "记录不存在")
    content = rec["result"].get("artifact", {}).get("content", "")
    return Response(content, media_type="text/csv; charset=utf-8", headers=_attachment_headers(f"{record_id}.csv"))


@app.get("/app/legacy/records/{record_id}.md")
def legacy_md(record_id: str):
    rec = service.legacy_detail(record_id)
    if rec is None:
        raise HTTPException(404, "记录不存在")
    result = rec["result"]
    lines = [f"# {result['title']}", "", result["summary"], ""]
    for metric in result.get("metrics", []):
        lines.append(f"- **{metric['label']}**：{metric['value']}")
    for section in result.get("sections", []):
        lines += ["", f"## {section['heading']}"]
        if section.get("type") == "table":
            lines.append("| " + " | ".join(section["columns"]) + " |")
            lines.append("| " + " | ".join("---" for _ in section["columns"]) + " |")
            for row in section["rows"]:
                lines.append("| " + " | ".join(str(v) for v in row) + " |")
        elif section.get("type") == "list":
            for item in section.get("items", []):
                lines.append(f"- {item}")
        else:
            lines.append(section.get("text", ""))
    content = "\n".join(lines) + "\n"
    return Response(content, media_type="text/markdown; charset=utf-8", headers=_attachment_headers(f"{record_id}.md"))


@app.get("/app/legacy/records/{record_id}", response_class=HTMLResponse)
def legacy_record(request: Request, record_id: str):
    rec = service.legacy_detail(record_id)
    if rec is None:
        raise HTTPException(404, "记录不存在")
    return _render(request, "legacy_record.html", {"rec": rec, "active": "legacy"})


@app.get("/app/records", response_class=HTMLResponse)
def legacy_records_alias(request: Request):
    return RedirectResponse("/app/legacy", status_code=307)


@app.get("/app/records/{record_id}", response_class=HTMLResponse)
def legacy_record_alias(request: Request, record_id: str):
    return RedirectResponse(f"/app/legacy/records/{record_id}", status_code=307)


@app.get("/help", response_class=HTMLResponse)
def help_page(request: Request):
    return _render(request, "help.html", {"active": "help"})


@app.get("/nope", response_class=PlainTextResponse)
def explicit_not_found():
    raise HTTPException(404, "这个档案夹里没有这一页")
