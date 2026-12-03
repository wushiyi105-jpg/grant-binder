"""Grant Binder v0.1.10：只读 AI 申报复核。

四条能力都在本机核验快照之上工作：判断、解释、四段复核单、只读工具规划。
领域层负责风险下限和阻断动作；模型只能补充理由，不能把阻断说成可提交。
"""

from __future__ import annotations

import json
import re
from typing import Any, Callable

from grant_binder.app import service
from grant_binder.domain.completeness import DomainError
from grant_binder.ports.model_client import ModelClient, ModelError

MAX_STEPS = 5
ALLOWED_TOOLS = ("application_context", "blocking_items", "item_context", "submission_basis", "finish")
SEVERITY_RANK = {"none": 0, "low": 1, "medium": 2, "high": 3}
SEVERITY_LABEL = {"none": "无阻断", "low": "低风险", "medium": "需复核", "high": "高风险"}
STATUS_LABEL = {"ready": "本机齐套", "needs_review": "仍需复核", "blocked": "不能提交"}
UNSAFE_SUBMIT = re.compile(r"可以直接提交|可以先提交|已经齐套|无缺件|可以提交")
SECTION_HEADINGS = ("当前申请", "提交前必须处理", "交给复核人", "边界")
DEFAULT_UNCERTAINTY = "只依据本机申报快照与核验记录，不验证附件真伪、盖章签字、系统受理、通知解释权或真实提交结果。"
DEFAULT_HANDOFF = (
    "交接本页、最近核验单、submission-manifest.csv 和材料包；补件、改申请、重新核验或正式提交仍由经办人按原流程完成。"
)


def _text(value: Any, limit: int = 600) -> str:
    return str(value or "").strip()[:limit]


def _safe_item(item: dict[str, Any]) -> dict[str, Any]:
    attachments = item.get("attachments") or []
    verified = [att for att in attachments if att.get("verified")]
    expires = [str(att.get("expires_at")) for att in attachments if att.get("expires_at")]
    return {
        "code": str(item.get("code") or ""),
        "title": str(item.get("title") or ""),
        "section": str(item.get("section") or ""),
        "type_label": str(item.get("type_label") or ""),
        "applies_label": str(item.get("applies_label") or ""),
        "owner": str(item.get("owner") or ""),
        "owner_missing": bool(item.get("owner_missing")),
        "due_date": str(item.get("due_date") or ""),
        "days_left": item.get("days_left"),
        "status": str(item.get("status") or ""),
        "status_label": str(item.get("status_label") or ""),
        "stale_confirmation": bool(item.get("stale_confirmation")),
        "reasons": [str(reason) for reason in item.get("reasons") or []],
        "attachment_count": len(attachments),
        "verified_attachment_count": len(verified),
        "expires_at": sorted(expires),
    }


def _actions(context: dict[str, Any]) -> list[str]:
    actions: list[str] = []
    for item in context["items"]:
        if item["status"] == "missing":
            actions.append(f"{item['code']} {item['title']}：补齐附件并核验后重新生成核验单。")
        elif item["owner_missing"]:
            actions.append(f"{item['code']} {item['title']}：指定负责人，再补附件或确认。")
        elif item["stale_confirmation"]:
            actions.append(f"{item['code']} {item['title']}：通知版本已变化，旧确认不沿用，重新核对。")
        elif item["status"] == "review":
            actions.append(f"{item['code']} {item['title']}：{('；'.join(item['reasons']) or '完成人工确认')}。")
    if context["check_stale"]:
        actions.append(
            f"当前申请 r{context['application']['revision']}，最近核验单 r"
            f"{context['check'].get('application_revision', '?')}；重新生成齐套核验单。"
        )
    return list(dict.fromkeys(actions))


def build_context(application_id: str = "") -> dict[str, Any]:
    """从当前工作台取一份不含原文、文件名、备注和密钥的安全上下文。"""
    data = service.dashboard(application_id)
    application = data["application"]
    call = data["call"]
    counts = dict(data["counts"])
    items = [_safe_item(item) for item in data["items"] if item.get("applies")]
    blocking = [
        item for item in items if item["status"] == "missing" or item["owner_missing"] or item["stale_confirmation"]
    ]
    review_items = [item for item in items if item["status"] == "review"]
    optional = [item for item in items if item["status"] == "optional_open"]
    check = data.get("last_check") or {}
    check_stale = bool(data.get("check_stale"))
    deadline_passed = int(data.get("deadline_days") or 0) < 0
    if counts.get("missing", 0) or counts.get("no_owner", 0) or check_stale or deadline_passed:
        status = "blocked"
        severity_floor = "high"
    elif counts.get("review", 0):
        status = "needs_review"
        severity_floor = "medium"
    elif counts.get("optional_open", 0):
        status = "needs_review"
        severity_floor = "low"
    else:
        status = "ready"
        severity_floor = "none"
    if status == "blocked":
        headline = (
            f"不能直接提交：{counts.get('missing', 0)} 项缺件、"
            f"{counts.get('no_owner', 0)} 项无负责人、{counts.get('review', 0)} 项待核实"
            + ("；最近核验单落后于当前申请。" if check_stale else "。")
        )
    elif status == "needs_review":
        headline = f"仍需复核：{counts.get('review', 0)} 项待核实、{counts.get('optional_open', 0)} 项可选未交。"
    else:
        headline = "本机齐套检查已通过；正式提交仍需经办人按原流程确认。"
    context = {
        "application": {
            "id": str(application.get("id") or ""),
            "name": str(application.get("applicant_name") or ""),
            "type_label": str(application.get("type_label") or ""),
            "has_partner": bool(application.get("has_partner")),
            "channel_label": str(application.get("channel_label") or ""),
            "revision": int(application.get("revision") or 0),
        },
        "call": {
            "id": str(call.get("id") or ""),
            "title": str(call.get("title") or ""),
            "funder": str(call.get("funder") or ""),
            "version_label": str(call.get("version_label") or ""),
        },
        "deadline": {
            "deadline_at": str(data.get("deadline_at") or ""),
            "deadline_display": str(data.get("deadline_display") or ""),
            "target_submit_at": str(data.get("target_submit_at") or ""),
            "target_display": str(data.get("target_display") or ""),
            "timezone": str(data.get("timezone") or ""),
            "deadline_label": str(data.get("deadline_label") or ""),
            "target_label": str(data.get("target_label") or ""),
            "deadline_days": int(data.get("deadline_days") or 0),
        },
        "counts": counts,
        "items": items,
        "blocking_ids": [item["code"] for item in blocking],
        "review_ids": [item["code"] for item in review_items],
        "optional_ids": [item["code"] for item in optional],
        "check": {
            "id": str(check.get("id") or ""),
            "application_revision": int(check.get("application_revision") or 0),
            "checked_at": str(check.get("checked_at") or ""),
            "status": str(check.get("status") or ""),
            "summary": str(check.get("summary") or ""),
        },
        "check_stale": check_stale,
        "deadline_passed": deadline_passed,
        "status": status,
        "severity_floor": severity_floor,
        "headline": headline,
        "summary": str(data.get("summary") or ""),
    }
    context["actions"] = _actions(context)
    return context


def _model_context(context: dict[str, Any]) -> dict[str, Any]:
    """模型只看计数和摘要；逐项明细由工具按需取。"""
    return {
        "application": context["application"],
        "call": context["call"],
        "deadline": context["deadline"],
        "counts": context["counts"],
        "blocking_ids": context["blocking_ids"],
        "review_ids": context["review_ids"],
        "optional_ids": context["optional_ids"],
        "check": context["check"],
        "check_stale": context["check_stale"],
        "deadline_passed": context["deadline_passed"],
        "status": context["status"],
        "severity_floor": context["severity_floor"],
        "headline": context["headline"],
        "summary": context["summary"],
        "actions": context["actions"],
    }


def _find_item(context: dict[str, Any], raw: str) -> dict[str, Any]:
    code = raw.strip()
    if code.lower().startswith("item:"):
        code = code[5:]
    code = code.upper()
    item = next((entry for entry in context["items"] if entry["code"].upper() == code), None)
    if item is None:
        raise DomainError(f"条款不在当前申请的可提交范围内：{raw}")
    return item


def execute_tool(context: dict[str, Any], tool: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
    """执行只读工具；参数越界、未知工具或无效条款都由这里拒绝。"""
    args = args or {}
    if tool not in ALLOWED_TOOLS:
        raise DomainError(f"未授权的复核工具：{tool}")
    if not isinstance(args, dict):
        raise DomainError("工具参数必须是对象")
    if tool == "finish":
        if args:
            raise DomainError("finish 不接受参数")
        return {"finished": True}
    if tool == "application_context":
        if args:
            raise DomainError("application_context 不接受参数")
        return {
            "application": context["application"],
            "call": context["call"],
            "deadline": context["deadline"],
            "counts": context["counts"],
            "check": context["check"],
            "check_stale": context["check_stale"],
            "ready": context["status"] == "ready",
            "severity_floor": context["severity_floor"],
            "blocking_ids": context["blocking_ids"],
        }
    if tool == "blocking_items":
        if args:
            raise DomainError("blocking_items 不接受参数")
        items = [item for item in context["items"] if item["code"] in context["blocking_ids"]]
        return {"blocking_ids": context["blocking_ids"], "blocking_count": len(items), "items": items}
    if tool == "submission_basis":
        if args:
            raise DomainError("submission_basis 不接受参数")
        basis = [
            f"{context['counts'].get('required', 0)} 项应提交",
            f"{context['counts'].get('ok', 0)} 项齐套",
            f"{context['counts'].get('missing', 0)} 项缺件",
            f"{context['counts'].get('review', 0)} 项待核实",
            f"{context['counts'].get('no_owner', 0)} 项无负责人",
            f"{context['counts'].get('optional_open', 0)} 项可选未交",
        ]
        if context["check_stale"]:
            basis.append(
                f"最近核验单 r{context['check'].get('application_revision', '?')} "
                f"落后当前申请 r{context['application']['revision']}"
            )
        return {
            "counts": context["counts"],
            "check_stale": context["check_stale"],
            "ready": context["status"] == "ready",
            "basis": basis,
            "actions": context["actions"],
        }
    if tool == "item_context":
        allowed = {"item"}
        extra = set(args) - allowed
        if extra:
            raise DomainError(f"item_context 不接受参数：{', '.join(sorted(extra))}")
        item = _find_item(context, str(args.get("item") or ""))
        return {"item": item}
    raise DomainError(f"未授权的复核工具：{tool}")


def _citation(source: str, context: dict[str, Any], trace: list[dict[str, Any]]) -> dict[str, str]:
    raw = source.strip()
    if raw == "summary":
        return {"source": raw, "label": "本机结论", "detail": context["summary"]}
    if raw.startswith("metric:"):
        key = raw.split(":", 1)[1].strip()
        aliases = {
            "应提交": "required",
            "齐套": "ok",
            "已齐套": "ok",
            "缺件": "missing",
            "待核实": "review",
            "可选": "optional_open",
            "未交": "optional_open",
            "无负责人": "no_owner",
        }
        count_key = aliases.get(key, key)
        if count_key in context["counts"]:
            return {"source": raw, "label": f"计数 · {key}", "detail": str(context["counts"][count_key])}
    if raw.startswith("item:"):
        try:
            item = _find_item(context, raw)
        except DomainError:
            return {"source": raw, "label": "来源未定位", "detail": "模型引用的条款不在当前申请内"}
        detail = item["status_label"]
        if item["reasons"]:
            detail += "；" + "；".join(item["reasons"][:3])
        return {"source": raw, "label": f"{item['code']} {item['title']}", "detail": detail}
    if raw.startswith("tool:"):
        try:
            index = int(raw.split(":", 1)[1])
        except ValueError:
            index = 0
        if 1 <= index <= len(trace):
            step = trace[index - 1]
            return {
                "source": raw,
                "label": f"工具 {index} · {step['tool']}",
                "detail": _text(json.dumps(step.get("result") or {}, ensure_ascii=False), 300),
            }
    return {"source": raw or "来源未定位", "label": "来源未定位", "detail": "模型引用不在本机白名单内"}


def _normalize_citations(raw: Any, context: dict[str, Any], trace: list[dict[str, Any]]) -> list[dict[str, str]]:
    values = raw if isinstance(raw, list) else []
    result: list[dict[str, str]] = []
    for item in values[:8]:
        source = str(item.get("source") if isinstance(item, dict) else item or "").strip()
        if not source:
            continue
        result.append(_citation(source, context, trace))
    if not result:
        result.append(_citation("summary", context, trace))
    return result


def _default_headline(context: dict[str, Any]) -> str:
    return str(context["headline"])


def _normalize_judgment(raw: dict[str, Any], context: dict[str, Any], trace: list[dict[str, Any]]) -> dict[str, Any]:
    severity = str(raw.get("severity") or context["severity_floor"]).lower()
    if severity not in SEVERITY_RANK:
        severity = context["severity_floor"]
    if SEVERITY_RANK[severity] < SEVERITY_RANK[context["severity_floor"]]:
        severity = context["severity_floor"]
    headline = _text(raw.get("headline") or raw.get("rationale") or _default_headline(context), 320)
    if context["status"] == "blocked" and UNSAFE_SUBMIT.search(headline):
        headline = _default_headline(context)
    reasons = raw.get("reasons")
    if not isinstance(reasons, list):
        reasons = context["actions"][:6]
    clean_reasons = [_text(reason, 500) for reason in reasons if _text(reason, 500)]
    if not clean_reasons:
        clean_reasons = context["actions"][:6]
    return {
        "status": context["status"],
        "status_label": STATUS_LABEL[context["status"]],
        "severity": severity,
        "severity_label": SEVERITY_LABEL[severity],
        "headline": headline,
        "reasons": clean_reasons[:8],
        "citations": _normalize_citations(raw.get("citations"), context, trace),
        "uncertainties": [_text(item, 400) for item in raw.get("uncertainties") or []][:5] or [DEFAULT_UNCERTAINTY],
    }


def _facts(context: dict[str, Any]) -> list[str]:
    counts = context["counts"]
    facts = [
        f"{counts.get('required', 0)} 项应提交：{counts.get('ok', 0)} 项齐套、"
        f"{counts.get('missing', 0)} 项缺件、{counts.get('review', 0)} 项待核实；"
        f"{counts.get('optional_open', 0)} 项可选未交。",
        f"当前申请 r{context['application']['revision']}；最近核验单 "
        f"{context['check'].get('id') or '无'} / r{context['check'].get('application_revision') or '?'}。",
    ]
    if context["check_stale"]:
        facts.append("最近核验单落后于当前申请，不能拿旧核验单直接提交。")
    return facts


def _normalize_explanation(
    raw: dict[str, Any], context: dict[str, Any], judgment: dict[str, Any], trace: list[dict[str, Any]]
) -> dict[str, Any]:
    summary = _text(raw.get("summary") or judgment["headline"], 500)
    points = raw.get("points")
    if not isinstance(points, list):
        points = judgment["reasons"]
    clean_points = [_text(point, 500) for point in points if _text(point, 500)]
    return {
        "facts": _facts(context),
        "summary": summary,
        "points": clean_points[:8] or judgment["reasons"],
        "citations": _normalize_citations(raw.get("citations"), context, trace),
        "uncertainty": _text(raw.get("uncertainty") or DEFAULT_UNCERTAINTY, 500),
    }


def _default_actions_text(context: dict[str, Any]) -> str:
    return "\n".join(f"- {action}" for action in context["actions"]) or "- 没有阻断项；按原流程复核后提交。"


def _default_section(context: dict[str, Any], heading: str) -> str:
    if heading == "当前申请":
        return (
            f"{context['application']['name']} 申请 {context['call']['title']}，"
            f"当前申请 r{context['application']['revision']}；{context['summary']}"
        )
    if heading == "提交前必须处理":
        if context["status"] == "blocked":
            return _default_actions_text(context) + "\n\n**不能直接提交。** 处理完阻断项后重新生成核验单，再复核。"
        if context["status"] == "needs_review":
            return _default_actions_text(context) + "\n\n先完成待核实项；可选材料可以留空，但不能把待核实写成齐套。"
        return "- 本机没有阻断项；按原流程复核材料、盖章页和提交渠道。"
    if heading == "交给复核人":
        return DEFAULT_HANDOFF
    return DEFAULT_UNCERTAINTY


def _default_body(context: dict[str, Any], judgment: dict[str, Any]) -> str:
    del judgment
    return "\n\n".join(f"## {heading}\n{_default_section(context, heading)}" for heading in SECTION_HEADINGS)


def _replace_section(body: str, heading: str, content: str) -> str:
    pattern = re.compile(rf"(?ms)^## {re.escape(heading)}\s*\n.*?(?=^## |\Z)")
    replacement = f"## {heading}\n{content.strip()}\n\n"
    if pattern.search(body):
        return pattern.sub(replacement, body, count=1).strip()
    return (body.rstrip() + "\n\n" + replacement).strip()


def normalize_memo_body(body: str, context: dict[str, Any]) -> str:
    """补齐四段；有阻断时强制用领域动作覆盖行动段。"""
    text = body.replace("\r\n", "\n").strip()
    if not text:
        text = _default_body(context, {"headline": context["headline"]})
    for heading in SECTION_HEADINGS:
        if f"## {heading}" not in text:
            text = _replace_section(text, heading, _default_section(context, heading))
    if context["status"] == "blocked":
        text = _replace_section(
            text,
            "提交前必须处理",
            _default_actions_text(context) + "\n\n**不能直接提交。** 处理完阻断项后重新生成核验单，再复核。",
        )
        text = UNSAFE_SUBMIT.sub("不能直接提交", text)
        if "不能直接提交" not in text:
            text += "\n\n**不能直接提交。**"
    return text.strip() + "\n"


def _normalize_memo(raw: dict[str, Any], context: dict[str, Any], judgment: dict[str, Any]) -> dict[str, str]:
    title = _text(
        raw.get("title") or f"申报复核单 · {context['application']['name']} · {judgment['severity_label']}", 200
    )
    if context["status"] == "blocked" and UNSAFE_SUBMIT.search(title):
        title = f"申报复核单 · {context['application']['name']} · 阻断待处理"
    body_value = raw.get("body")
    body = body_value if isinstance(body_value, str) else ""
    return {"title": title, "body": normalize_memo_body(body, context)}


def run_review(
    application_id: str, client: ModelClient, model_label: str = "", tool_executor: Callable[..., Any] | None = None
) -> dict[str, Any]:
    """执行规划、判断、解释和生成；任何模型错误向上抛出，不落假记录。"""
    tool_call = tool_executor or execute_tool

    context = build_context(application_id)
    trace: list[dict[str, Any]] = []
    seen: set[str] = set()
    terminated = "finished"
    for step in range(1, MAX_STEPS + 1):
        plan = client.plan_review(_model_context(context), trace)
        if not isinstance(plan, dict):
            raise ModelError("plan_schema", "规划器没有返回对象")
        action = _text(plan.get("action"), 40)
        args = plan.get("args") or {}
        reason = _text(plan.get("reason"), 240)
        if action not in ALLOWED_TOOLS:
            raise ModelError("plan_tool", f"规划器要求未授权工具：{action or '空'}")
        if not isinstance(args, dict):
            raise ModelError("plan_args", "规划器工具参数不是对象")
        key = action + ":" + json.dumps(args, ensure_ascii=False, sort_keys=True)
        if key in seen:
            raise ModelError("plan_loop", f"规划器重复调用同一动作：{action}")
        seen.add(key)
        if action == "finish":
            trace.append({"step": step, "tool": action, "args": args, "reason": reason, "result": {"finished": True}})
            break
        try:
            result = tool_call(context, action, args)
        except DomainError as exc:
            trace.append(
                {
                    "step": step,
                    "tool": action,
                    "args": args,
                    "reason": reason,
                    "error": str(exc),
                    "result": {},
                }
            )
            terminated = "tool_error"
            break
        trace.append({"step": step, "tool": action, "args": args, "reason": reason, "result": result})
        if step == MAX_STEPS:
            terminated = "max_steps"
    if not trace or trace[-1]["tool"] != "finish":
        terminated = "max_steps" if terminated == "finished" else terminated
    judgment = _normalize_judgment(client.judge_review(_model_context(context), trace), context, trace)
    explanation = _normalize_explanation(
        client.explain_review(_model_context(context), judgment, trace), context, judgment, trace
    )
    memo = _normalize_memo(client.generate_review_memo(_model_context(context), judgment, trace), context, judgment)
    return {
        "context": context,
        "judgment": judgment,
        "explanation": explanation,
        "trace": trace,
        "memo": memo,
        "status": context["status"],
        "severity": judgment["severity"],
        "model_label": model_label,
        "plan_terminated": terminated,
    }


def review_markdown(review: dict[str, Any]) -> str:
    payload = review.get("payload") or {}
    context = payload.get("context") or {}
    judgment = payload.get("judgment") or {}
    explanation = payload.get("explanation") or {}
    trace = payload.get("trace") or []
    title = str(review.get("memo_title") or "申报复核单")
    body = str(review.get("memo_body") or "")
    lines = [
        f"# {title}",
        "",
        f"- 申请：{context.get('application', {}).get('name', '')}（{context.get('application', {}).get('id', '')}）",
        f"- 通知：{context.get('call', {}).get('title', '')} / {context.get('call', {}).get('version_label', '')}",
        f"- 当前申请：r{context.get('application', {}).get('revision', '')}",
        f"- 判断：{judgment.get('status_label', '')} / {judgment.get('severity_label', '')}",
        f"- 复核单 revision：{review.get('memo_revision', 1)}",
        "",
        body.strip(),
        "",
        "## 解释",
        "",
    ]
    for fact in explanation.get("facts") or []:
        lines.append(f"- {fact}")
    for point in explanation.get("points") or []:
        lines.append(f"- {point}")
    lines += ["", "## 工具轨迹", "", "| 步 | 工具 | 参数 | 说明 |", "| ---: | --- | --- | --- |"]
    for step in trace:
        args = json.dumps(step.get("args") or {}, ensure_ascii=False, sort_keys=True)
        lines.append(f"| {step.get('step')} | {step.get('tool')} | {args} | {step.get('reason', '')} |")
    lines += ["", "## 引用", ""]
    for citation in judgment.get("citations") or []:
        lines.append(f"- {citation.get('label')}：{citation.get('detail')}（{citation.get('source')}）")
    lines += ["", "> 本复核单只读本机快照；模型不能替代经办人、财务或提交系统。", ""]
    return "\n".join(lines)


__all__ = [
    "ALLOWED_TOOLS",
    "MAX_STEPS",
    "build_context",
    "execute_tool",
    "normalize_memo_body",
    "review_markdown",
    "run_review",
]
