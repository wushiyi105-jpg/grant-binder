"""生成 Grant Binder v0.1.5 的阻断/干净两条复核分支证据。"""

from __future__ import annotations

import copy
import json
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from grant_binder.adapters.model_api import OpenAICompatibleClient
from grant_binder.app import review as review_app

BASE = "http://127.0.0.1:8766/v1"
MODEL = "grant-stub-v015"
KEY = "sk-test-v015-1234"


def _clean_context(context: dict) -> dict:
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


def _client() -> OpenAICompatibleClient:
    return OpenAICompatibleClient(BASE, MODEL, KEY, Path("prompts/grant-binder_extract.md"))


def _branch(result: dict) -> dict:
    memo = result["memo"]["body"]
    return {
        "status": result["status"],
        "severity": result["severity"],
        "plan_terminated": result["plan_terminated"],
        "trace_tools": [step["tool"] for step in result["trace"]],
        "trace_steps": len(result["trace"]),
        "counts": result["context"]["counts"],
        "blocking_ids": result["context"]["blocking_ids"],
        "check_stale": result["context"]["check_stale"],
        "memo_title": result["memo"]["title"],
        "memo_has_four_sections": all(
            f"## {heading}" in memo for heading in ("当前申请", "提交前必须处理", "交给复核人", "边界")
        ),
        "memo_has_action": "## 提交前必须处理" in memo,
        "memo_has_unsafe": "可以直接提交" in memo or "已经齐套" in memo,
        "memo_mentions_cannot_submit": "不能直接提交" in memo,
        "citations": result["judgment"]["citations"],
    }


def main() -> None:
    blocked_context = review_app.build_context("APP-MICRO-2027")
    blocked = review_app.run_review("APP-MICRO-2027", _client(), MODEL)
    clean_context = _clean_context(blocked_context)
    with patch.object(review_app, "build_context", return_value=clean_context):
        clean = review_app.run_review("APP-MICRO-2027", _client(), MODEL)

    payload = {
        "generated_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "base_url": BASE,
        "model": MODEL,
        "blocked": _branch(blocked),
        "clean": _branch(clean),
    }
    out = Path("assets/evidence/grant-binder-v0.1.5-review-branches.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: {"steps": v["trace_steps"], "severity": v["severity"]} for k, v in (("blocked", payload["blocked"]), ("clean", payload["clean"]))}, ensure_ascii=False))
    assert payload["blocked"]["status"] == "blocked"
    assert payload["blocked"]["severity"] == "high"
    assert payload["blocked"]["trace_steps"] == 5
    assert payload["blocked"]["memo_has_four_sections"]
    assert payload["blocked"]["memo_has_action"]
    assert not payload["blocked"]["memo_has_unsafe"]
    assert payload["blocked"]["memo_mentions_cannot_submit"]
    assert payload["clean"]["status"] == "ready"
    assert payload["clean"]["severity"] == "none"
    assert payload["clean"]["trace_steps"] == 2
    assert payload["clean"]["memo_has_four_sections"]
    assert not payload["clean"]["memo_has_unsafe"]


if __name__ == "__main__":
    main()
