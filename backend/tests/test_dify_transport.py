"""Dify 传输层适配测试：数组/字符串到 Start json_object 的包装，以及 reason 输出解析。"""
from app.core.config import settings
from app.integrations.dify import DifyClient, MockDifyClient, decode_result, workflow_config
from app.schemas.dify_content import CoverAIOut, InterviewAIOut, ProfileAIOut


def test_suggest_items_are_wrapped_for_json_object_start():
    adapted = DifyClient._adapt_inputs("suggest_v1", {
        "snapshot": {"resume_version_id": "v1"},
        "items": [{"id": "i1"}, {"id": "i2"}],
        "job": None,
        "match_id": None,
        "instruction": "只生成候选",
    })
    assert adapted["items"] == {"items": [{"id": "i1"}, {"id": "i2"}]}
    assert "job" not in adapted and "match_id" not in adapted
    assert adapted["instruction"] == "只生成候选"


def test_audit_source_and_instruction_are_wrapped_for_json_object_start():
    adapted = DifyClient._adapt_inputs("fact_audit_v1", {
        "snapshot": {"resume_version_id": "v1"},
        "suggestion": {"item_id": "i1"},
        "source": [{"id": "i1"}],
        "instruction": "独立检查",
    })
    assert adapted["source"] == {"items": [{"id": "i1"}]}
    assert adapted["instruction"] == {"text": "独立检查"}
    assert adapted["snapshot"] == {"resume_version_id": "v1"}


def test_jd_extract_inputs_are_not_rewritten():
    inputs = {"jd_text": "Python", "job_version_id": "j1", "schema_version": "v1", "instruction": "抽取"}
    assert DifyClient._adapt_inputs("jd_extract_v1", inputs) == inputs


def test_decode_result_strips_reasoning_and_code_fence():
    raw = '<think>内部推理</think>\n```json\n{"requirements": [], "ambiguities": [], "warnings": []}\n```'
    assert decode_result(raw) == {"requirements": [], "ambiguities": [], "warnings": []}
    assert decode_result('{"status":"passed","violations":[]}') == {"status": "passed", "violations": []}


def test_cover_inputs_wrap_arrays_and_keep_instruction_as_paragraph():
    """A10 Start：resume/job 数组包成对象；instruction 是 paragraph，保持字符串。"""
    adapted = DifyClient._adapt_inputs("cover_v1", {
        "resume": [{"id": "i1"}],
        "job": [{"id": "r1"}],
        "instruction": "只写事实",
    })
    assert adapted["resume"] == {"items": [{"id": "i1"}]}
    assert adapted["job"] == {"items": [{"id": "r1"}]}
    assert adapted["instruction"] == "只写事实"


def test_interview_inputs_wrap_resume_and_job():
    """A9 Start：resume/job 数组包成对象，已传对象时保持原样。"""
    adapted = DifyClient._adapt_inputs("interview_v1", {
        "resume": {"version_id": "v1", "items": []},
        "job": [{"id": "r1"}],
    })
    assert adapted["resume"] == {"version_id": "v1", "items": []}
    assert adapted["job"] == {"items": [{"id": "r1"}]}


def test_profile_inputs_wrap_match_and_keep_instruction_as_paragraph():
    """A4 Start：match 数组包成对象；instruction 是 paragraph，保持字符串。"""
    adapted = DifyClient._adapt_inputs("profile_v1", {
        "match": [{"requirement_id": "req1"}],
        "instruction": "只针对缺口提问",
    })
    assert adapted["match"] == {"items": [{"requirement_id": "req1"}]}
    assert adapted["instruction"] == "只针对缺口提问"


def test_workflow_config_accepts_logical_name_and_workflow_id(monkeypatch):
    """cover/interview/profile 的逻辑名与 workflow id 指向同一份配置。"""
    monkeypatch.setattr(settings, "dify_cover_api_key", "cover-key")
    monkeypatch.setattr(settings, "dify_cover_version", "cover-2026-10")
    monkeypatch.setattr(settings, "dify_cover_published", True)
    monkeypatch.setattr(settings, "dify_cover_evaluated", True)
    assert workflow_config("cover") == workflow_config("cover_v1")
    assert workflow_config("cover") == ("cover-key", "cover-2026-10", True, True)


def test_mock_content_workflows_satisfy_strict_schemas():
    """Mock 三个内容工作流的输出必须能过严格 Schema，供服务层复用。"""
    mock = MockDifyClient()
    cover = CoverAIOut.model_validate(mock.run("cover_v1", {
        "resume": {"items": [{"id": "i1", "type": "skill", "data": {}}]},
        "job": {"requirements": [{"id": "r1", "text": "Python"}]},
    }))
    assert cover.paragraphs[0].source_item_ids == ["i1"]
    interview = InterviewAIOut.model_validate(mock.run("interview_v1", {
        "resume": {"items": [{"id": "i1", "type": "skill", "data": {}}]},
        "job": {"requirements": [{"id": "r1", "text": "Python"}]},
    }))
    assert interview.questions[0].evidence_ids == ["i1"]
    profile = ProfileAIOut.model_validate(mock.run("profile_v1", {
        "match": {"items": [{"requirement_id": "req1", "requirement_text": "Kubernetes", "status": "missing_evidence"}]},
    }))
    assert profile.questions[0].requirement_id == "req1"
    # 裸数组形态同样可用：调用方未包装时 Mock 也不应崩。
    raw = CoverAIOut.model_validate(mock.run("cover_v1", {
        "resume": [{"id": "i2", "type": "skill", "data": {}}],
        "job": [{"id": "r2", "text": "SQL"}],
    }))
    assert raw.paragraphs[0].source_item_ids == ["i2"]
