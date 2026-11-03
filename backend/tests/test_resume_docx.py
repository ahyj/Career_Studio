"""DOCX 导出端点的契约测试：确认闸门、模板校验、归属、内容与版式顺序。

DOCX 是纯 python-docx 生成，不依赖浏览器，所以这些用例在任何平台都能跑；
用例只用匿名样例数据，不写真实简历/联系方式。
"""
from io import BytesIO

from docx import Document as DocxDocument
from docx.shared import Mm
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)

DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
CLASSIC_V2_VERSION_ID = "00000000-0000-4000-8000-000000000021"
# 1x1 PNG；只为验证“照片能解码并嵌入”，不是真实照片。
PHOTO_DATA_URL = (
    "data:image/png;base64,"
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


def _confirmed_version(title: str = "DOCX 导出", with_photo: bool = True) -> dict:
    """造一个含完整模块 + layout 的 confirmed 版本，供内容断言复用。"""
    resume = client.post("/api/resumes", json={"title": title}).json()
    version = resume["versions"][0]
    basics = {"name": "张明", "title": "后端工程师", "city": "上海", "email": "z@example.com"}
    if with_photo:
        basics["photo"] = PHOTO_DATA_URL
        basics["photo_shape"] = "round"
    items = [
        {"item_type": "basics", "data": basics, "position": 0},
        {"item_type": "summary", "data": {"text": "五年的后端开发经验。"}, "position": 1},
        {
            "item_type": "experience",
            "data": {"company": "示例科技", "role": "高级后端", "period": "2021-至今", "bullets": ["重构订单系统", "降低延迟"]},
            "position": 2,
        },
        {"item_type": "project", "data": {"name": "任务平台", "period": "2023", "tech": ["FastAPI"], "text": "设计任务租约"}, "position": 3},
        {"item_type": "education", "data": {"school": "示例大学", "degree": "本科", "major": "计算机", "period": "2015-2019"}, "position": 4},
        {"item_type": "skills", "data": {"skills": ["Python", "FastAPI"]}, "position": 5},
        {"item_type": "honor", "data": {"title": "优秀员工", "description": "年度评选", "period": "2023"}, "position": 6},
        # 技能放最前，验证 DOCX 真的按 layout.section_order 排序，而不是写死顺序。
        {"item_type": "layout", "data": {"section_order": ["skills", "summary", "experience", "projects", "education", "honors"]}, "position": 7},
    ]
    saved = client.put(f"/api/resume-versions/{version['id']}/items", json={"revision": version["revision"], "items": items})
    assert saved.status_code == 200, saved.text
    confirmed = client.post(f"/api/resume-versions/{version['id']}/confirm")
    assert confirmed.status_code == 200, confirmed.text
    return confirmed.json()


def _paragraph_texts(content: bytes) -> list[str]:
    document = DocxDocument(BytesIO(content))
    return [paragraph.text for paragraph in document.paragraphs]


def test_docx_export_returns_attachment_with_layout_order():
    """场景：confirmed 版本导出 DOCX；预期附件头、A4/16mm、模块按用户排序。"""
    version = _confirmed_version()
    response = client.get(f"/api/resume-versions/{version['id']}/docx", params={"template_version_id": CLASSIC_V2_VERSION_ID})

    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith(DOCX_MIME)
    # DOCX 是 ZIP 容器，PK 头能证明拿到的是真文件而不是错误 JSON。
    assert response.content.startswith(b"PK")
    disposition = response.headers["content-disposition"]
    assert "attachment" in disposition
    # 中文标题按 RFC 5987 编码，ASCII fallback 同时存在。
    assert "filename*=UTF-8''resume-" in disposition
    assert "filename=\"resume.docx\"" in disposition

    document = DocxDocument(BytesIO(response.content))
    section = document.sections[0]
    # Word 用 twip 存长度，python-docx 读回时与 Mm() 有半个 twip 级误差（约几百 EMU），
    # 所以按容差比较，而不是要求位级相等。
    assert abs(section.page_width - Mm(210)) < 1000
    assert abs(section.page_height - Mm(297)) < 1000
    assert abs(section.top_margin - Mm(16)) < 1000
    assert abs(section.left_margin - Mm(16)) < 1000

    texts = _paragraph_texts(response.content)
    assert texts[0] == "张明"
    assert "后端工程师" in texts
    # 模块小标题按 section_order：技能在简介之前，荣誉在最后。
    assert texts.index("专业技能") < texts.index("个人简介")
    assert texts.index("个人简介") < texts.index("工作经历")
    assert texts.index("教育经历") < texts.index("荣誉证书")
    for content in ("五年", "示例科技", "重构订单系统", "任务平台", "示例大学", "Python", "优秀员工", "年度评选"):
        assert any(content in text for text in texts), content


def test_docx_uses_yahei_and_embeds_photo():
    """场景：带照片的版本导出；预期照片嵌入一次、正文字体为微软雅黑。"""
    version = _confirmed_version("DOCX 照片")
    response = client.get(f"/api/resume-versions/{version['id']}/docx")
    assert response.status_code == 200, response.text

    document = DocxDocument(BytesIO(response.content))
    assert len(document.inline_shapes) == 1
    assert document.styles["Normal"].font.name == "微软雅黑"


def test_docx_without_photo_has_no_image():
    """场景：无照片版本；预期不插入任何图片。"""
    version = _confirmed_version("DOCX 无照片", with_photo=False)
    response = client.get(f"/api/resume-versions/{version['id']}/docx")
    assert response.status_code == 200, response.text
    assert len(DocxDocument(BytesIO(response.content)).inline_shapes) == 0


def test_docx_rejects_draft():
    """场景：draft 版本；预期 400 confirmed_version_required，不导出未确认内容。"""
    resume = client.post("/api/resumes", json={"title": "草稿导出"}).json()
    version = resume["versions"][0]
    client.put(
        f"/api/resume-versions/{version['id']}/items",
        json={"revision": version["revision"], "items": [{"item_type": "basics", "data": {"name": "草稿"}}]},
    )
    response = client.get(f"/api/resume-versions/{version['id']}/docx")
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "confirmed_version_required"


def test_docx_rejects_unknown_template():
    """场景：template_version_id 不存在；预期 400 template_not_found。"""
    version = _confirmed_version("DOCX 模板")
    response = client.get(f"/api/resume-versions/{version['id']}/docx", params={"template_version_id": "not-a-template"})
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "template_not_found"


def test_docx_rejects_deleted_resume():
    """场景：父简历进回收站后导出；预期 404，不泄露存在性。"""
    version = _confirmed_version("DOCX 回收站")
    resumes = client.get("/api/resumes").json()
    resume_id = next(row["id"] for row in resumes if row["title"] == "DOCX 回收站")
    assert client.delete(f"/api/resumes/{resume_id}").status_code == 200
    assert client.get(f"/api/resume-versions/{version['id']}/docx").status_code == 404
