"""FUT-08 AI 只读设置与连接测试：只读、env-only、绝不返回 Key、CI 不联网。"""
from urllib.error import URLError

import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.integrations import dify as dify_module
from app.integrations.dify import DifyClient, DifyError
from app.main import app

client = TestClient(app)


def _configure_suggest(monkeypatch, key="test-key-not-real"):
    """把 suggest workflow 配成“已就绪”，用于测试已配置分支。"""
    monkeypatch.setattr(settings, "dify_base_url", "https://dify.example.com/v1")
    monkeypatch.setattr(settings, "dify_suggest_api_key", key)
    monkeypatch.setattr(settings, "dify_suggest_version", "suggest-2026-10")
    monkeypatch.setattr(settings, "dify_suggest_published", True)
    monkeypatch.setattr(settings, "dify_suggest_evaluated", True)


def _unconfigure_suggest(monkeypatch):
    monkeypatch.setattr(settings, "dify_base_url", "")
    monkeypatch.setattr(settings, "dify_suggest_api_key", "")
    monkeypatch.setattr(settings, "dify_suggest_version", "")
    monkeypatch.setattr(settings, "dify_suggest_published", False)
    monkeypatch.setattr(settings, "dify_suggest_evaluated", False)


def test_ai_settings_is_env_only_and_never_returns_key(monkeypatch):
    """场景：已配置 suggest；预期只读状态含就绪度/映射，响应不含 Key。"""
    _configure_suggest(monkeypatch, key="super-secret-key")
    # 本地 .env 可能已配置 compare；显式置空，让“未配置”分支断言可复现。
    for name, value in (("dify_compare_api_key", ""), ("dify_compare_version", ""), ("dify_compare_published", False), ("dify_compare_evaluated", False)):
        monkeypatch.setattr(settings, name, value)
    response = client.get("/api/settings/ai")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["provider"] == "dify"
    assert body["source"] == "env" and body["env_only"] is True
    assert body["base_url_host"] == "dify.example.com"
    assert body["workflow_mapping"]["suggest"] == "suggest_v1"
    assert body["workflow_mapping"]["audit"] == "fact_audit_v1"
    assert body["workflow_mapping"]["compare"] == "compare_v1"
    assert body["suggest"] == {"configured": True, "published": True, "evaluated": True, "version": "suggest-2026-10"}
    # compare 未配置时也必须给出完整的就绪度字段。
    assert body["compare"] == {"configured": False, "published": False, "evaluated": False, "version": ""}
    assert "super-secret-key" not in response.text
    assert "api_key" not in response.text.lower()


def test_ai_test_rejects_unknown_workflow(monkeypatch):
    """场景：workflow 不在登记映射；预期 400 ai_workflow_unavailable。"""
    monkeypatch.setattr(settings, "auth_disabled", True)
    response = client.post("/api/settings/ai/test", json={"workflow": "unknown_v9"})
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "ai_workflow_unavailable"


def test_ai_test_returns_ai_disabled_when_env_missing(monkeypatch):
    """场景：workflow 已登记但 env 未配置；预期 400 ai_disabled，不发网络请求。"""
    monkeypatch.setattr(settings, "auth_disabled", True)
    _unconfigure_suggest(monkeypatch)
    response = client.post("/api/settings/ai/test", json={"workflow": "suggest"})
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "ai_disabled"


def test_ai_test_success_uses_registered_workflow_id(monkeypatch):
    """场景：配置齐全且 ping 成功；预期 200 并回显规范 workflow id。"""
    monkeypatch.setattr(settings, "auth_disabled", True)
    _configure_suggest(monkeypatch)
    monkeypatch.setattr(DifyClient, "ping", lambda self, workflow: {"workflow": workflow})
    response = client.post("/api/settings/ai/test", json={"workflow": "suggest"})
    assert response.status_code == 200, response.text
    assert response.json() == {"workflow": "suggest_v1", "status": "ok"}


def test_ai_test_maps_connection_failure_to_502(monkeypatch):
    """场景：ping 抛连接失败；预期 502 ai_connection_failed，不泄露原始异常。"""
    monkeypatch.setattr(settings, "auth_disabled", True)
    _configure_suggest(monkeypatch)

    def _boom(self, workflow):
        raise DifyError("ai_connection_failed")

    monkeypatch.setattr(DifyClient, "ping", _boom)
    response = client.post("/api/settings/ai/test", json={"workflow": "suggest"})
    assert response.status_code == 502
    assert response.json()["detail"]["code"] == "ai_connection_failed"


class _FakeResponse:
    """最小 urlopen 响应替身，避免测试触发真实网络。"""

    status = 200

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return b'{"parameters": {}}'


def test_ping_requests_parameters_without_payload(monkeypatch):
    """场景：ping 已配置 workflow；预期只 GET /parameters，带 Bearer 鉴权。"""
    _configure_suggest(monkeypatch)
    seen = {}

    def _fake_urlopen(request, timeout=None):
        seen["url"] = request.full_url
        seen["auth"] = request.get_header("Authorization")
        return _FakeResponse()

    monkeypatch.setattr(dify_module, "urlopen", _fake_urlopen)
    assert DifyClient().ping("suggest") == {"workflow": "suggest_v1"}
    assert seen["url"].endswith("/parameters?user=career-studio")
    assert seen["auth"] == "Bearer test-key-not-real"


def test_ping_maps_network_error_to_connection_failed(monkeypatch):
    """场景：Dify 不可达；预期 ai_connection_failed，而不是原始 URLError。"""
    _configure_suggest(monkeypatch)

    def _fake_urlopen(request, timeout=None):
        raise URLError("boom")

    monkeypatch.setattr(dify_module, "urlopen", _fake_urlopen)
    with pytest.raises(DifyError) as caught:
        DifyClient().ping("suggest")
    assert caught.value.code == "ai_connection_failed"
