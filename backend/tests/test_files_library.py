"""资料库：上传、列表与提取状态的最小回归。"""
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_list_files_empty_shape():
    response = client.get("/api/files")
    assert response.status_code == 200
    assert isinstance(response.json(), list)


def test_upload_markdown_appears_in_library_with_text_status():
    upload = client.post(
        "/api/files",
        headers={"x-filename": "notes.md", "content-type": "text/markdown"},
        content="# Facts\n- Python".encode("utf-8"),
    )
    assert upload.status_code == 200, upload.text
    file_id = upload.json()["id"]

    listed = client.get("/api/files").json()
    item = next(row for row in listed if row["id"] == file_id)
    assert item["filename"] == "notes.md"
    assert item["mime_type"] == "text/markdown"
    assert item["text_status"] == "succeeded"
    assert item["text_error"] is None
    assert "notes" not in item  # 列表不返回正文


def test_tasks_list_shows_extract_result_without_text():
    upload = client.post(
        "/api/files",
        headers={"x-filename": "tasks.md", "content-type": "text/markdown"},
        content=b"# Tasks",
    )
    assert upload.status_code == 200
    tasks = client.get("/api/tasks").json()
    assert tasks
    assert {task["kind"] for task in tasks} <= {"extract_file", "ai_run", "document_render"}
    assert all("text" not in task for task in tasks)
    assert any(task["kind"] == "extract_file" and task["status"] == "succeeded" for task in tasks)
