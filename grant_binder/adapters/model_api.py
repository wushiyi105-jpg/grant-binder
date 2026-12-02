"""OpenAI 兼容模型适配器。Key 只在内存中使用，不写日志、不进页面。"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import httpx

from grant_binder.ports.model_client import ModelError

ROOT = Path(__file__).resolve().parents[2]
TIMEOUT = float(os.getenv("GRANT_BINDER_AI_TIMEOUT", "20"))


class OpenAICompatibleClient:
    def __init__(self, base_url: str, model: str, api_key: str, prompt_path: Path | None = None) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.api_key = api_key
        self.prompt_path = prompt_path or (ROOT / "prompts" / "grant-binder_extract.md")

    def _prompt(self) -> str:
        return self._read_prompt("grant-binder_extract.md")

    def _read_prompt(self, name: str) -> str:
        try:
            return (self.prompt_path.parent / name).read_text(encoding="utf-8")
        except OSError as exc:
            raise ModelError("prompt_missing", f"提示词文件缺失：prompts/{name}") from exc

    def _request(self, messages: list[dict[str, str]]) -> dict[str, Any]:
        try:
            response = httpx.post(
                f"{self.base_url}/chat/completions",
                headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
                json={"model": self.model, "messages": messages, "temperature": 0},
                timeout=TIMEOUT,
            )
            response.raise_for_status()
        except httpx.TimeoutException as exc:
            raise ModelError("timeout", f"模型请求超过 {TIMEOUT:g} 秒") from exc
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            message = "Key 无效或没有权限" if status in (401, 403) else f"模型接口返回 HTTP {status}"
            raise ModelError("http", message) from exc
        except httpx.HTTPError as exc:
            raise ModelError("network", "无法连接模型接口；请检查 Base URL 和网络") from exc
        try:
            payload = response.json()
            content = payload["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise ModelError("protocol", "模型返回不是 OpenAI 兼容格式") from exc
        return {"content": content}

    def _chat_json(self, name: str, payload: dict[str, Any]) -> dict[str, Any]:
        result = self._request(
            [
                {"role": "system", "content": self._read_prompt(name)},
                {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
            ]
        )
        content = result["content"]
        if not isinstance(content, str) or not content.strip():
            raise ModelError("empty", "模型没有返回内容")
        cleaned = content.strip()
        if cleaned.startswith("```"):
            cleaned = cleaned.strip("`")
            if cleaned.startswith("json"):
                cleaned = cleaned[4:]
        try:
            parsed = json.loads(cleaned)
        except json.JSONDecodeError as exc:
            raise ModelError("json", "模型返回不是合法 JSON；请重试或手动填写") from exc
        if not isinstance(parsed, dict):
            raise ModelError("schema", "模型返回不是 JSON 对象")
        return parsed

    def propose_fields(self, text: str) -> dict[str, Any]:
        result = self._request(
            [
                {"role": "system", "content": self._prompt()},
                {"role": "user", "content": text},
            ]
        )
        content = result["content"]
        if not isinstance(content, str) or not content.strip():
            raise ModelError("empty", "模型没有返回字段内容")
        cleaned = content.strip()
        if cleaned.startswith("```"):
            cleaned = cleaned.strip("`")
            if cleaned.startswith("json"):
                cleaned = cleaned[4:]
        try:
            parsed = json.loads(cleaned)
        except json.JSONDecodeError as exc:
            raise ModelError("json", "模型返回不是合法 JSON；请重试或手动填写") from exc
        if not isinstance(parsed, dict) or not isinstance(parsed.get("fields", {}), dict):
            raise ModelError("schema", "模型返回缺少 fields 对象")
        return parsed

    def plan_review(self, context: dict[str, Any], history: list[dict[str, Any]]) -> dict[str, Any]:
        return self._chat_json(
            "grant-binder_plan.md",
            {"task": "只读复核规划", "context": context, "history": history},
        )

    def judge_review(self, context: dict[str, Any], trace: list[dict[str, Any]]) -> dict[str, Any]:
        return self._chat_json(
            "grant-binder_judge.md",
            {"task": "复核判断", "context": context, "trace": trace},
        )

    def explain_review(
        self, context: dict[str, Any], judgment: dict[str, Any], trace: list[dict[str, Any]]
    ) -> dict[str, Any]:
        return self._chat_json(
            "grant-binder_explain.md",
            {"task": "复核解释", "context": context, "judgment": judgment, "trace": trace},
        )

    def generate_review_memo(
        self, context: dict[str, Any], judgment: dict[str, Any], trace: list[dict[str, Any]]
    ) -> dict[str, Any]:
        return self._chat_json(
            "grant-binder_generate.md",
            {"task": "生成四段复核单", "context": context, "judgment": judgment, "trace": trace},
        )

    def test_connection(self) -> None:
        self._request([{"role": "user", "content": "只回复 ok"}])


__all__ = ["OpenAICompatibleClient"]
