"""AI 契约 Schema 的纯校验测试。

只验证 Pydantic 模型本身，不启动 FastAPI、不建库、不调用 Dify：
- 覆盖 docs/03 §10.2 与 §5.4/§8.7 对齐的三处改动（suggestion_type 含 none、
  AuditViolation.value 可选、SuggestionQuestion.rationale 可选）；
- 同时守住 extra="forbid"、长度上限和必填字段不被放松。
"""
import pytest
from pydantic import ValidationError

from app.schemas.ai import AuditViolation, SuggestionOut, SuggestionQuestion


def _suggestion(**overrides):
    """构造一条最小合法建议，测试只改需要验证的字段。"""
    data = {
        "item_id": "itm_12",
        "field": "bullets[0].text",
        "suggestion_type": "rewrite",
        "before_text": "负责后端开发",
        "after_text": "负责后端开发与匹配规则",
        "rationale": "对齐岗位要求中的规则关键词。",
        "evidence_ids": ["itm_12"],
        "risk_level": "low",
        "fact_adding": False,
    }
    data.update(overrides)
    return data


def test_suggestion_type_none_is_accepted():
    """场景：suggestion_type="none"（信息不足/不建议改）；预期可解析且字段保留。"""
    suggestion = SuggestionOut.model_validate(_suggestion(suggestion_type="none"))
    assert suggestion.suggestion_type == "none"


def test_unknown_suggestion_type_is_rejected():
    """场景：suggestion_type 不在 §10.2 enum 内；预期 ValidationError。"""
    with pytest.raises(ValidationError):
        SuggestionOut.model_validate(_suggestion(suggestion_type="delete"))


def test_audit_violation_accepts_optional_value():
    """场景：A6 违规带 value="40%"（§8.7 示例）；预期可解析并保留 value。"""
    violation = AuditViolation.model_validate(
        {"code": "number_not_in_source", "field": "after", "value": "40%", "message": "原文未出现 40%", "severity": "high"}
    )
    assert violation.value == "40%"


def test_audit_violation_rejects_too_long_value():
    """场景：value 超过 200 字符上限；预期 ValidationError。"""
    with pytest.raises(ValidationError):
        AuditViolation.model_validate(
            {"code": "number_not_in_source", "field": "after", "value": "x" * 201, "message": "超长", "severity": "high"}
        )


def test_audit_violation_rejects_unknown_field():
    """场景：违规对象带未定义字段；预期 extra="forbid" 拒绝。"""
    with pytest.raises(ValidationError):
        AuditViolation.model_validate(
            {"code": "number_not_in_source", "field": "after", "message": "未知字段", "severity": "high", "extra": 1}
        )


def test_suggestion_question_without_rationale_is_accepted():
    """场景：问题只带 question（§5.4 示例无 rationale）；预期可解析且 rationale 为 None。"""
    question = SuggestionQuestion.model_validate({"item_id": "itm_12", "question": "你是否带过 10 人以上团队？"})
    assert question.rationale is None


def test_suggestion_question_rejects_empty_question():
    """场景：question 为空字符串；预期仍按 min_length=1 拒绝。"""
    with pytest.raises(ValidationError):
        SuggestionQuestion.model_validate({"question": ""})


def test_suggestion_out_rejects_missing_required_field():
    """回归：缺少 risk_level 等必填字段时仍拒绝，避免本次改动放松必填约束。"""
    data = _suggestion()
    data.pop("risk_level")
    with pytest.raises(ValidationError):
        SuggestionOut.model_validate(data)
