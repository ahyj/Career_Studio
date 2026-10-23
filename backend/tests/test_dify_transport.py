"""Dify 传输层适配测试：数组/字符串到 Start json_object 的包装，以及 reason 输出解析。"""
from app.integrations.dify import DifyClient, decode_result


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
