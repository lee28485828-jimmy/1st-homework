"""1단계: inbox 스캔 → 문서 인덱스 구축.

폴더 구조:  inbox/<프로젝트명>/<파일들>
파일 내용 해시로 문서 ID를 만들기 때문에
 - 파일명을 바꿔도 같은 문서로 인식하고
 - 내용이 바뀌면 새 문서(새 버전)로 잡힌다.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .config import Config
from .models import Document, read_json, write_json
from .util import file_sha256, make_doc_id

UNCLASSIFIED = "_미분류"


@dataclass
class ScanReport:
    added: list[Document]
    unchanged: int
    duplicates: list[tuple[str, str]]   # (중복 파일, 원본 파일)
    missing: list[str]                  # 인덱스엔 있으나 파일이 사라진 것
    skipped: list[str]                  # 확장자 제외
    root_files: list[str]               # 프로젝트 폴더 밖에 놓인 파일

    def summary(self) -> str:
        lines = [
            f"신규 {len(self.added)}건 / 기존 {self.unchanged}건"
            f" / 중복 {len(self.duplicates)}건 / 유실 {len(self.missing)}건",
        ]
        for doc in self.added:
            lines.append(f"  + [{doc.project}] {doc.file_name}  ({doc.doc_id})")
        for dup, original in self.duplicates:
            lines.append(f"  = 중복 무시: {dup}  (동일내용: {original})")
        for path in self.root_files:
            lines.append(f"  ! 프로젝트 폴더 밖: {path} → '{UNCLASSIFIED}' 로 분류")
        for path in self.skipped:
            lines.append(f"  - 대상 아님: {path}")
        for doc_id in self.missing:
            lines.append(f"  ! 원본 파일 사라짐: {doc_id} (인덱스는 유지)")
        return "\n".join(lines)


def load_documents(cfg: Config) -> dict[str, Document]:
    raw = read_json(cfg.documents_path, {"documents": []})
    return {d["doc_id"]: Document.from_dict(d) for d in raw.get("documents", [])}


def save_documents(cfg: Config, docs: dict[str, Document]) -> None:
    ordered = sorted(docs.values(), key=lambda d: (d.project, d.file_name))
    write_json(cfg.documents_path, {
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "documents": [d.to_dict() for d in ordered],
    })


def scan(cfg: Config) -> ScanReport:
    cfg.ensure_dirs()
    docs = load_documents(cfg)
    added: list[Document] = []
    duplicates: list[tuple[str, str]] = []
    skipped: list[str] = []
    root_files: list[str] = []
    seen_ids: set[str] = set()
    unchanged = 0

    for path in sorted(cfg.inbox.rglob("*")):
        if not path.is_file() or path.name.startswith((".", "~$")):
            continue
        rel = path.relative_to(cfg.inbox)
        if path.suffix.lower() not in cfg.file_types:
            skipped.append(str(rel))
            continue

        if len(rel.parts) == 1:
            project = UNCLASSIFIED
            root_files.append(str(rel))
        else:
            project = rel.parts[0]

        sha = file_sha256(path)
        doc_id = make_doc_id(project, sha)

        # 이번 스캔에서 이미 본 내용 → 같은 문서의 사본이므로 한 번만 처리한다
        if doc_id in seen_ids:
            duplicates.append((str(rel), docs[doc_id].rel_path))
            continue
        seen_ids.add(doc_id)

        if doc_id in docs:
            existing = docs[doc_id]
            # 같은 내용인데 파일명/경로만 바뀐 경우 갱신
            existing.file_name = path.name
            existing.rel_path = str(rel)
            unchanged += 1
            continue

        doc = Document(
            doc_id=doc_id,
            project=project,
            file_name=path.name,
            rel_path=str(rel),
            sha256=sha,
            size=path.stat().st_size,
            mtime=datetime.fromtimestamp(path.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
        )
        docs[doc_id] = doc
        added.append(doc)

    missing = [
        doc_id for doc_id, doc in docs.items()
        if doc_id not in seen_ids and not (cfg.inbox / doc.rel_path).exists()
    ]

    save_documents(cfg, docs)
    return ScanReport(added, unchanged, duplicates, missing, skipped, root_files)
