"""3단계 실행: responses/*.md 를 읽어 extracts.json 으로."""

from __future__ import annotations

from dataclasses import dataclass, field

from .config import Config
from .models import Extract, read_json, write_json
from .parse import parse_response
from .scan import load_documents, save_documents
from .util import now_iso


@dataclass
class IngestReport:
    ok: list[str] = field(default_factory=list)
    failed: list[tuple[str, str, list[str]]] = field(default_factory=list)
    waiting: list[tuple[str, str]] = field(default_factory=list)
    warnings: list[tuple[str, str]] = field(default_factory=list)
    risks_found: int = 0

    def summary(self) -> str:
        lines = [
            f"성공 {len(self.ok)}건 (리스크 {self.risks_found}건 추출)"
            f" / 실패 {len(self.failed)}건 / 미입력 {len(self.waiting)}건",
        ]
        for name, message in self.warnings:
            lines.append(f"  ~ {name}: {message}")
        for name, file_name, errors in self.failed:
            lines.append(f"  ! 실패 {file_name} ({name})")
            for error in errors:
                lines.append(f"      - {error}")
        for name, file_name in self.waiting:
            lines.append(f"  · 대기 {file_name} ({name})")
        return "\n".join(lines)


def load_extracts(cfg: Config) -> dict[str, Extract]:
    raw = read_json(cfg.extracts_path, {"extracts": []})
    return {e["doc_id"]: Extract.from_dict(e) for e in raw.get("extracts", [])}


def save_extracts(cfg: Config, extracts: dict[str, Extract]) -> None:
    ordered = sorted(extracts.values(), key=lambda e: (e.project, e.file_name))
    write_json(cfg.extracts_path, {
        "updated_at": now_iso(),
        "extracts": [e.to_dict() for e in ordered],
    })


def ingest(cfg: Config, only: str | None = None, reparse: bool = False) -> IngestReport:
    cfg.ensure_dirs()
    docs = load_documents(cfg)
    extracts = load_extracts(cfg)
    report = IngestReport()

    for doc in sorted(docs.values(), key=lambda d: (d.project, d.file_name)):
        if only and only not in (doc.doc_id, doc.project, doc.file_name):
            continue
        if doc.status == "ingested" and not reparse and doc.doc_id in extracts:
            continue

        path = cfg.responses_dir / f"{doc.doc_id}.md"
        if not path.exists():
            report.waiting.append((doc.doc_id, doc.file_name))
            continue

        result = parse_response(path.read_text(encoding="utf-8"), doc, cfg)
        if not result.ok:
            if result.errors and "아직 붙여넣지 않음" in result.errors[0]:
                report.waiting.append((doc.doc_id, doc.file_name))
                continue
            doc.status = "error"
            doc.error = " / ".join(result.errors)
            report.failed.append((doc.doc_id, doc.file_name, result.errors))
            continue

        extracts[doc.doc_id] = result.extract
        doc.status = "ingested"
        doc.error = ""
        doc.ingested_at = now_iso()
        report.ok.append(doc.doc_id)
        report.risks_found += len(result.extract.risks)
        for message in result.warnings:
            report.warnings.append((doc.file_name, message))

    save_documents(cfg, docs)
    save_extracts(cfg, extracts)
    return report
