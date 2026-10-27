"""A6-CONTENT：内容类 AI 输出的独立审计（求职信/面试准备/资料补全）。

为什么独立于 fact_audit_v1：A6 现有契约只接受单条 suggestion，形状不匹配段落/
问题/STAR。这里用独立 workflow，只返回 status/violations，不改写正文；未配置时
返回 unavailable，由调用方决定是否接受“未审计”的 AI 内容。
"""
from __future__ import annotations

from app.integrations.dify import configured_client, workflow_configured
from app.schemas.dify_content import ContentAuditOut

CONTENT_AUDIT_WORKFLOW = "content_audit_v1"
INSTRUCTION = "只审计输入内容是否编造、引用不在 sources 的 ID、绝对承诺/排名或超范围；只输出 status/violations，不改写正文。"


def audit_content(kind: str, items: list[dict], sources: dict, client=None) -> tuple[str, list[str]]:
    """返回 (status, messages)；未配置返回 unavailable，blocked 由调用方 fallback。"""
    if not workflow_configured(CONTENT_AUDIT_WORKFLOW):
        return "unavailable", []
    result = (client or configured_client()).run(CONTENT_AUDIT_WORKFLOW, {
        "content": {"kind": kind, "items": items, "sources": sources},
        "instruction": INSTRUCTION,
    })
    output = ContentAuditOut.model_validate(result)
    if output.status == "blocked" and not output.violations:
        raise ValueError("content_audit_invalid")
    return output.status, [violation.message for violation in output.violations]
