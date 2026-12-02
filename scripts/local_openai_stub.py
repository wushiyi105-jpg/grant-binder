"""本地 OpenAI 兼容桩，只用于 Grant Binder v0.1.5 截图与分支证据，不是真实模型。"""

from __future__ import annotations

import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any


def _plan(payload: dict[str, Any]) -> dict[str, Any]:
    user = json.loads(payload["messages"][-1]["content"])
    context = user.get("context") or {}
    history = user.get("history") or []
    used = [item.get("tool") for item in history]
    last_result = (history[-1].get("result") if history else {}) or {}
    if "application_context" not in used:
        return {"action": "application_context", "args": {}, "reason": "先读申请计数和最近核验单"}
    blocking = last_result.get("blocking_ids") or context.get("blocking_ids") or []
    if blocking and "blocking_items" not in used:
        return {"action": "blocking_items", "args": {}, "reason": "读取缺件、无负责人和旧确认"}
    if blocking and "item_context" not in used:
        return {
            "action": "item_context",
            "args": {"item": str(blocking[0])},
            "reason": "核对第一条阻断的负责人和状态",
        }
    if not blocking:
        return {"action": "finish", "args": {}, "reason": "没有阻断"}
    if "submission_basis" not in used:
        return {"action": "submission_basis", "args": {}, "reason": "确认应提交数和人工动作"}
    return {"action": "finish", "args": {}, "reason": "依据足够"}


def _judge(payload: dict[str, Any]) -> dict[str, Any]:
    user = json.loads(payload["messages"][-1]["content"])
    context = user.get("context") or {}
    counts = context.get("counts") or {}
    missing = int(counts.get("missing") or 0)
    no_owner = int(counts.get("no_owner") or 0)
    review = int(counts.get("review") or 0)
    if missing or no_owner or context.get("check_stale"):
        severity = "high"
        headline = (
            f"不能直接提交：{missing} 项缺件、{no_owner} 项无负责人、"
            f"{review} 项待核实；最近核验单落后当前申请。"
        )
        reasons = [
            "A04 预算明细缺附件，先补齐并重新核验。",
            "A06 合作单位意向书缺附件，合作单位口径必须补齐。",
            "A02 上年度活动报告受通知 v2 影响，旧确认不沿用。",
            "A07 场地使用证明需要租期覆盖声明，并指定负责人。",
        ]
    elif review:
        severity = "medium"
        headline = f"仍需复核：{review} 项待核实，不能把待核实写成齐套。"
        reasons = ["先完成待核实项，再重新生成核验单。"]
    else:
        severity = "none"
        headline = "本机齐套检查已通过；正式提交仍需经办人确认。"
        reasons = ["没有缺件、无负责人或旧确认。"]
    return {
        "severity": severity,
        "headline": headline,
        "reasons": reasons,
        "citations": [
            {"source": "summary"},
            {"source": "metric:缺件"},
            {"source": "item:A04"},
            {"source": "tool:2"},
        ],
        "uncertainties": ["附件真伪、盖章签字、系统受理和通知解释权未验证。"],
    }


def _explain(payload: dict[str, Any]) -> dict[str, Any]:
    user = json.loads(payload["messages"][-1]["content"])
    context = user.get("context") or {}
    counts = context.get("counts") or {}
    if counts.get("missing") or counts.get("no_owner") or context.get("check_stale"):
        summary = "本机仍有缺件、无负责人和旧确认，且最近核验单落后；现在不能直接提交。"
        points = [
            f"{counts.get('required', 0)} 项应提交：{counts.get('ok', 0)} 项齐套、"
            f"{counts.get('missing', 0)} 项缺件、{counts.get('review', 0)} 项待核实。",
            "A04 预算明细和 A06 合作单位意向书缺附件；A07 还缺负责人。",
            "A02 的旧确认受通知 v2 影响，必须重新核对，不能沿用。",
            "先补件、指定负责人、重新生成核验单，再交给复核人。",
        ]
    else:
        summary = "本机齐套检查通过，没有缺件、无负责人或旧确认。"
        points = ["按原流程核对盖章页和提交渠道。", "正式提交仍由经办人完成。"]
    return {
        "summary": summary,
        "points": points,
        "citations": [{"source": "summary"}, {"source": "item:A04"}],
        "uncertainty": "不验证附件真伪、盖章签字、系统受理或通知解释权。",
    }


def _memo(payload: dict[str, Any]) -> dict[str, Any]:
    user = json.loads(payload["messages"][-1]["content"])
    context = user.get("context") or {}
    counts = context.get("counts") or {}
    blocking = bool(counts.get("missing") or counts.get("no_owner") or context.get("check_stale"))
    if blocking:
        body = (
            f"## 当前申请\n{context.get('application', {}).get('name', '微光阅读社')} "
            f"申请 {context.get('call', {}).get('title', '2027 社区文化微光计划')}，"
            f"当前申请 r{context.get('application', {}).get('revision', 3)}；"
            f"{counts.get('required', 7)} 项应提交、{counts.get('ok', 3)} 项齐套、"
            f"{counts.get('missing', 2)} 项缺件、{counts.get('review', 2)} 项待核实。\n\n"
            "## 提交前必须处理\n"
            "- A04 预算明细：补齐附件并核验后重新生成核验单。\n"
            "- A06 合作单位意向书：补齐合作单位盖章件。\n"
            "- A02 上年度活动报告：通知 v2 已变化，旧确认不沿用，重新核对决算页。\n"
            "- A07 场地使用证明：补租期覆盖声明，并指定负责人。\n"
            "- 当前申请 r3，最近核验单 r2；重新生成齐套核验单。\n\n"
            "不能直接提交。\n\n"
            "## 交给复核人\n交接本页、最近核验单、submission-manifest.csv 和材料包；"
            "补件、改申请、重新核验或正式提交仍由经办人按原流程完成。\n\n"
            "## 边界\n只依据本机申报快照与核验记录，不验证附件真伪、盖章签字、"
            "系统受理、通知解释权或真实提交结果。"
        )
        title = "申报复核单 · 微光阅读社 · 阻断待处理"
    else:
        body = (
            f"## 当前申请\n{context.get('application', {}).get('name', '微光阅读社')} "
            f"申请 {context.get('call', {}).get('title', '2027 社区文化微光计划')}，本机齐套。\n\n"
            "## 提交前必须处理\n没有本机阻断项；按原流程核对盖章页和提交渠道。\n\n"
            "## 交给复核人\n交接本页、核验单和材料包；正式提交仍由经办人完成。\n\n"
            "## 边界\n只依据本机申报快照。"
        )
        title = "申报复核单 · 微光阅读社 · 本机齐套"
    return {"title": title, "body": body, "citations": [{"source": "summary"}]}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b'{"ok":true}')

    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length", "0"))
        payload = json.loads(self.rfile.read(length) or b"{}")
        messages = payload.get("messages") or []
        system = messages[0].get("content", "") if messages else ""
        if "只读复核规划器" in system:
            content = _plan(payload)
        elif "复核判断器" in system:
            content = _judge(payload)
        elif "复核解释器" in system:
            content = _explain(payload)
        elif "复核单生成器" in system:
            content = _memo(payload)
        else:
            content = {"ok": True}
        body = json.dumps(
            {"choices": [{"message": {"content": json.dumps(content, ensure_ascii=False)}}]},
            ensure_ascii=False,
        ).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_args: Any) -> None:
        return


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8766)
    args = parser.parse_args()
    ThreadingHTTPServer(("127.0.0.1", args.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
