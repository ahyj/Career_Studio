"""AI 契约 Schema 的纯校验测试。

只验证 Pydantic 模型本身，不启动 FastAPI、不建库、不调用 Dify：
- 覆盖 docs/03 §10.2 与 §5.4/§8.7 对齐的改动（suggestion_type 必填且含 none、
  AuditViolation.value 与 SuggestionQuestion.rationale 可选且空串归一化为 None）；
- 同时守住 extra="forbid"、长度上限和必填字段不被放松。
"""
import pytest
from pydantic import ValidationError

from app.schemas.ai import AuditOutput, AuditViolation, SuggestionOut, SuggestionQuestion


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


def test_suggestion_out_rejects_missing_suggestion_type():
    """场景：模型输出漏掉 suggestion_type；预期拒绝，不能默认成 rewrite 静默放行。"""
    data = _suggestion()
    data.pop("suggestion_type")
    with pytest.raises(ValidationError):
        SuggestionOut.model_validate(data)


def test_audit_violation_without_value_is_accepted():
    """场景：A6 违规不提供 value（§10.2 中 value 可选）；预期可解析且 value 为 None。"""
    violation = AuditViolation.model_validate(
        {"code": "number_not_in_source", "field": "after", "message": "原文未出现数字", "severity": "high"}
    )
    assert violation.value is None


def test_audit_violation_normalizes_empty_value_to_none():
    """场景：value 给了空串；预期归一化为 None，不因 min_length=1 抛错。"""
    violation = AuditViolation.model_validate(
        {"code": "number_not_in_source", "field": "after", "value": "", "message": "空片段", "severity": "high"}
    )
    assert violation.value is None


def test_audit_violation_normalizes_whitespace_value_to_none():
    """场景：value 为纯空白；预期等价于没有具体片段，归一化为 None。"""
    violation = AuditViolation.model_validate(
        {"code": "number_not_in_source", "field": "after", "value": "   ", "message": "空白片段", "severity": "high"}
    )
    assert violation.value is None


def test_audit_violation_keeps_non_blank_value_as_is():
    """场景：value 带首尾空格；预期原样保留，不做 strip。"""
    violation = AuditViolation.model_validate(
        {"code": "number_not_in_source", "field": "after", "value": " 40% ", "message": "片段", "severity": "high"}
    )
    assert violation.value == " 40% "


def test_audit_violation_accepts_value_at_max_length():
    """场景：value 恰为 200 字符上限；预期通过，边界不能被提前拒绝。"""
    violation = AuditViolation.model_validate(
        {"code": "number_not_in_source", "field": "after", "value": "x" * 200, "message": "边界值", "severity": "high"}
    )
    assert len(violation.value) == 200


def test_suggestion_question_normalizes_empty_rationale_to_none():
    """场景：问题显式给出 rationale=""；预期归一化为 None，不再抛错。"""
    question = SuggestionQuestion.model_validate({"question": "你是否带过 10 人以上团队？", "rationale": ""})
    assert question.rationale is None


def test_suggestion_question_normalizes_whitespace_rationale_to_none():
    """场景：rationale 为纯空白；预期等价于未提供，归一化为 None。"""
    question = SuggestionQuestion.model_validate({"question": "你是否带过 10 人以上团队？", "rationale": "   "})
    assert question.rationale is None


def test_suggestion_question_keeps_non_blank_rationale_as_is():
    """场景：rationale 带首尾空格；预期原样保留，不做 strip。"""
    question = SuggestionQuestion.model_validate({"question": "你是否带过 10 人以上团队？", "rationale": " 需要确认规模 "})
    assert question.rationale == " 需要确认规模 "


def test_suggestion_question_accepts_rationale_at_max_length():
    """场景：rationale 恰为 1000 字符上限；预期通过，边界不能被提前拒绝。"""
    question = SuggestionQuestion.model_validate({"question": "边界问题", "rationale": "x" * 1000})
    assert len(question.rationale) == 1000


def test_suggestion_question_normalizes_blank_requirement_id_to_none():
    """场景：questions 显式给出 requirement_id="" 或纯空白；预期归一化为 None。"""
    for blank in ("", "   "):
        question = SuggestionQuestion.model_validate({"question": "补充说明？", "requirement_id": blank})
        assert question.requirement_id is None


def test_suggestion_out_normalizes_blank_requirement_id_to_none():
    """场景：建议的 requirement_id="" 或纯空白；预期归一化为 None，与 value/rationale 一致。"""
    for blank in ("", "   "):
        suggestion = SuggestionOut.model_validate(_suggestion(requirement_id=blank))
        assert suggestion.requirement_id is None


def test_suggestion_out_keeps_non_blank_requirement_id():
    """场景：requirement_id 有实际值；预期原样保留，不被归一化误伤。"""
    suggestion = SuggestionOut.model_validate(_suggestion(requirement_id="req_03"))
    assert suggestion.requirement_id == "req_03"


def test_suggestion_question_rejects_too_long_rationale():
    """场景：rationale 超过 1000 字符上限；预期仍拒绝，归一化不放松长度约束。"""
    with pytest.raises(ValidationError):
        SuggestionQuestion.model_validate({"question": "你是否带过 10 人以上团队？", "rationale": "x" * 1001})


def test_suggestion_question_rejects_unknown_field():
    """场景：问题对象带未定义字段；预期 extra="forbid" 拒绝，守住文件头声明的严格 Schema。"""
    with pytest.raises(ValidationError):
        SuggestionQuestion.model_validate({"question": "你是否带过 10 人以上团队？", "extra": 1})


def test_audit_output_rejects_unknown_field():
    """场景：审计输出顶层带未定义字段；预期 extra="forbid" 拒绝。"""
    with pytest.raises(ValidationError):
        AuditOutput.model_validate({"status": "passed", "violations": [], "extra": 1})
