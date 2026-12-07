"""5단계: 프로젝트별 A4 1장 요약 (Word).

구성: 제목 → 현황 한 줄 → 문서 요약 → 주요 품질 리스크 표 → 조치 필요사항
1장을 넘기지 않도록 문서 요약과 리스크 건수를 자동으로 줄인다.
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path

from docx import Document as DocxDocument
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

from .config import Config
from .models import Extract
from .registry import effective_severity, load_registry, sorted_risks
from .util import safe_name, today, truncate

SEVERITY_COLOR = {"상": RGBColor(0xC0, 0x00, 0x00),
                  "중": RGBColor(0xBF, 0x8F, 0x00),
                  "하": RGBColor(0x38, 0x76, 0x1D)}


def _set_font(run, cfg: Config, size: float | None = None,
              bold: bool = False, color: RGBColor | None = None) -> None:
    font_name = cfg.raw["word"]["font"]
    run.font.name = font_name
    run.font.size = Pt(size or cfg.raw["word"]["font_size"])
    run.font.bold = bold
    if color is not None:
        run.font.color.rgb = color
    # 한글은 eastAsia 글꼴을 따로 지정해야 적용된다
    run._element.rPr.rFonts.set(qn("w:eastAsia"), font_name)


def _para(doc, cfg: Config, text: str = "", size: float | None = None,
          bold: bool = False, space_after: int = 2,
          align=WD_ALIGN_PARAGRAPH.LEFT, color: RGBColor | None = None):
    paragraph = doc.add_paragraph()
    paragraph.alignment = align
    paragraph.paragraph_format.space_before = Pt(0)
    paragraph.paragraph_format.space_after = Pt(space_after)
    paragraph.paragraph_format.line_spacing = 1.08
    if text:
        _set_font(paragraph.add_run(text), cfg, size, bold, color)
    return paragraph


def _heading(doc, cfg: Config, text: str):
    paragraph = _para(doc, cfg, text, size=11, bold=True, space_after=3)
    paragraph.paragraph_format.space_before = Pt(8)
    return paragraph


def _setup(doc, cfg: Config) -> None:
    section = doc.sections[0]
    section.page_width = Cm(21.0)
    section.page_height = Cm(29.7)
    for attr in ("top_margin", "bottom_margin"):
        setattr(section, attr, Cm(1.6))
    for attr in ("left_margin", "right_margin"):
        setattr(section, attr, Cm(1.8))
    style = doc.styles["Normal"]
    style.font.name = cfg.raw["word"]["font"]
    style.font.size = Pt(cfg.raw["word"]["font_size"])
    style.element.rPr.rFonts.set(qn("w:eastAsia"), cfg.raw["word"]["font"])


def _risk_table(doc, cfg: Config, records: list[dict]) -> None:
    table = doc.add_table(rows=1, cols=6)
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    widths = [Cm(2.0), Cm(1.8), Cm(4.6), Cm(1.1), Cm(6.0), Cm(1.9)]
    headers = ["Risk ID", "분류", "리스크", "등급", "대응방안", "담당/상태"]

    for index, label in enumerate(headers):
        cell = table.rows[0].cells[index]
        cell.text = ""
        paragraph = cell.paragraphs[0]
        paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
        paragraph.paragraph_format.space_after = Pt(0)
        _set_font(paragraph.add_run(label), cfg, size=8.5, bold=True)

    for record in records:
        cells = table.add_row().cells
        severity = effective_severity(record, cfg)
        owner = record.get("owner") or "미정"
        values = [
            record["risk_id"],
            record.get("category", ""),
            truncate(record.get("title", ""), 40),
            severity,
            truncate(record.get("mitigation", "") or "대응방안 수립 필요", 90),
            f"{owner}\n{record.get('status', '')}",
        ]
        for index, value in enumerate(values):
            cell = cells[index]
            cell.text = ""
            paragraph = cell.paragraphs[0]
            paragraph.paragraph_format.space_after = Pt(0)
            if index in (0, 1, 3, 5):
                paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
            color = SEVERITY_COLOR.get(severity) if index == 3 else None
            for line_no, line in enumerate(str(value).split("\n")):
                if line_no:
                    paragraph.add_run("\n")
                _set_font(paragraph.add_run(line), cfg, size=8.5,
                          bold=(index == 3), color=color)

    for row in table.rows:
        for index, cell in enumerate(row.cells):
            cell.width = widths[index]


def build_project_onepager(cfg: Config, project: str,
                           extracts: list[Extract], records: list[dict]) -> Path:
    doc = DocxDocument()
    _setup(doc, cfg)

    counts = Counter(effective_severity(r, cfg) for r in records)
    open_records = [r for r in records if r.get("status") not in ("해소", "기각")]

    _para(doc, cfg, f"{cfg.project_label(project)} 품질 리스크 요약",
          size=15, bold=True, space_after=1, align=WD_ALIGN_PARAGRAPH.CENTER)
    _para(doc, cfg,
          f"작성일 {today()}  |  분석 문서 {len(extracts)}건  |  "
          f"리스크 {len(records)}건 (상 {counts.get('상', 0)} · 중 {counts.get('중', 0)} · "
          f"하 {counts.get('하', 0)})  |  미해소 {len(open_records)}건",
          size=8.5, space_after=6, align=WD_ALIGN_PARAGRAPH.CENTER,
          color=RGBColor(0x59, 0x59, 0x59))

    # 1. 문서 요약
    _heading(doc, cfg, "1. 분석 문서 요약")
    budget = 1000 if len(extracts) <= 4 else 700
    per_doc = max(90, budget // max(len(extracts), 1))
    for extract in extracts:
        paragraph = doc.add_paragraph(style="List Bullet")
        paragraph.paragraph_format.space_after = Pt(1)
        paragraph.paragraph_format.line_spacing = 1.05
        label = extract.doc_title or extract.file_name
        _set_font(paragraph.add_run(f"{truncate(label, 42)} "), cfg, size=9, bold=True)
        if extract.doc_type:
            _set_font(paragraph.add_run(f"［{extract.doc_type}］ "), cfg, size=8,
                      color=RGBColor(0x80, 0x80, 0x80))
        _set_font(paragraph.add_run(truncate(extract.summary, per_doc)), cfg, size=9)

    # 2. 리스크 표
    top = [r for r in records if r.get("status") not in ("해소", "기각")] or records
    limit = int(cfg.raw["word"]["max_risks"])
    _heading(doc, cfg, f"2. 주요 품질 리스크 (상위 {min(limit, len(top))}건)")
    if top:
        _risk_table(doc, cfg, top[:limit])
        if len(top) > limit:
            _para(doc, cfg,
                  f"※ 나머지 {len(top) - limit}건은 Risk Registry(risk_registry.xlsx) 참조",
                  size=8, space_after=0, color=RGBColor(0x80, 0x80, 0x80))
    else:
        _para(doc, cfg, "도출된 품질 리스크가 없습니다.", size=9)

    # 3. 조치 필요사항
    actions = [r for r in open_records if effective_severity(r, cfg) == "상"]
    overdue = [r for r in open_records if r.get("flag") == "재검출"]
    unassigned = [r for r in open_records if not r.get("owner")]
    _heading(doc, cfg, "3. 조치 필요사항")
    items: list[str] = []
    if actions:
        items.append(
            f"등급 '상' {len(actions)}건 즉시 대응 필요: "
            + ", ".join(r["risk_id"] for r in actions[:8])
        )
    if overdue:
        items.append(
            f"해소 처리 후 재검출 {len(overdue)}건 원인 재확인: "
            + ", ".join(r["risk_id"] for r in overdue[:8])
        )
    if unassigned:
        items.append(f"담당자 미지정 {len(unassigned)}건 배정 필요")
    if not items:
        items.append("미해소 고위험 항목 없음. 기존 조치 이행 상태만 점검.")
    for item in items:
        paragraph = doc.add_paragraph(style="List Bullet")
        paragraph.paragraph_format.space_after = Pt(1)
        _set_font(paragraph.add_run(item), cfg, size=9)

    cfg.out.mkdir(parents=True, exist_ok=True)
    path = cfg.out / f"{safe_name(project, 30)}_1장요약.docx"
    doc.save(path)
    return path


def build_all(cfg: Config) -> list[Path]:
    from .ingest import load_extracts

    extracts = load_extracts(cfg)
    data = load_registry(cfg)
    records = sorted_risks(cfg, data)

    projects = sorted({e.project for e in extracts.values()} | {r["project"] for r in records})
    paths: list[Path] = []
    for project in projects:
        project_extracts = sorted(
            [e for e in extracts.values() if e.project == project],
            key=lambda e: e.file_name,
        )
        project_records = [r for r in records if r["project"] == project]
        paths.append(build_project_onepager(cfg, project, project_extracts, project_records))
    return paths
