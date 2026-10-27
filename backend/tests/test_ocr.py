"""V1.1 OCR：图片上传入队、OCR 服务 warnings、文件类型校验。"""
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.main import app
from app.services import ocr as ocr_service

client = TestClient(app)
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 64


def test_image_upload_creates_ocr_task_and_ocr_endpoint():
    uploaded = client.post("/api/files", content=PNG, headers={"x-filename": "scan.png"})
    assert uploaded.status_code == 200, uploaded.text
    fid = uploaded.json()["id"]
    started = client.post(f"/api/files/{fid}/ocr")
    assert started.status_code == 200, started.text
    assert started.json()["kind"] == "ocr"
    tasks = client.get("/api/tasks?limit=20").json()
    assert any(task["kind"] == "ocr" and task["status"] == "queued" for task in tasks)


def test_ocr_service_collects_low_confidence(monkeypatch, tmp_path):
    image = tmp_path / "sample.png"
    image.write_bytes(b"\x89PNG\r\n\x1a\n")
    fake = SimpleNamespace(txts=("正常文本", "低置信"), scores=(0.99, 0.3))
    monkeypatch.setattr(ocr_service, "_get_engine", lambda: lambda _path: fake)
    text, warnings, pages = ocr_service.ocr_file(image, "sample.png")
    assert text == "正常文本\n低置信" and pages == 1
    assert warnings == [{"text": "低置信", "score": 0.3}]


def test_ocr_rejects_unsupported_type():
    uploaded = client.post("/api/files", content=b"# markdown", headers={"x-filename": "a.md"})
    assert uploaded.status_code == 200
    assert client.post(f"/api/files/{uploaded.json()['id']}/ocr").status_code == 400
