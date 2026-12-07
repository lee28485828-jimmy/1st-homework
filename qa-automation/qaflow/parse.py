"""3단계: Copilot 응답 텍스트 → 구조화된 데이터.

사람이 복붙하는 구간이라 응답은 항상 조금씩 어긋난다.
그래서 파서를 3단으로 쌓았다.
  1) ```json 코드블록  (정상 경로)
  2) 본문에 섞인 JSON 객체 추출 + 흔한 문법 오류 자동 교정
  3) 마크다운 폴백 — '요약' 섹션 + 리스크 표/목록을 읽어낸다
세 단계가 모두 실패하면 '어느 파일을 어떻게 고쳐야 하는지'를 리포트로 알려준다.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from .config import Config
from .models import Extract, Risk
from .util import clamp_int, normalize, now_iso, similarity

STUB_PATTERNS = (
    "여기에 Copilot 답변 전체를 붙여넣고",
)

_SMART = {
    "“": '"', "”": '"', "‘": "'", "’": "'",
    " ": " ", "﻿": "", "–": "-", "—": "-",
}
_FENCE = re.compile(r"```(?:json|JSON)?\s*\n(.*?)```", re.DOTALL)
_TRAILING_COMMA = re.compile(r",(\s*[}\]])")
_LINE_COMMENT = re.compile(r"(?<![:\"'\w])//[^\n]*")
_BLOCK_COMMENT = re.compile(r"/\*.*?\*/", re.DOTALL)
_HTML_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)

CONFIDENCE_MAP = {
    "high": "high", "상": "high", "높음": "high",
    "medium": "medium", "중": "medium", "보통": "medium",
    "low": "low", "하": "low", "낮음": "low",
}


@dataclass
class ParseResult:
    ok: bool
    extract: Extract | None = None
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    parser: str = ""


# --------------------------------------------------------------------------
# JSON 경로
# --------------------------------------------------------------------------
def _clean(text: str) -> str:
    for bad, good in _SMART.items():
        text = text.replace(bad, good)
    return _HTML_COMMENT.sub("", text)


def _repair(blob: str) -> str:
    blob = _BLOCK_COMMENT.sub("", blob)
    blob = _LINE_COMMENT.sub("", blob)
    blob = _TRAILING_COMMA.sub(r"\1", blob)
    blob = re.sub(r"\bTrue\b", "true", blob)
    blob = re.sub(r"\bFalse\b", "false", blob)
    blob = re.sub(r"\b(None|null)\b", "null", blob)
    # "impact": 4~5  또는  "impact": "4점"  같은 값 정리
    blob = re.sub(r'("(?:impact|likelihood)"\s*:\s*)"?(\d)\s*(?:[~\-/]\s*\d)?\s*점?"?',
                  r"\1\2", blob)
    return blob


def _balanced_objects(text: str) -> list[str]:
    """문자열 리터럴을 고려하여 균형 잡힌 {...} 덩어리를 모두 찾는다."""
    found: list[str] = []
    depth = 0
    start = -1
    in_string = False
    escaped = False
    for index, char in enumerate(text):
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == "{":
            if depth == 0:
                start = index
            depth += 1
        elif char == "}":
            if depth:
                depth -= 1
                if depth == 0 and start >= 0:
                    found.append(text[start:index + 1])
    return found


def _json_candidates(text: str) -> list[tuple[str, str]]:
    """(소스설명, JSON문자열) 후보들을 우선순위 순으로 반환."""
    candidates: list[tuple[str, str]] = []
    for block in _FENCE.findall(text):
        candidates.append(("json-fence", block))
    for block in _balanced_objects(text):
        candidates.append(("json-inline", block))
    # 긴 것이 보통 전체 응답이다
    candidates.sort(key=lambda item: (item[0] != "json-fence", -len(item[1])))
    return candidates


def _load_payload(text: str) -> tuple[dict | None, str, list[str]]:
    notes: list[str] = []
    for source, blob in _json_candidates(text):
        for attempt, candidate in (("", blob), ("repaired", _repair(blob))):
            try:
                data = json.loads(candidate)
            except json.JSONDecodeError:
                continue
            if isinstance(data, dict) and ("summary" in data or "risks" in data):
                label = f"{source}{'+' + attempt if attempt else ''}"
                if attempt:
                    notes.append("JSON 문법 오류를 자동 교정해서 읽었습니다.")
                return data, label, notes
    return None, "", notes


# --------------------------------------------------------------------------
# 마크다운 폴백
# --------------------------------------------------------------------------
_HEAD = re.compile(r"^\s{0,3}(#{1,6}|\*\*)\s*(.+?)\s*(\*\*)?\s*$", re.MULTILINE)


def _sections(text: str) -> dict[str, str]:
    marks = [(m.start(), m.end(), m.group(2)) for m in _HEAD.finditer(text)]
    out: dict[str, str] = {}
    for index, (_, end, title) in enumerate(marks):
        stop = marks[index + 1][0] if index + 1 < len(marks) else len(text)
        out[normalize(title)] = text[end:stop].strip()
    return out


def _find_section(sections: dict[str, str], *keywords: str) -> str:
    for key, body in sections.items():
        if any(word in key for word in keywords):
            return body
    return ""


def _bullets(body: str) -> list[str]:
    items = []
    for line in body.splitlines():
        stripped = line.strip()
        match = re.match(r"^(?:[-*•]|\d+[.)])\s+(.*)$", stripped)
        if match:
            item = match.group(1).strip().strip("*").strip()
            if item:
                items.append(item)
    return items


_COLUMN_HINTS: list[tuple[str, tuple[str, ...]]] = [
    ("category", ("분류", "카테고리", "구분", "category")),
    ("title", ("리스크", "위험", "제목", "항목", "title")),
    ("description", ("상세", "설명", "내용", "description")),
    ("evidence", ("근거", "출처", "위치", "evidence")),
    ("impact", ("영향", "impact", "심각")),
    ("likelihood", ("확률", "가능성", "빈도", "likelihood")),
    ("mitigation", ("대응", "조치", "방안", "완화", "권고", "mitigation")),
    ("confidence", ("확신", "신뢰", "confidence")),
]


def _split_row(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def _parse_table(body: str) -> list[dict]:
    lines = [ln for ln in body.splitlines() if ln.count("|") >= 2]
    if len(lines) < 2:
        return []
    header = _split_row(lines[0])
    mapping: dict[int, str] = {}
    for index, cell in enumerate(header):
        key = normalize(cell)
        for field_name, hints in _COLUMN_HINTS:
            if field_name in mapping.values():
                continue
            if any(hint in key for hint in hints):
                mapping[index] = field_name
                break
    if "title" not in mapping.values():
        return []

    rows: list[dict] = []
    for line in lines[1:]:
        cells = _split_row(line)
        if all(set(cell) <= {"-", ":", " ", ""} for cell in cells):
            continue
        record = {
            name: cells[index]
            for index, name in mapping.items()
            if index < len(cells) and cells[index]
        }
        if record.get("title"):
            rows.append(record)
    return rows


def _parse_risk_bullets(body: str) -> list[dict]:
    rows: list[dict] = []
    for item in _bullets(body):
        parts = re.split(r"(?::|\s[-–—]\s)", item, maxsplit=1)
        title = parts[0].strip().strip("*").strip()
        tail = parts[1].strip() if len(parts) > 1 else ""
        if not title:
            continue
        rows.append({"title": title[:60], "description": tail or item})
    return rows


def _markdown_payload(text: str) -> tuple[dict | None, list[str]]:
    sections = _sections(text)
    if not sections:
        return None, []
    notes = ["JSON을 찾지 못해 마크다운 형식으로 읽었습니다. 값이 비어 있을 수 있으니 확인하세요."]
    summary = _find_section(sections, "요약", "summary", "개요")
    risk_body = _find_section(sections, "리스크", "위험", "risk")
    rows = _parse_table(risk_body) or _parse_table(text)
    if not rows:
        rows = _parse_risk_bullets(risk_body)
    if not summary and not rows:
        return None, []
    # '문서 요약' 같은 제목에 걸리지 않도록 '제목'만 찾는다
    title_body = _find_section(sections, "제목", "문서명")
    payload = {
        "doc_title": title_body.splitlines()[0].strip() if title_body else "",
        "summary": " ".join(
            line.strip() for line in summary.splitlines()
            if line.strip() and not line.strip().startswith(("|", "#"))
        ),
        "key_points": _bullets(_find_section(sections, "핵심", "주요", "key")),
        "risks": rows,
    }
    return payload, notes


# --------------------------------------------------------------------------
# 검증 / 보정
# --------------------------------------------------------------------------
def _normalize_category(value: str, cfg: Config) -> tuple[str, str | None]:
    raw = str(value or "").strip()
    if not raw:
        return "기타", None
    for category in cfg.categories:
        if normalize(category) == normalize(raw):
            return category, None
    best, best_score = "기타", 0.0
    for category in cfg.categories:
        score = similarity(raw, category)
        if score > best_score:
            best, best_score = category, score
    if best_score >= 0.6:
        return best, None
    return "기타", f"분류 '{raw}' 를 알 수 없어 '기타'로 처리했습니다."


def _build_extract(payload: dict, doc, cfg: Config, parser: str,
                   notes: list[str]) -> ParseResult:
    warnings = list(notes)
    errors: list[str] = []

    claimed = str(payload.get("doc_id") or "").strip()
    if claimed and claimed != doc.doc_id:
        warnings.append(
            f"응답의 doc_id({claimed})가 파일({doc.doc_id})과 다릅니다. "
            "다른 문서의 답변을 붙여넣었는지 확인하세요."
        )

    summary = str(payload.get("summary") or "").strip()
    if not summary:
        errors.append("summary 가 비어 있습니다.")

    raw_points = payload.get("key_points") or []
    if isinstance(raw_points, str):
        raw_points = [p.strip() for p in re.split(r"[\n;]+", raw_points) if p.strip()]
    key_points = [str(p).strip() for p in raw_points if str(p).strip()][:8]

    raw_risks = payload.get("risks")
    if raw_risks is None:
        warnings.append("risks 키가 없어 리스크 0건으로 처리했습니다.")
        raw_risks = []
    if isinstance(raw_risks, dict):
        raw_risks = [raw_risks]
    if not isinstance(raw_risks, list):
        errors.append("risks 가 목록 형식이 아닙니다.")
        raw_risks = []

    risks: list[Risk] = []
    for index, item in enumerate(raw_risks, start=1):
        if isinstance(item, str):
            item = {"title": item}
        if not isinstance(item, dict):
            warnings.append(f"{index}번째 리스크 형식을 읽을 수 없어 건너뛰었습니다.")
            continue
        title = str(item.get("title") or item.get("risk") or "").strip()
        if not title:
            warnings.append(f"{index}번째 리스크에 title 이 없어 건너뛰었습니다.")
            continue
        category, note = _normalize_category(item.get("category", ""), cfg)
        if note:
            warnings.append(f"'{title}': {note}")
        confidence = CONFIDENCE_MAP.get(
            normalize(item.get("confidence", "medium")), "medium"
        )
        risks.append(Risk(
            title=title[:120],
            category=category,
            description=str(item.get("description") or "").strip(),
            evidence=str(item.get("evidence") or "").strip(),
            impact=clamp_int(item.get("impact"), default=3),
            likelihood=clamp_int(item.get("likelihood"), default=3),
            mitigation=str(item.get("mitigation") or "").strip(),
            confidence=confidence,
        ))

    if errors:
        return ParseResult(ok=False, errors=errors, warnings=warnings, parser=parser)

    extract = Extract(
        doc_id=doc.doc_id,
        project=doc.project,
        file_name=doc.file_name,
        doc_title=str(payload.get("doc_title") or "").strip(),
        doc_type=str(payload.get("doc_type") or "").strip(),
        summary=summary,
        key_points=key_points,
        risks=risks,
        parsed_at=now_iso(),
        parser=parser,
        warnings=warnings,
    )
    return ParseResult(ok=True, extract=extract, warnings=warnings, parser=parser)


def is_stub(text: str) -> bool:
    body = _HTML_COMMENT.sub("", text).strip()
    if not body:
        return True
    return any(pattern in text for pattern in STUB_PATTERNS) and len(body) < 40


def parse_response(text: str, doc, cfg: Config) -> ParseResult:
    """Copilot 응답 1건을 Extract 로 변환."""
    if is_stub(text):
        return ParseResult(ok=False, errors=["응답이 비어 있습니다 (아직 붙여넣지 않음)."])

    cleaned = _clean(text)
    payload, parser, notes = _load_payload(cleaned)
    if payload is None:
        payload, notes = _markdown_payload(cleaned)
        parser = "markdown"
    if payload is None:
        return ParseResult(
            ok=False,
            errors=[
                "JSON도 표도 찾지 못했습니다. Copilot 답변을 ```json 코드블록까지 "
                "포함해 전체 복사했는지 확인하세요."
            ],
        )
    return _build_extract(payload, doc, cfg, parser, notes)
