"""A6-CONTENT：内容审计输出与阻断语义。"""
from types import SimpleNamespace

from app.services import content_audit


def test_content_audit_returns_blocked_with_messages(monkeypatch):
    monkeypatch.setattr(content_audit, "workflow_configured", lambda _workflow: True)
    fake = SimpleNamespace(run=lambda workflow, inputs: {"status": "blocked", "violations": [{"kind": "fabricated", "message": "无来源事实"}]})
    status, messages = content_audit.audit_content("cover_letter", [{"text": "x"}], {"item_ids": [], "requirement_ids": []}, client=fake)
    assert status == "blocked" and messages == ["无来源事实"]


def test_content_audit_unconfigured_is_unavailable():
    # 当前测试环境未配置 Dify；未配置不得伪装成 passed。
    status, messages = content_audit.audit_content("cover_letter", [], {})
    assert status == "unavailable" and messages == []
