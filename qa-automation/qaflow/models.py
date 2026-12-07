"""파이프라인을 흐르는 데이터 구조."""

from __future__ import annotations

import json
from dataclasses import dataclass, field, asdict, fields
from pathlib import Path
from typing import Any

# 레지스트리 컬럼: (내부 필드명, 엑셀 헤더, 너비, 사람이 편집하는 컬럼인지)
REGISTRY_COLUMNS: list[tuple[str, str, int, bool]] = [
    ("risk_id", "Risk ID", 16, False),
    ("project", "프로젝트", 16, False),
    ("category", "분류", 11, False),
    ("title", "리스크", 38, False),
    ("description", "상세 내용", 52, False),
    ("evidence", "근거(문서/위치)", 30, False),
    ("impact", "영향", 6, False),
    ("likelihood", "확률", 6, False),
    ("score", "점수", 6, False),
    ("severity", "등급", 7, False),
    ("severity_override", "등급(수동조정)", 13, True),
    ("mitigation", "권고 대응방안", 42, False),
    ("owner", "담당자", 11, True),
    ("status", "상태", 10, True),
    ("due_date", "목표일", 12, True),
    ("action_log", "조치 이력", 42, True),
    ("note", "비고", 24, True),
    ("source_files", "출처 파일", 34, False),
    ("confidence", "AI 확신도", 10, False),
    ("detect_count", "검출횟수", 9, False),
    ("first_seen", "최초등록", 12, False),
    ("last_seen", "최종검출", 12, False),
]


def _dump(obj: Any) -> Any:
    if hasattr(obj, "to_dict"):
        return obj.to_dict()
    return obj


@dataclass
class Document:
    """inbox 안의 원본 파일 하나."""

    doc_id: str
    project: str
    file_name: str
    rel_path: str
    sha256: str
    size: int
    mtime: str
    status: str = "pending"      # pending | prompted | ingested | error
    prompt_file: str = ""
    response_file: str = ""
    ingested_at: str = ""
    error: str = ""

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "Document":
        known = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in data.items() if k in known})


@dataclass
class Risk:
    """Copilot 응답에서 뽑아낸 리스크 하나 (레지스트리 머지 전)."""

    title: str
    category: str = "기타"
    description: str = ""
    evidence: str = ""
    impact: int = 3
    likelihood: int = 3
    mitigation: str = ""
    confidence: str = "medium"

    @property
    def score(self) -> int:
        return int(self.impact) * int(self.likelihood)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "Risk":
        known = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in data.items() if k in known})


@dataclass
class Extract:
    """문서 1건에 대한 Copilot 분석 결과."""

    doc_id: str
    project: str
    file_name: str
    doc_title: str = ""
    doc_type: str = ""
    summary: str = ""
    key_points: list[str] = field(default_factory=list)
    risks: list[Risk] = field(default_factory=list)
    parsed_at: str = ""
    parser: str = ""
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        data = asdict(self)
        data["risks"] = [r.to_dict() if isinstance(r, Risk) else r for r in self.risks]
        return data

    @classmethod
    def from_dict(cls, data: dict) -> "Extract":
        known = {f.name for f in fields(cls)}
        payload = {k: v for k, v in data.items() if k in known}
        payload["risks"] = [Risk.from_dict(r) for r in payload.get("risks", [])]
        return cls(**payload)


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        backup = path.with_suffix(path.suffix + ".corrupt")
        path.replace(backup)
        print(f"  ! {path.name} 을 읽을 수 없어 {backup.name} 으로 옮기고 새로 시작합니다.")
        return default


def write_json(path: Path, payload: Any) -> None:
    """같은 디렉터리에 임시 파일로 쓰고 교체 — 중간에 끊겨도 원본이 안 깨진다."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, default=_dump),
        encoding="utf-8",
    )
    tmp.replace(path)
