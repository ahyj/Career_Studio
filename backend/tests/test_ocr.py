"""V1.1 OCR：仅 PDF 入队、OCR 服务 warnings、校正保存。"""
from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.main import app
from app.services import ocr as ocr_service

client = TestClient(app)
PDF = b"%PDF-1.4\n% minimal test pdf\n"
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 64


def test_pdf_upload_creates_ocr_task_and_ocr_endpoint():
    uploaded = client.post("/api/files", content=PDF, headers={"x-filename": "scan.pdf"})
    assert uploaded.status_code == 200, uploaded.text
    fid = uploaded.json()["id"]
    started = client.post(f"/api/files/{fid}/ocr")
    assert started.status_code == 200, started.text
    assert started.json()["kind"] == "ocr"
    tasks = client.get("/api/tasks?limit=20").json()
    assert any(task["kind"] == "ocr" and task["status"] == "queued" for task in tasks)


def test_image_upload_is_rejected_pdf_only():
    uploaded = client.post("/api/files", content=PNG, headers={"x-filename": "scan.png"})
    assert uploaded.status_code == 400


def test_ocr_service_collects_low_confidence(monkeypatch, tmp_path):
    image = tmp_path / "sample.png"
    image.write_bytes(b"\x89PNG\r\n\x1a\n")
    fake = SimpleNamespace(txts=("正常文本", "低置信"), scores=(0.99, 0.3))
    monkeypatch.setattr(ocr_service, "_get_engine", lambda: lambda _path: fake)
    text, warnings, pages = ocr_service.ocr_file(image, "sample.png")
    assert text == "正常文本\n低置信" and pages == 1
    assert warnings == [{"text": "低置信", "score": 0.3, "reason": "low_confidence"}]


def test_ocr_pattern_warnings_catch_high_confidence_typos(monkeypatch, tmp_path):
    image = tmp_path / "sample.png"
    image.write_bytes(b"\x89PNG\r\n\x1a\n")
    fake = SimpleNamespace(
        txts=("163.c0m", "_", "男|24岁1801111222218011112222@163.c0m"),
        scores=(0.99, 0.7, 0.98),
    )
    monkeypatch.setattr(ocr_service, "_get_engine", lambda: lambda _path: fake)
    _text, warnings, _pages = ocr_service.ocr_file(image, "sample.png")
    reasons = {item["reason"] for item in warnings}
    assert "email_typo" in reasons
    assert "low_confidence" in reasons or "noise" in reasons


def test_ocr_rejects_unsupported_type():
    uploaded = client.post("/api/files", content=b"# markdown", headers={"x-filename": "a.md"})
    assert uploaded.status_code == 200
    assert client.post(f"/api/files/{uploaded.json()['id']}/ocr").status_code == 400


def test_corrected_ocr_text_is_persisted_as_new_row():
    uploaded = client.post("/api/files", content=PDF, headers={"x-filename": "correct.pdf"})
    fid = uploaded.json()["id"]
    saved = client.put(f"/api/files/{fid}/text", json={"text": "张三\nPython"})
    assert saved.status_code == 200, saved.text
    assert saved.json()["kind"] == "ocr"
    read = client.get(f"/api/files/{fid}/text?kind=ocr")
    assert read.status_code == 200 and read.json()["text"] == "张三\nPython"
