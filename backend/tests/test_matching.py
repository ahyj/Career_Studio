"""匹配引擎中文概念匹配回归测试。

覆盖 P1-5c 收口项、P1-5d 假阴性修复与 P1-5e 空格否定修复：限定词前缀/尾缀剥离、
CJK 连词切分、partial 泛化黑名单、最小否定判定（非空白窗口 + 正向词排除）、
ASCII 尾部标点、RULE_VERSION=match_v2 以及 docs/02 §7.5 的 hard_status 回退。
全部走公开 API，沿用 conftest 的临时 SQLite 库，不接触开发库。
"""
import pytest
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def _confirmed_resume(title: str, items: list[dict]) -> tuple[dict, list[dict]]:
    """创建简历、保存条目并确认，返回版本与带 id 的条目，供证据定位断言使用。"""
    resume = client.post("/api/resumes", json={"title": title}).json()
    version = resume["versions"][0]
    saved = client.put(
        f"/api/resume-versions/{version['id']}/items",
        json={"revision": version["revision"], "items": items},
    )
    assert saved.status_code == 200
    assert client.post(f"/api/resume-versions/{version['id']}/confirm").status_code == 200
    return version, saved.json()["items"]


def _confirmed_job(title: str, requirements: list[dict]) -> dict:
    """创建岗位、写入要求并确认，保证匹配输入是用户审核过的版本。"""
    job = client.post("/api/jobs", json={"title": title, "jd_text": "JD"}).json()
    version = job["versions"][0]
    written = client.put(f"/api/job-versions/{version['id']}/requirements", json={"requirements": requirements})
    assert written.status_code == 200
    assert client.post(f"/api/job-versions/{version['id']}/confirm").status_code == 200
    return version


def _match(resume_version: dict, job_version: dict) -> dict:
    """调用匹配 API 并断言成功，返回报告。"""
    response = client.post(
        "/api/matches",
        json={"resume_version_id": resume_version["id"], "job_version_id": job_version["id"]},
    )
    assert response.status_code == 200
    return response.json()


def test_two_char_requirement_does_not_substring_match_longer_word():
    """场景：要求“数据”，简历写“数据库”；预期不得 matched，required 时 hard=failed。"""
    resume_version, _ = _confirmed_resume(
        "两字假命中",
        [{"item_type": "project", "data": {"text": "数据库"}, "position": 0}],
    )
    job_version = _confirmed_job(
        "两字假命中岗",
        [{"category": "skill", "text": "数据", "weight": 2, "required": True, "position": 0}],
    )

    report = _match(resume_version, job_version)
    item = report["items"][0]
    assert item["status"] == "missing_evidence"
    assert item["score"] == 0.0
    assert item["evidence"] == []
    assert report["hard_status"] == "failed"
    # missing_evidence 仍是已评估项，进 weighted_coverage 分母，但没有证据。
    assert report["weighted_coverage"] == 1.0
    assert report["evidence_coverage"] == 0.0


def test_two_char_requirement_matches_exact_cjk_fragment():
    """场景：要求“数据”，简历条目就是“数据”；预期按精确相等 matched。"""
    resume_version, _ = _confirmed_resume(
        "两字精确",
        [{"item_type": "project", "data": {"text": "数据"}, "position": 0}],
    )
    job_version = _confirmed_job(
        "两字精确岗",
        [{"category": "skill", "text": "数据", "weight": 1, "required": True, "position": 0}],
    )

    report = _match(resume_version, job_version)
    assert report["items"][0]["status"] == "matched"
    assert report["items"][0]["score"] == 1.0


def test_education_with_qualifier_matches_exact_level():
    """场景：要求“本科及以上”，简历写“本科”；预期去限定词后 matched。"""
    resume_version, items = _confirmed_resume(
        "学历命中",
        [{"item_type": "education", "data": {"degree": "本科"}, "position": 0}],
    )
    job_version = _confirmed_job(
        "学历岗",
        [{"category": "education", "text": "本科及以上", "weight": 1, "required": True, "position": 0}],
    )

    report = _match(resume_version, job_version)
    item = report["items"][0]
    assert item["status"] == "matched"
    assert item["score"] == 1.0
    assert item["evidence"][0]["item_id"] == items[0]["id"]


def test_requirement_with_qualifier_and_verb_matches_noun_concept():
    """场景：要求“具备良好的沟通能力”，简历写“沟通能力”；预期去限定词后 matched。"""
    resume_version, items = _confirmed_resume(
        "沟通能力",
        [{"item_type": "project", "data": {"text": "沟通能力"}, "position": 0}],
    )
    job_version = _confirmed_job(
        "沟通岗",
        [{"category": "skill", "text": "具备良好的沟通能力", "weight": 2, "required": True, "position": 0}],
    )

    report = _match(resume_version, job_version)
    item = report["items"][0]
    assert item["status"] == "matched"
    assert item["score"] == 1.0
    # 证据必须能定位回具体简历条目。
    assert item["evidence"][0]["item_id"] == items[0]["id"]
    assert item["evidence"][0]["snippet"] == "{'text': '沟通能力'}"


def test_verb_prefixed_python_matches_usage_sentence():
    """场景：要求“熟悉Python”，简历写“使用Python”；预期去动词前缀后 matched。"""
    resume_version, _ = _confirmed_resume(
        "Python 使用",
        [{"item_type": "project", "data": {"text": "使用Python 构建任务系统"}, "position": 0}],
    )
    job_version = _confirmed_job(
        "Python 岗",
        [{"category": "skill", "text": "熟悉Python", "weight": 1, "required": True, "position": 0}],
    )

    report = _match(resume_version, job_version)
    assert report["items"][0]["status"] == "matched"
    assert report["items"][0]["score"] == 1.0


def test_generic_two_char_shared_suffix_is_missing_not_partial():
    """场景：要求“沟通能力”，简历只写“学习能力”；共享的 2 字“能力”是泛化词。

    预期不算 partial，判 missing_evidence 0；required 时 hard=failed。
    """
    resume_version, _ = _confirmed_resume(
        "学习能力",
        [{"item_type": "project", "data": {"text": "学习能力"}, "position": 0}],
    )
    job_version = _confirmed_job(
        "能力岗",
        [{"category": "skill", "text": "沟通能力", "weight": 2, "required": True, "position": 0}],
    )

    report = _match(resume_version, job_version)
    item = report["items"][0]
    assert item["status"] == "missing_evidence"
    assert item["score"] == 0.0
    assert report["hard_status"] == "failed"
    assert report["weighted_coverage"] == 1.0
    assert report["evidence_coverage"] == 0.0


def test_fullwidth_python_is_normalized_and_matches():
    """场景：要求全角“Ｐｙｔｈｏｎ”，简历写“Python”；预期 NFKC 归一化后 matched。"""
    resume_version, _ = _confirmed_resume(
        "全角",
        [{"item_type": "project", "data": {"text": "Python 服务"}, "position": 0}],
    )
    job_version = _confirmed_job(
        "全角岗",
        [{"category": "skill", "text": "Ｐｙｔｈｏｎ", "weight": 1, "required": True, "position": 0}],
    )

    report = _match(resume_version, job_version)
    assert report["items"][0]["status"] == "matched"
    assert report["items"][0]["score"] == 1.0


def test_single_chinese_character_requirement_is_unknown_not_zero():
    """场景：要求只有单字“力”；预期单字不参与概念匹配，判 unknown、分数 None。"""
    resume_version, _ = _confirmed_resume(
        "单字",
        [{"item_type": "project", "data": {"text": "学习能力"}, "position": 0}],
    )
    job_version = _confirmed_job(
        "单字岗",
        [{"category": "skill", "text": "力", "weight": 1, "required": True, "position": 0}],
    )

    report = _match(resume_version, job_version)
    item = report["items"][0]
    assert item["status"] == "unknown"
    assert item["score"] is None
    assert report["hard_status"] == "unknown"
    assert report["overall_score"] is None


def test_punctuation_only_requirement_is_unknown_not_zero():
    """场景：要求文本只有标点“---”；预期没有可比对概念，判 unknown、分数 None。"""
    resume_version, _ = _confirmed_resume(
        "标点",
        [{"item_type": "project", "data": {"text": "Python"}, "position": 0}],
    )
    job_version = _confirmed_job(
        "标点岗",
        [{"category": "skill", "text": "---", "weight": 1, "required": True, "position": 0}],
    )

    report = _match(resume_version, job_version)
    item = report["items"][0]
    assert item["status"] == "unknown"
    assert item["score"] is None
    assert report["hard_status"] == "unknown"


def test_english_alias_regression_keeps_scores_and_status():
    """场景：现有 JS/Python 用例；预期英文别名与分数/状态保持不变。"""
    resume_version, _ = _confirmed_resume(
        "英文回归",
        [
            {"item_type": "projects", "data": {"tech": "JavaScript"}, "position": 0},
            {"item_type": "project", "data": {"text": "使用 Python 构建任务系统"}, "position": 1},
        ],
    )
    job_version = _confirmed_job(
        "英文岗",
        [
            {"category": "skill", "text": "JS", "weight": 2, "required": True, "position": 0},
            {"category": "skill", "text": "Python", "weight": 1, "required": True, "position": 1},
        ],
    )

    report = _match(resume_version, job_version)
    assert [item["status"] for item in report["items"]] == ["matched", "matched"]
    assert [item["score"] for item in report["items"]] == [1.0, 1.0]
    assert report["overall_score"] == 1.0
    assert report["required_coverage"] == 1.0
    assert report["weighted_coverage"] == 1.0
    assert report["evidence_coverage"] == 1.0
    assert report["hard_status"] == "passed"


def test_non_education_missing_evidence_still_scores_zero():
    """场景：技能要求无任何证据；预期仍是 missing_evidence 0，不能被误判为 unknown。"""
    resume_version, _ = _confirmed_resume(
        "缺失",
        [{"item_type": "project", "data": {"text": "Python"}, "position": 0}],
    )
    job_version = _confirmed_job(
        "缺失岗",
        [{"category": "skill", "text": "Kubernetes", "weight": 1, "required": True, "position": 0}],
    )

    report = _match(resume_version, job_version)
    item = report["items"][0]
    assert item["status"] == "missing_evidence"
    assert item["score"] == 0.0
    assert report["hard_status"] == "failed"


def test_chinese_education_without_evidence_is_unknown_not_zero():
    """场景：要求“本科”，简历无教育信息；预期 unknown、分数 None，不能记 0 分。"""
    resume_version, _ = _confirmed_resume(
        "无教育",
        [{"item_type": "project", "data": {"text": "Python 服务"}, "position": 0}],
    )
    job_version = _confirmed_job(
        "学历岗",
        [{"category": "education", "text": "本科", "weight": 1, "required": True, "position": 0}],
    )

    report = _match(resume_version, job_version)
    item = report["items"][0]
    assert item["status"] == "unknown"
    assert item["score"] is None
    # 唯一要求是 unknown，不进入分母，总分必须是 None 而不是 0。
    assert report["overall_score"] is None


def test_partial_chinese_requirement_is_partial():
    """场景：要求“沟通能力”，简历只写“沟通”；预期部分命中判 partial，不是 matched。"""
    resume_version, _ = _confirmed_resume(
        "部分命中",
        [{"item_type": "project", "data": {"text": "沟通"}, "position": 0}],
    )
    job_version = _confirmed_job(
        "部分命中岗",
        [{"category": "skill", "text": "沟通能力", "weight": 1, "required": False, "position": 0}],
    )

    report = _match(resume_version, job_version)
    item = report["items"][0]
    assert item["status"] == "partial"
    assert item["score"] == 0.5


def test_repeat_match_is_deterministic_and_uses_new_rule_version():
    """场景：同一输入连续匹配两次；预期 rule_version 为 match_v2，分数/覆盖率/状态一致。"""
    resume_version, _ = _confirmed_resume(
        "确定性",
        [{"item_type": "project", "data": {"text": "具备良好的沟通能力"}, "position": 0}],
    )
    job_version = _confirmed_job(
        "确定性岗",
        [{"category": "skill", "text": "沟通能力", "weight": 1, "required": True, "position": 0}],
    )

    first = _match(resume_version, job_version)
    second = _match(resume_version, job_version)
    assert first["rule_version"] == second["rule_version"] == "match_v2"
    assert first["overall_score"] == second["overall_score"]
    assert first["weighted_coverage"] == second["weighted_coverage"]
    assert first["evidence_coverage"] == second["evidence_coverage"]
    assert first["hard_status"] == second["hard_status"] == "passed"
    assert [item["status"] for item in first["items"]] == [item["status"] for item in second["items"]]


def test_shulian_qualified_python_matches_python_usage():
    """场景：要求“熟练掌握Python”，简历写“Python 服务”；预期剥前缀后 matched。"""
    resume_version, _ = _confirmed_resume(
        "熟练掌握",
        [{"item_type": "project", "data": {"text": "Python 服务"}, "position": 0}],
    )
    job_version = _confirmed_job(
        "熟练掌握岗",
        [{"category": "skill", "text": "熟练掌握Python", "weight": 2, "required": True, "position": 0}],
    )

    report = _match(resume_version, job_version)
    assert report["items"][0]["status"] == "matched"
    assert report["items"][0]["score"] == 1.0
    assert report["hard_status"] == "passed"


def test_excellent_communication_qualifier_matches():
    """场景：要求“优秀的沟通能力”，简历写“沟通能力”；预期剥“优秀的”后 matched。"""
    resume_version, _ = _confirmed_resume(
        "优秀沟通",
        [{"item_type": "project", "data": {"text": "沟通能力"}, "position": 0}],
    )
    job_version = _confirmed_job(
        "优秀沟通岗",
        [{"category": "skill", "text": "优秀的沟通能力", "weight": 2, "required": True, "position": 0}],
    )

    report = _match(resume_version, job_version)
    assert report["items"][0]["status"] == "matched"
    assert report["items"][0]["score"] == 1.0


def test_remaining_qualifiers_are_stripped_at_concept_boundary():
    """场景：较强的/会用/具有/良好 四种限定词；预期都只剥前缀，名词概念仍能命中。"""
    resume_version, _ = _confirmed_resume(
        "其余限定词",
        [
            {"item_type": "project", "data": {"text": "沟通能力"}, "position": 0},
            {"item_type": "project", "data": {"text": "Excel"}, "position": 1},
            {"item_type": "project", "data": {"text": "团队协作能力"}, "position": 2},
        ],
    )
    job_version = _confirmed_job(
        "其余限定词岗",
        [
            {"category": "skill", "text": "具有较强的沟通能力", "weight": 1, "required": False, "position": 0},
            {"category": "skill", "text": "会用Excel", "weight": 1, "required": False, "position": 1},
            {"category": "skill", "text": "具有团队协作能力", "weight": 1, "required": False, "position": 2},
            {"category": "skill", "text": "良好沟通能力", "weight": 1, "required": False, "position": 3},
        ],
    )

    report = _match(resume_version, job_version)
    assert [item["status"] for item in report["items"]] == ["matched", "matched", "matched", "matched"]


def test_education_suffix_xueli_matches_bachelor():
    """场景：要求“本科及以上学历”，简历学历“本科”；预期剥尾缀“学历/及以上”后 matched。"""
    resume_version, _ = _confirmed_resume(
        "学历尾缀",
        [{"item_type": "education", "data": {"degree": "本科"}, "position": 0}],
    )
    job_version = _confirmed_job(
        "学历尾缀岗",
        [{"category": "education", "text": "本科及以上学历", "weight": 1, "required": True, "position": 0}],
    )

    report = _match(resume_version, job_version)
    assert report["items"][0]["status"] == "matched"
    assert report["items"][0]["score"] == 1.0


def test_conjunction_splits_requirement_into_two_concepts():
    """场景：要求“沟通能力和团队协作能力”，简历两段都有；预期切分成两个概念后 matched。"""
    resume_version, items = _confirmed_resume(
        "连词切分",
        [
            {"item_type": "project", "data": {"text": "沟通能力"}, "position": 0},
            {"item_type": "project", "data": {"text": "团队协作能力"}, "position": 1},
        ],
    )
    job_version = _confirmed_job(
        "连词岗",
        [{"category": "skill", "text": "沟通能力和团队协作能力", "weight": 2, "required": True, "position": 0}],
    )

    report = _match(resume_version, job_version)
    item = report["items"][0]
    assert item["status"] == "matched"
    assert item["score"] == 1.0
    # 两个概念各自有证据，不能只命中第一个就停。
    assert {evidence["item_id"] for evidence in item["evidence"]} == {row["id"] for row in items}


def test_generic_ability_requirement_is_missing_evidence_zero():
    """场景：要求“沟通能力”，简历只有“能力”；预期共享泛化词“能力”不算 partial，判 0。"""
    resume_version, _ = _confirmed_resume(
        "泛化能力",
        [{"item_type": "project", "data": {"text": "能力"}, "position": 0}],
    )
    job_version = _confirmed_job(
        "泛化能力岗",
        [{"category": "skill", "text": "沟通能力", "weight": 2, "required": True, "position": 0}],
    )

    report = _match(resume_version, job_version)
    item = report["items"][0]
    assert item["status"] == "missing_evidence"
    assert item["score"] == 0.0
    assert item["evidence"] == []
    assert report["hard_status"] == "failed"


def test_negated_python_not_familiar_is_not_matched():
    """场景：简历写“不熟悉Python”，要求“Python”；预期否定判定为未命中，不得 matched。"""
    resume_version, _ = _confirmed_resume(
        "否定Python",
        [{"item_type": "project", "data": {"text": "不熟悉Python"}, "position": 0}],
    )
    job_version = _confirmed_job(
        "否定Python岗",
        [{"category": "skill", "text": "Python", "weight": 2, "required": True, "position": 0}],
    )

    report = _match(resume_version, job_version)
    item = report["items"][0]
    assert item["status"] == "missing_evidence"
    assert item["score"] == 0.0
    assert report["hard_status"] == "failed"


def test_negated_communication_without_is_not_matched():
    """场景：简历写“无沟通能力”，要求“沟通能力”；预期否定判定为未命中，不得 matched。"""
    resume_version, _ = _confirmed_resume(
        "无沟通能力",
        [{"item_type": "project", "data": {"text": "无沟通能力"}, "position": 0}],
    )
    job_version = _confirmed_job(
        "无沟通能力岗",
        [{"category": "skill", "text": "沟通能力", "weight": 1, "required": False, "position": 0}],
    )

    report = _match(resume_version, job_version)
    assert report["items"][0]["status"] == "missing_evidence"
    assert report["items"][0]["score"] == 0.0


def test_negated_bachelor_not_education_is_not_matched():
    """场景：简历写“非本科”，要求“本科”；预期否定判定为未命中，按 education 规则给 unknown。"""
    resume_version, _ = _confirmed_resume(
        "非本科",
        [{"item_type": "education", "data": {"degree": "非本科"}, "position": 0}],
    )
    job_version = _confirmed_job(
        "非本科岗",
        [{"category": "education", "text": "本科", "weight": 1, "required": True, "position": 0}],
    )

    report = _match(resume_version, job_version)
    item = report["items"][0]
    assert item["status"] in {"missing_evidence", "unknown"}
    assert item["status"] != "matched"
    assert report["hard_status"] in {"failed", "unknown"}


def test_negated_poor_communication_is_not_matched():
    """场景：简历写“沟通能力较差”，要求“沟通能力”；预期后窗口“较差”判未命中。"""
    resume_version, _ = _confirmed_resume(
        "沟通较差",
        [{"item_type": "project", "data": {"text": "沟通能力较差"}, "position": 0}],
    )
    job_version = _confirmed_job(
        "沟通较差岗",
        [{"category": "skill", "text": "沟通能力", "weight": 1, "required": True, "position": 0}],
    )

    report = _match(resume_version, job_version)
    item = report["items"][0]
    assert item["status"] == "missing_evidence"
    assert item["score"] == 0.0
    assert report["hard_status"] == "failed"


def test_positive_sentence_with_good_communication_is_not_negated():
    """场景：简历写“具备良好的沟通能力”，要求“沟通能力”；预期不得误判为否定。"""
    resume_version, _ = _confirmed_resume(
        "正向沟通",
        [{"item_type": "project", "data": {"text": "具备良好的沟通能力"}, "position": 0}],
    )
    job_version = _confirmed_job(
        "正向沟通岗",
        [{"category": "skill", "text": "沟通能力", "weight": 2, "required": True, "position": 0}],
    )

    report = _match(resume_version, job_version)
    assert report["items"][0]["status"] == "matched"
    assert report["items"][0]["score"] == 1.0


def test_required_partial_hard_status_is_passed_per_docs():
    """场景：硬性要求“沟通能力”，简历只写“沟通”；预期 partial 但 hard_status=passed（§7.5）。"""
    resume_version, _ = _confirmed_resume(
        "硬性部分",
        [{"item_type": "project", "data": {"text": "沟通"}, "position": 0}],
    )
    job_version = _confirmed_job(
        "硬性部分岗",
        [{"category": "skill", "text": "沟通能力", "weight": 2, "required": True, "position": 0}],
    )

    report = _match(resume_version, job_version)
    item = report["items"][0]
    assert item["status"] == "partial"
    assert item["score"] == 0.5
    # §7.5 只把 missing_evidence 视为 failed；partial 不改 hard_status。
    assert report["hard_status"] == "passed"
    assert report["required_coverage"] == 0.0


def test_required_missing_evidence_hard_status_is_failed():
    """场景：硬性要求“Kubernetes”，简历无相关证据；预期 missing_evidence 0、hard=failed。"""
    resume_version, _ = _confirmed_resume(
        "硬性缺失",
        [{"item_type": "project", "data": {"text": "Python 服务"}, "position": 0}],
    )
    job_version = _confirmed_job(
        "硬性缺失岗",
        [{"category": "skill", "text": "Kubernetes", "weight": 2, "required": True, "position": 0}],
    )

    report = _match(resume_version, job_version)
    item = report["items"][0]
    assert item["status"] == "missing_evidence"
    assert item["score"] == 0.0
    assert report["hard_status"] == "failed"


def test_related_qualifier_is_not_globally_stripped():
    """场景：要求“相关经验”，简历只写“经验”；预期“相关”不被当限定词删掉，判 missing 0。"""
    resume_version, _ = _confirmed_resume(
        "相关经验",
        [{"item_type": "project", "data": {"text": "经验"}, "position": 0}],
    )
    job_version = _confirmed_job(
        "相关经验岗",
        [{"category": "skill", "text": "相关经验", "weight": 1, "required": False, "position": 0}],
    )

    report = _match(resume_version, job_version)
    item = report["items"][0]
    assert item["status"] == "missing_evidence"
    assert item["score"] == 0.0


def test_priority_level_word_is_not_stripped_by_boundary_rule():
    """场景：要求与简历都是“优先级”；预期限定词只做边界匹配，不把“优先”删成单字“级”。"""
    resume_version, _ = _confirmed_resume(
        "优先级",
        [{"item_type": "project", "data": {"text": "优先级"}, "position": 0}],
    )
    job_version = _confirmed_job(
        "优先级岗",
        [{"category": "skill", "text": "优先级", "weight": 1, "required": True, "position": 0}],
    )

    report = _match(resume_version, job_version)
    assert report["items"][0]["status"] == "matched"
    assert report["items"][0]["score"] == 1.0


@pytest.mark.parametrize(
    "resume_text",
    ["非常熟悉Python", "无比熟悉Python", "未来Python", "不同Python版本"],
)
def test_positive_words_with_negation_chars_are_not_negated(resume_text):
    """场景：正向词（非常/无比/未来/不同）里的否定字不是否定。

    预期要求“Python”仍 matched：P1-5d 修复的正是这类把正向证据误判成 missing 的假阴性。
    """
    resume_version, _ = _confirmed_resume(
        "正向词否定误伤",
        [{"item_type": "project", "data": {"text": resume_text}, "position": 0}],
    )
    job_version = _confirmed_job(
        "正向词岗",
        [{"category": "skill", "text": "Python", "weight": 1, "required": True, "position": 0}],
    )

    report = _match(resume_version, job_version)
    item = report["items"][0]
    assert item["status"] == "matched"
    assert item["score"] == 1.0
    assert report["hard_status"] == "passed"


@pytest.mark.parametrize(
    ("resume_text", "requirement_text"),
    [("使用Python.", "Python"), ("SQL,", "SQL"), ("JS)", "JS")],
)
def test_ascii_trailing_punctuation_is_ignored(resume_text, requirement_text):
    """场景：ASCII 词尾句点/逗号/右括号不参与比较；预期与裸词等价 matched。

    词内点（node.js）与 +/#/-（c++/c#/full-stack）仍保留，见实现里的 _ascii_token。
    """
    resume_version, _ = _confirmed_resume(
        "ASCII 尾部标点",
        [{"item_type": "project", "data": {"text": resume_text}, "position": 0}],
    )
    job_version = _confirmed_job(
        "ASCII 尾部标点岗",
        [{"category": "skill", "text": requirement_text, "weight": 1, "required": True, "position": 0}],
    )

    report = _match(resume_version, job_version)
    item = report["items"][0]
    assert item["status"] == "matched"
    assert item["score"] == 1.0
    assert report["hard_status"] == "passed"


@pytest.mark.parametrize(
    ("resume_text", "requirement_text"),
    [("Node.js 服务", "Node.js"), ("C++ 开发", "C++"), ("C# 开发", "C#"), ("full-stack 开发", "full-stack")],
)
def test_ascii_inner_punctuation_is_preserved(resume_text, requirement_text):
    """场景：词内 . + # -（node.js/c++/c#/full-stack）；预期去尾标点时不得误删词内符号。"""
    resume_version, _ = _confirmed_resume(
        "ASCII 词内符号",
        [{"item_type": "project", "data": {"text": resume_text}, "position": 0}],
    )
    job_version = _confirmed_job(
        "ASCII 词内符号岗",
        [{"category": "skill", "text": requirement_text, "weight": 1, "required": True, "position": 0}],
    )

    report = _match(resume_version, job_version)
    assert report["items"][0]["status"] == "matched"


@pytest.mark.parametrize(
    ("resume_text", "requirement_text", "category"),
    [
        ("不熟悉Python", "Python", "skill"),
        ("无沟通能力", "沟通能力", "skill"),
        ("非本科", "本科", "education"),
        ("沟通能力较差", "沟通能力", "skill"),
    ],
)
def test_true_negations_remain_not_matched(resume_text, requirement_text, category):
    """场景：真正的否定表达；正向词排除不得放宽否定判定，预期仍不得 matched。"""
    resume_version, _ = _confirmed_resume(
        "真否定回归",
        [{"item_type": "project", "data": {"text": resume_text}, "position": 0}],
    )
    job_version = _confirmed_job(
        "真否定回归岗",
        [{"category": category, "text": requirement_text, "weight": 1, "required": True, "position": 0}],
    )

    report = _match(resume_version, job_version)
    assert report["items"][0]["status"] != "matched"


def test_existing_positive_phrases_still_match():
    """场景：既有正向表述“具备良好的沟通能力”“熟练掌握Python”；预期仍 matched。"""
    resume_version, _ = _confirmed_resume(
        "正向回归",
        [
            {"item_type": "project", "data": {"text": "具备良好的沟通能力"}, "position": 0},
            {"item_type": "project", "data": {"text": "熟练掌握Python"}, "position": 1},
        ],
    )
    job_version = _confirmed_job(
        "正向回归岗",
        [
            {"category": "skill", "text": "沟通能力", "weight": 1, "required": True, "position": 0},
            {"category": "skill", "text": "Python", "weight": 1, "required": True, "position": 1},
        ],
    )

    report = _match(resume_version, job_version)
    assert [item["status"] for item in report["items"]] == ["matched", "matched"]
    assert report["hard_status"] == "passed"


@pytest.mark.parametrize(
    ("resume_text", "requirement_text"),
    [
        ("不熟悉 Python", "Python"),
        ("未使用 Python", "Python"),
        ("不 熟悉 Python", "Python"),
    ],
)
def test_spaced_negation_before_concept_is_not_matched(resume_text, requirement_text):
    """场景：否定词与概念之间夹空格（“不熟悉 Python/未使用 Python/不 熟悉 Python”）。

    预期不得 matched：P1-5e 修复的正是固定位置窗口被空格截断、只看到“悉/用”的假阳性。
    """
    resume_version, _ = _confirmed_resume(
        "空格否定",
        [{"item_type": "project", "data": {"text": resume_text}, "position": 0}],
    )
    job_version = _confirmed_job(
        "空格否定岗",
        [{"category": "skill", "text": requirement_text, "weight": 1, "required": True, "position": 0}],
    )

    report = _match(resume_version, job_version)
    item = report["items"][0]
    assert item["status"] == "missing_evidence"
    assert item["score"] == 0.0
    assert report["hard_status"] == "failed"


def test_negation_does_not_leak_across_resume_items():
    """场景：上一条简历“不熟悉C”、下一条“Python”；预期换行是条目边界，否定不得跨条传染。"""
    resume_version, _ = _confirmed_resume(
        "跨条目否定隔离",
        [
            {"item_type": "project", "data": {"text": "不熟悉C"}, "position": 0},
            {"item_type": "project", "data": {"text": "Python"}, "position": 1},
        ],
    )
    job_version = _confirmed_job(
        "跨条目否定隔离岗",
        [{"category": "skill", "text": "Python", "weight": 1, "required": True, "position": 0}],
    )

    report = _match(resume_version, job_version)
    item = report["items"][0]
    assert item["status"] == "matched"
    assert item["score"] == 1.0
    assert report["hard_status"] == "passed"


@pytest.mark.parametrize(
    ("resume_text", "requirement_text"),
    [("缺乏沟通能力", "沟通能力"), ("欠缺沟通能力", "沟通能力")],
)
def test_prefix_negation_phrases_are_not_matched(resume_text, requirement_text):
    """场景：概念前出现“缺乏/欠缺”；预期补充的前缀否定短语生效，不得 matched。"""
    resume_version, _ = _confirmed_resume(
        "前缀否定短语",
        [{"item_type": "project", "data": {"text": resume_text}, "position": 0}],
    )
    job_version = _confirmed_job(
        "前缀否定短语岗",
        [{"category": "skill", "text": requirement_text, "weight": 1, "required": True, "position": 0}],
    )

    report = _match(resume_version, job_version)
    item = report["items"][0]
    assert item["status"] == "missing_evidence"
    assert item["score"] == 0.0
    assert report["hard_status"] == "failed"


@pytest.mark.parametrize(
    ("resume_text", "requirement_text"),
    [
        ("沟通能力不足", "沟通能力"),
        ("沟通能力欠佳", "沟通能力"),
        ("沟通能力较弱", "沟通能力"),
    ],
)
def test_suffix_negation_phrases_are_not_matched(resume_text, requirement_text):
    """场景：概念后出现“不足/欠佳/较弱”；预期补充的后缀否定短语生效，不得 matched。"""
    resume_version, _ = _confirmed_resume(
        "后缀否定短语",
        [{"item_type": "project", "data": {"text": resume_text}, "position": 0}],
    )
    job_version = _confirmed_job(
        "后缀否定短语岗",
        [{"category": "skill", "text": requirement_text, "weight": 1, "required": True, "position": 0}],
    )

    report = _match(resume_version, job_version)
    item = report["items"][0]
    assert item["status"] == "missing_evidence"
    assert item["score"] == 0.0
    assert report["hard_status"] == "failed"
