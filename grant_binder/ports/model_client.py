"""模型端口：应用层只依赖这个协议，不直接碰 HTTP。"""

from __future__ import annotations

from typing import Any, Protocol


class ModelError(Exception):
    """模型不可用、超时或输出不符合约定。code 供页面稳定展示。"""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class ModelClient(Protocol):
    def propose_fields(self, text: str) -> dict[str, Any]:
        """从自由文本提取字段，返回 {"fields": {...}, "missing": [...], "notes": [...]}。"""

    def plan_review(self, context: dict[str, Any], history: list[dict[str, Any]]) -> dict[str, Any]:
        """只读规划：返回 {"action": ..., "args": {...}, "reason": ...}。"""

    def judge_review(self, context: dict[str, Any], trace: list[dict[str, Any]]) -> dict[str, Any]:
        """复核判断：返回风险、理由、引用和待核实项。"""

    def explain_review(
        self, context: dict[str, Any], judgment: dict[str, Any], trace: list[dict[str, Any]]
    ) -> dict[str, Any]:
        """复核解释：返回摘要、要点、引用和边界。"""

    def generate_review_memo(
        self, context: dict[str, Any], judgment: dict[str, Any], trace: list[dict[str, Any]]
    ) -> dict[str, Any]:
        """生成可编辑的四段复核单。"""

    def test_connection(self) -> None:
        """发一次最小请求；失败抛 ModelError。"""


__all__ = ["ModelClient", "ModelError"]
