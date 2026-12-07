"""Risk Registry 엑셀 생성 및 '사람이 고친 내용' 역동기화.

운영 시 흐름:
    registry.json (마스터)  --build-->  out/risk_registry.xlsx  (사람이 편집)
    out/risk_registry.xlsx  --sync -->  registry.json            (사람 컬럼만 반영)

사람 컬럼만 되읽기 때문에, 엑셀을 편집한 뒤 다시 build 해도
담당자·상태·조치이력이 날아가지 않는다.
"""

from __future__ import annotations

import csv
from collections import Counter
from dataclasses import dataclass, field

from openpyxl import Workbook, load_workbook
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

from .config import Config
from .models import REGISTRY_COLUMNS
from .registry import (
    effective_severity, load_registry, save_registry, sorted_risks, _append_history,
)
from .util import now_iso, run_id as make_run_id

SHEET_REGISTRY = "Risk Registry"
SHEET_SUMMARY = "요약"
SHEET_HISTORY = "변경이력"

HEADER_FILL = PatternFill("solid", fgColor="1F3864")
HUMAN_FILL = PatternFill("solid", fgColor="FFF8E1")
HUMAN_HEADER_FILL = PatternFill("solid", fgColor="7F6000")
FLAG_FILL = PatternFill("solid", fgColor="FDE9E9")
THIN = Side(style="thin", color="BFBFBF")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)

SEVERITY_FILLS = {
    "상": PatternFill("solid", fgColor="F4CCCC"),
    "중": PatternFill("solid", fgColor="FFF2CC"),
    "하": PatternFill("solid", fgColor="E2EFDA"),
}
WRAP_FIELDS = {"description", "evidence", "mitigation", "action_log", "note", "title"}


def _cell_value(record: dict, key: str, cfg: Config):
    if key == "severity":
        return effective_severity(record, cfg)
    value = record.get(key, "")
    if isinstance(value, (list, dict)):
        return ""
    return value


def build_registry_xlsx(cfg: Config) -> dict:
    data = load_registry(cfg)
    records = sorted_risks(cfg, data)

    book = Workbook()
    sheet = book.active
    sheet.title = SHEET_REGISTRY

    # 안내 줄
    sheet["A1"] = (
        "노란색 컬럼만 직접 입력하세요. 나머지는 다음 실행 때 자동으로 갱신됩니다. "
        "입력 후 `python qa.py sync` 를 실행하면 내용이 저장됩니다."
    )
    sheet["A1"].font = Font(size=9, italic=True, color="7F6000")
    sheet.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(REGISTRY_COLUMNS))

    header_row = 2
    for index, (key, label, width, is_human) in enumerate(REGISTRY_COLUMNS, start=1):
        cell = sheet.cell(row=header_row, column=index, value=label)
        cell.font = Font(bold=True, color="FFFFFF", size=10)
        cell.fill = HUMAN_HEADER_FILL if is_human else HEADER_FILL
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = BORDER
        sheet.column_dimensions[get_column_letter(index)].width = width

    for offset, record in enumerate(records):
        row = header_row + 1 + offset
        for index, (key, _, _, is_human) in enumerate(REGISTRY_COLUMNS, start=1):
            cell = sheet.cell(row=row, column=index, value=_cell_value(record, key, cfg))
            cell.border = BORDER
            cell.font = Font(size=10)
            cell.alignment = Alignment(
                vertical="top",
                wrap_text=key in WRAP_FIELDS,
                horizontal="center" if key in ("impact", "likelihood", "score",
                                               "severity", "detect_count") else "left",
            )
            if is_human:
                cell.fill = HUMAN_FILL
            if key == "severity":
                fill = SEVERITY_FILLS.get(str(cell.value))
                if fill:
                    cell.fill = fill
            if key == "risk_id" and record.get("flag"):
                cell.fill = FLAG_FILL
                cell.comment = None
        sheet.row_dimensions[row].height = 46

    last_row = header_row + len(records)
    sheet.freeze_panes = sheet.cell(row=header_row + 1, column=5)
    sheet.auto_filter.ref = (
        f"A{header_row}:{get_column_letter(len(REGISTRY_COLUMNS))}{max(last_row, header_row)}"
    )

    _add_validations(sheet, cfg, header_row, last_row)
    _add_conditional(sheet, header_row, last_row)
    _build_summary(book, records, cfg)
    _build_history(book, cfg)

    cfg.out.mkdir(parents=True, exist_ok=True)
    book.save(cfg.registry_xlsx)
    return {"path": cfg.registry_xlsx, "rows": len(records)}


def _column_index(key: str) -> int:
    return next(i for i, (k, *_) in enumerate(REGISTRY_COLUMNS, start=1) if k == key)


def _add_validations(sheet, cfg: Config, header_row: int, last_row: int) -> None:
    end = max(last_row, header_row + 200)   # 행을 추가해도 드롭다운이 살아있게

    def add(key: str, values: list[str], prompt: str) -> None:
        if not values:
            return
        letter = get_column_letter(_column_index(key))
        validation = DataValidation(
            type="list", formula1='"' + ",".join(values) + '"',
            allow_blank=True, showDropDown=False, errorStyle="warning",
            promptTitle="입력", prompt=prompt,
        )
        sheet.add_data_validation(validation)
        validation.add(f"{letter}{header_row + 1}:{letter}{end}")

    add("status", cfg.status_values, "진행 상태를 선택하세요.")
    add("severity_override", ["상", "중", "하"], "자동 등급을 바꾸고 싶을 때만 선택하세요.")
    add("owner", cfg.owners, "담당자를 선택하세요.")


def _add_conditional(sheet, header_row: int, last_row: int) -> None:
    if last_row <= header_row:
        return
    letter = get_column_letter(_column_index("score"))
    cells = f"{letter}{header_row + 1}:{letter}{last_row}"
    sheet.conditional_formatting.add(cells, CellIsRule(
        operator="greaterThanOrEqual", formula=["15"],
        fill=PatternFill("solid", fgColor="F8C9C9"), font=Font(bold=True, color="9C0006"),
    ))
    sheet.conditional_formatting.add(cells, CellIsRule(
        operator="between", formula=["8", "14"],
        fill=PatternFill("solid", fgColor="FFEB9C"),
    ))


def _build_summary(book: Workbook, records: list[dict], cfg: Config) -> None:
    sheet = book.create_sheet(SHEET_SUMMARY)
    sheet.column_dimensions["A"].width = 22
    for letter in "BCDEFG":
        sheet.column_dimensions[letter].width = 11

    sheet["A1"] = "프로젝트별 리스크 현황"
    sheet["A1"].font = Font(bold=True, size=12)
    sheet["A2"] = f"기준: {now_iso()}"
    sheet["A2"].font = Font(size=9, color="808080")

    severities = ["상", "중", "하"]
    headers = ["프로젝트", *severities, "합계", "미해소", "해소"]
    for index, label in enumerate(headers, start=1):
        cell = sheet.cell(row=4, column=index, value=label)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = HEADER_FILL
        cell.alignment = Alignment(horizontal="center")
        cell.border = BORDER

    projects = sorted({r["project"] for r in records})
    row = 5
    for project in projects:
        subset = [r for r in records if r["project"] == project]
        counts = Counter(effective_severity(r, cfg) for r in subset)
        closed = sum(1 for r in subset if r.get("status") in ("해소", "기각"))
        values = [
            cfg.project_label(project),
            *[counts.get(s, 0) for s in severities],
            len(subset), len(subset) - closed, closed,
        ]
        for index, value in enumerate(values, start=1):
            cell = sheet.cell(row=row, column=index, value=value)
            cell.border = BORDER
            if index > 1:
                cell.alignment = Alignment(horizontal="center")
        row += 1

    total = Counter(effective_severity(r, cfg) for r in records)
    closed_all = sum(1 for r in records if r.get("status") in ("해소", "기각"))
    totals = ["전체", *[total.get(s, 0) for s in severities],
              len(records), len(records) - closed_all, closed_all]
    for index, value in enumerate(totals, start=1):
        cell = sheet.cell(row=row, column=index, value=value)
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor="EAEAEA")
        cell.border = BORDER
        if index > 1:
            cell.alignment = Alignment(horizontal="center")

    row += 2
    sheet.cell(row=row, column=1, value="상태별 건수").font = Font(bold=True)
    row += 1
    status_counts = Counter(r.get("status", "") for r in records)
    for status in cfg.status_values:
        sheet.cell(row=row, column=1, value=status).border = BORDER
        cell = sheet.cell(row=row, column=2, value=status_counts.get(status, 0))
        cell.border = BORDER
        cell.alignment = Alignment(horizontal="center")
        row += 1


def _build_history(book: Workbook, cfg: Config, limit: int = 500) -> None:
    if not cfg.history_path.exists():
        return
    with open(cfg.history_path, newline="", encoding="utf-8-sig") as handle:
        rows = list(csv.reader(handle))
    if not rows:
        return
    sheet = book.create_sheet(SHEET_HISTORY)
    header, *body = rows
    labels = {"run_id": "실행ID", "at": "시각", "risk_id": "Risk ID", "project": "프로젝트",
              "change": "변경", "field": "항목", "before": "이전", "after": "이후"}
    for index, key in enumerate(header, start=1):
        cell = sheet.cell(row=1, column=index, value=labels.get(key, key))
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = HEADER_FILL
        sheet.column_dimensions[get_column_letter(index)].width = 18 if index < 6 else 40
    for offset, line in enumerate(body[-limit:], start=2):
        for index, value in enumerate(line, start=1):
            sheet.cell(row=offset, column=index, value=value).font = Font(size=9)
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = f"A1:{get_column_letter(len(header))}{len(body[-limit:]) + 1}"


# --------------------------------------------------------------------------
# 역동기화
# --------------------------------------------------------------------------
@dataclass
class SyncReport:
    changes: list[tuple[str, str, str, str]] = field(default_factory=list)
    unknown_ids: list[str] = field(default_factory=list)
    missing_file: bool = False

    def summary(self) -> str:
        if self.missing_file:
            return "엑셀 파일이 없습니다. 먼저 `python qa.py report` 로 생성하세요."
        lines = [f"엑셀에서 {len(self.changes)}건의 수정 내용을 가져왔습니다."]
        for risk_id, field_name, before, after in self.changes:
            lines.append(f"  ~ {risk_id} {field_name}: '{before}' → '{after}'")
        for risk_id in self.unknown_ids:
            lines.append(f"  ! 알 수 없는 Risk ID 는 무시했습니다: {risk_id}")
        return "\n".join(lines)


def sync_from_xlsx(cfg: Config) -> SyncReport:
    report = SyncReport()
    if not cfg.registry_xlsx.exists():
        report.missing_file = True
        return report

    book = load_workbook(cfg.registry_xlsx, data_only=True)
    if SHEET_REGISTRY not in book.sheetnames:
        report.missing_file = True
        return report
    sheet = book[SHEET_REGISTRY]

    label_to_key = {label: key for key, label, _, is_human in REGISTRY_COLUMNS if is_human}
    header_row, header_map = None, {}
    for row in sheet.iter_rows(min_row=1, max_row=6):
        labels = {str(cell.value).strip(): cell.column for cell in row if cell.value}
        if "Risk ID" in labels:
            header_row = row[0].row
            header_map = labels
            break
    if header_row is None:
        report.missing_file = True
        return report

    id_column = header_map["Risk ID"]
    human_columns = {
        label_to_key[label]: column
        for label, column in header_map.items() if label in label_to_key
    }

    data = load_registry(cfg)
    index = {r["risk_id"]: r for r in data["risks"]}
    history: list[dict] = []
    run = make_run_id()

    for row in sheet.iter_rows(min_row=header_row + 1):
        risk_id = row[id_column - 1].value
        if not risk_id:
            continue
        risk_id = str(risk_id).strip()
        record = index.get(risk_id)
        if record is None:
            report.unknown_ids.append(risk_id)
            continue
        for key, column in human_columns.items():
            raw = row[column - 1].value
            new_value = "" if raw is None else str(raw).strip()
            old_value = str(record.get(key, "") or "")
            if new_value == old_value:
                continue
            record[key] = new_value
            report.changes.append((risk_id, key, old_value, new_value))
            history.append({
                "run_id": run, "at": now_iso(), "risk_id": risk_id,
                "project": record.get("project", ""), "change": "수동입력",
                "field": key, "before": old_value, "after": new_value,
            })

    if report.changes:
        from .registry import _recompute
        for record in data["risks"]:
            _recompute(record, cfg)
        save_registry(cfg, data)
        _append_history(cfg, history)
    return report
