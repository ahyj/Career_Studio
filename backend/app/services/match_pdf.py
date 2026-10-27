"""匹配报告 PDF 导出：把现有报告投影为只读 HTML，再复用 render.html_to_pdf。

边界：不重算分数、不改 Match/MatchItem；HTML 全部转义；JS/网络禁用由
render.html_to_pdf 统一保证；PDF 直接返回字节流，不落 files/documents，
避免导出动作产生可被回收站/历史引用的中间产物。
"""
from __future__ import annotations

from html import escape

from sqlalchemy.orm import Session

from app.models import JobVersion, Match, ResumeVersion
from app.services.matching import serialize_match
from app.services.render import html_to_pdf

# 报告版式独立于简历模板：导出只读、单文件、无外部资源，保证离线可复现。
_CSS = """
@page { size: A4; }
* { box-sizing: border-box; }
body { margin: 0; color: #1f2328; font-family: "Microsoft YaHei", "SimSun", sans-serif; font-size: 10.5pt; line-height: 1.55; }
h1 { margin: 0 0 6px; font-size: 18pt; }
.meta { margin: 0 0 12px; color: #57606a; font-size: 9pt; }
table.scores { width: 100%; border-collapse: collapse; margin: 0 0 14px; }
table.scores th, table.scores td { border: 1px solid #d0d7de; padding: 5px 6px; text-align: center; font-size: 9.5pt; }
table.scores th { background: #f3f5f7; }
h2 { margin: 16px 0 8px; padding-bottom: 4px; border-bottom: 1px solid #d0d7de; font-size: 13pt; }
.item { margin: 0 0 10px; break-inside: avoid; page-break-inside: avoid; }
.item h3 { margin: 0 0 3px; font-size: 11pt; }
.tags { margin: 0 0 3px; color: #57606a; font-size: 9pt; }
.reason { margin: 2px 0; }
ul.evidence { margin: 3px 0 0 18px; padding: 0; color: #57606a; font-size: 9.5pt; }
"""


def _text(value) -> str:
    """转义为 HTML 文本；None 显示为空，不把 Python 的 None 写进报告。"""
    return escape("" if value is None else str(value), quote=True)


def _pct(value: float | None) -> str:
    """百分比展示；None 保持「未评估」，不能写成 0%。"""
    return "未评估" if value is None else f"{value * 100:.1f}%"


def _version_line(prefix: str, version, fallback_id: str) -> str:
    if version is None:
        return f"{prefix}：{fallback_id}"
    return f"{prefix}：v{version.number}（{version.title}）"


def _report_html(report: dict, job_title: str, job_line: str, resume_line: str) -> str:
    """把 serialize_match 的结果投影成 HTML；分数/状态原样展示，只做转义与百分比格式化。"""
    summary = report.get("summary") or {}
    items_html = []
    for item in report["items"]:
        evidence_html = ""
        if item["evidence"]:
            evidence_html = '<ul class="evidence">' + "".join(
                f"<li>{_text(evidence.get('field', ''))}：{_text(evidence.get('snippet', ''))}</li>"
                for evidence in item["evidence"]
            ) + "</ul>"
        items_html.append(
            '<section class="item">'
            f"<h3>{_text(item['requirement_text'])}</h3>"
            f'<p class="tags">类别：{_text(item["category"])}　硬性要求：'
            f"{'是' if item['required'] else '否'}　状态：{_text(item['status'])}　得分：{_pct(item['score'])}</p>"
            f'<p class="reason">原因：{_text(item["reason"])}</p>'
            f"{evidence_html}"
            "</section>"
        )

    return (
        '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
        "<title>匹配报告</title><style>" + _CSS + "</style></head><body>"
        f"<h1>匹配报告：{_text(job_title)}</h1>"
        f'<p class="meta">{_text(job_line)}　{_text(resume_line)}　规则版本：{_text(report["rule_version"])}</p>'
        '<table class="scores"><thead><tr>'
        "<th>总分</th><th>加权覆盖率</th><th>证据覆盖率</th><th>硬性覆盖率</th>"
        "<th>硬性结论</th><th>unknown 数</th></tr></thead><tbody><tr>"
        f"<td>{_pct(report['overall_score'])}</td>"
        f"<td>{_pct(report['weighted_coverage'])}</td>"
        f"<td>{_pct(report['evidence_coverage'])}</td>"
        f"<td>{_pct(report['required_coverage'])}</td>"
        f"<td>{_text(report['hard_status'])}</td>"
        f"<td>{_text(summary.get('unknown_count', 0))}</td>"
        "</tr></tbody></table>"
        "<h2>逐条结果</h2>"
        + "".join(items_html)
        + "</body></html>"
    )


def render_match_pdf(db: Session, owner: str, match_id: str) -> tuple[bytes, int]:
    """按 owner 读取报告并渲染 PDF；不存在/越权统一抛 match_not_found。

    返回 (pdf_bytes, 页数)。报告数据只读，不写任何表。
    """
    match = db.query(Match).filter_by(id=match_id, owner_id=owner).first()
    if match is None:
        raise ValueError("match_not_found")
    report = serialize_match(db, match)
    job_version = db.query(JobVersion).filter_by(id=match.job_version_id, owner_id=owner).first()
    resume_version = db.query(ResumeVersion).filter_by(id=match.resume_version_id, owner_id=owner).first()
    job_title = job_version.job.title if job_version else "未知岗位"
    data, pages, _channel = html_to_pdf(
        _report_html(
            report,
            job_title,
            _version_line("岗位版本", job_version, match.job_version_id),
            _version_line("简历版本", resume_version, match.resume_version_id),
        ),
        margin_mm=16,
    )
    return data, pages
