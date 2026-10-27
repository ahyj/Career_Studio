"""OCR 校正文本 → 结构化简历草稿（docs/05 §3.1「校正后可结构化」）。

覆盖：正常文本生成 draft+items、空文本 400、解析为空不落半成品、
不创建/不修改 confirmed、owner 隔离。不调用 Dify/网络。
"""
from uuid import uuid4

from fastapi.testclient import TestClient

from app.db.session import SessionLocal
from app.main import app
from app.models import File, Resume

client = TestClient(app)
PDF = b"%PDF-1.4\n% minimal test pdf\n"

OCR_TEXT = """张三
后端工程师
电话：13800138000
邮箱：zhangsan@example.com
现居：上海

个人简介
五年后端开发经验，熟悉 Python 与 FastAPI。

工作经历
示例科技  高级后端工程师  2021.03-至今
- 重构订单系统，延迟下降 70%
- 主导分库分表方案

第二家公司  后端开发  2018.07-2021.02
- 负责支付网关

项目经历
任务平台  2023.01-2023.10
- 设计任务租约与重试
技术栈：Python、FastAPI、PostgreSQL

教育经历
示例大学  计算机科学与技术  本科  2014.09-2018.06

技能
Python、FastAPI、SQL、Docker
"""


def _upload_pdf(name: str = "ocr.pdf") -> str:
    response = client.post("/api/files", content=PDF, headers={"x-filename": name})
    assert response.status_code == 200, response.text
    return response.json()["id"]


def _confirmed_resume() -> tuple[str, dict]:
    """建一份已确认简历并返回 (id, 详情快照)，用于验证草稿生成不会改动它。"""
    resume = client.post("/api/resumes", json={"title": "已确认简历"}).json()
    version = resume["versions"][0]
    saved = client.put(
        f"/api/resume-versions/{version['id']}/items",
        json={"revision": version["revision"], "items": [{"item_type": "basics", "data": {"name": "原有姓名"}, "position": 0}]},
    )
    assert saved.status_code == 200, saved.text
    assert client.post(f"/api/resume-versions/{version['id']}/confirm").status_code == 200
    return resume["id"], client.get(f"/api/resumes/{resume['id']}").json()


def test_ocr_text_generates_draft_with_structured_items():
    """场景：OCR 校正文本含全部章节；预期生成 draft 条目，且不动已确认版本。"""
    confirmed_id, confirmed_before = _confirmed_resume()
    fid = _upload_pdf()
    saved = client.put(f"/api/files/{fid}/text", json={"text": OCR_TEXT})
    assert saved.status_code == 200, saved.text

    response = client.post(f"/api/files/{fid}/resume-draft")
    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) == {"resume_id", "version_id", "item_count", "warnings"}
    assert body["item_count"] == 7
    assert isinstance(body["warnings"], list) and body["warnings"]

    detail = client.get(f"/api/resumes/{body['resume_id']}").json()
    version = next(item for item in detail["versions"] if item["id"] == body["version_id"])
    assert version["status"] == "draft"
    assert [item["item_type"] for item in version["items"]] == [
        "basics", "summary", "experience", "experience", "project", "education", "skills",
    ]
    assert version["items"][0]["data"]["name"] == "张三"
    assert version["items"][2]["data"]["company"] == "示例科技"
    assert version["items"][2]["data"]["period"] == "2021.03-至今"
    assert version["items"][4]["data"]["tech"] == ["Python", "FastAPI", "PostgreSQL"]
    assert version["items"][6]["data"]["skills"] == ["Python", "FastAPI", "SQL", "Docker"]
    # 草稿不自动确认；已确认版本内容原样保留。
    assert all(item["status"] != "confirmed" for item in detail["versions"])
    assert client.get(f"/api/resumes/{confirmed_id}").json() == confirmed_before


def test_empty_text_returns_400_and_creates_no_resume():
    """场景：文件没有任何提取文本；预期 400，且不创建简历行。"""
    with SessionLocal() as session:
        file_row = File(
            owner_id="local-owner",
            storage_key=uuid4().hex,
            filename="empty.pdf",
            mime_type="application/pdf",
            size=1,
            sha256="0" * 64,
        )
        session.add(file_row)
        session.commit()
        fid = file_row.id
        before = session.query(Resume).count()

    response = client.post(f"/api/files/{fid}/resume-draft")
    assert response.status_code == 400, response.text
    assert response.json()["detail"]["code"] == "resume_text_empty"
    with SessionLocal() as session:
        assert session.query(Resume).count() == before


def test_unstructured_text_returns_400_without_partial_resume():
    """场景：文本非空但解析不出任何条目；预期 400 resume_structure_empty，不落半成品。"""
    fid = _upload_pdf("unstructured.pdf")
    assert client.put(f"/api/files/{fid}/text", json={"text": "!!! ??? 12345"}).status_code == 200
    with SessionLocal() as session:
        before = session.query(Resume).count()

    response = client.post(f"/api/files/{fid}/resume-draft")
    assert response.status_code == 400, response.text
    assert response.json()["detail"]["code"] == "resume_structure_empty"
    with SessionLocal() as session:
        assert session.query(Resume).count() == before


def test_resume_draft_is_owner_scoped():
    """场景：文件属于另一个 owner；预期 404 file_not_found，不泄露存在性。"""
    with SessionLocal() as session:
        file_row = File(
            owner_id="other-owner",
            storage_key=uuid4().hex,
            filename="foreign.pdf",
            mime_type="application/pdf",
            size=1,
            sha256="0" * 64,
        )
        session.add(file_row)
        session.commit()
        fid = file_row.id

    response = client.post(f"/api/files/{fid}/resume-draft")
    assert response.status_code == 404, response.text
    assert response.json()["detail"]["code"] == "file_not_found"


def test_parse_consecutive_dated_experience_headers():
    """场景：两条经历都只有「公司 职位 时间」一行；预期拆成两条而不是并成一条。"""
    from app.services.resume_extract import parse_resume_text

    items, _warnings = parse_resume_text(
        "工作经历\n甲公司  后端开发  2021.03-2023.01\n乙公司  前端开发  2019.07-2021.02\n"
    )
    experience = [data for item_type, data in items if item_type == "experience"]
    assert [entry["company"] for entry in experience] == ["甲公司", "乙公司"]
