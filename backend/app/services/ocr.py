"""FUT-01 OCR 入库：图片/扫描 PDF → 逐页文本 + 低置信度警告。

RapidOCR 是确定性 OCR 服务，不作为“智能体”；结果存 file_texts.kind=ocr，
只给用户校正/结构化使用，不直接写简历 confirmed 内容。
"""
from __future__ import annotations

import tempfile
from pathlib import Path

# RapidOCR 首次初始化会加载本地 onnx 模型；延迟到真正 OCR 时才 import，避免应用启动变慢。
_engine = None


def _get_engine():
    global _engine
    if _engine is None:
        from rapidocr import RapidOCR
        _engine = RapidOCR()
    return _engine


def _ocr_image(path: str) -> tuple[list[str], list[dict]]:
    result = _get_engine()(path)
    texts = list(getattr(result, "txts", None) or [])
    scores = list(getattr(result, "scores", None) or [])
    warnings = []
    for text, score in zip(texts, scores):
        try:
            value = float(score)
        except (TypeError, ValueError):
            value = 0.0
        if value < 0.6:
            warnings.append({"text": text, "score": round(value, 4)})
    return texts, warnings


def ocr_file(path: Path, filename: str, max_pages: int = 50) -> tuple[str, list[dict], int]:
    """识别图片或扫描 PDF，返回 (文本, warnings, 页数)。

    PDF 用 pymupdf 逐页栅格化后交给 RapidOCR；页数上限防止超大扫描件拖垮 Worker。
    文本按页加分隔符，方便用户校正时定位；warnings 只保留低置信度行摘要。
    """
    suffix = filename.lower().rsplit(".", 1)[-1]
    if suffix in {"png", "jpg", "jpeg"}:
        texts, warnings = _ocr_image(str(path))
        text = "\n".join(texts).strip()
        if not text:
            raise ValueError("ocr_no_text")
        return text, warnings, 1

    if suffix != "pdf":
        raise ValueError("ocr_unsupported_type")
    import pymupdf

    pages: list[str] = []
    warnings: list[dict] = []
    with pymupdf.open(str(path)) as document:
        page_count = document.page_count
        if page_count > max_pages:
            raise ValueError("ocr_too_many_pages")
        for page_index, page in enumerate(document, start=1):
            pixmap = page.get_pixmap(dpi=200)
            # Windows 上 NamedTemporaryFile 打开时不允许另一句柄写同一路径；先关掉再保存。
            with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as handle:
                temp_path = handle.name
            try:
                pixmap.save(temp_path)
                texts, page_warnings = _ocr_image(temp_path)
                if texts:
                    pages.append(f"--- 第 {page_index} 页 ---\n" + "\n".join(texts))
                for warning in page_warnings:
                    warnings.append({"page": page_index, **warning})
            finally:
                Path(temp_path).unlink(missing_ok=True)
    text = "\n\n".join(pages).strip()
    if not text:
        raise ValueError("ocr_no_text")
    return text, warnings[:100], page_count
