"""4단계: 추출 결과를 누적 Risk Registry 에 머지.

이 모듈의 원칙 두 가지:
 1) 리스크 ID 는 한 번 부여되면 바뀌지 않는다.
    다음 실행에서 Copilot이 같은 리스크를 조금 다른 문장으로 말해도
    유사도로 동일 리스크를 찾아 같은 ID 에 붙인다.
 2) 사람이 채운 컬럼(담당자/상태/목표일/조치이력/비고/등급수동조정)은
    코드가 절대 덮어쓰지 않는다.
"""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass, field

from .config import Config
from .models import Extract, read_json, write_json
from .util import fingerprint, now_iso, run_id as make_run_id, similarity, today

MACHINE_FIELDS = (
    "title", "category", "description", "evidence",
    "impact", "likelihood", "mitigation", "confidence",
)

FLAG_REDETECTED = "재검출"
FLAG_STALE = "해소후보"


@dataclass
class MergeReport:
    run_id: str = ""
    added: list[dict] = field(default_factory=list)
    updated: list[tuple[str, list[str]]] = field(default_factory=list)
    unchanged: int = 0
    reopened: list[str] = field(default_factory=list)
    stale: list[str] = field(default_factory=list)

    def summary(self) -> str:
        lines = [
            f"[{self.run_id}] 신규 {len(self.added)}건 / 갱신 {len(self.updated)}건 "
            f"/ 변동없음 {self.unchanged}건 / 재검출 {len(self.reopened)}건 "
            f"/ 해소후보 {len(self.stale)}건",
        ]
        for record in self.added:
            lines.append(
                f"  + {record['risk_id']} [{record['severity']}] {record['title']}"
            )
        for risk_id, changed in self.updated:
            lines.append(f"  ~ {risk_id} 갱신: {', '.join(changed)}")
        for risk_id in self.reopened:
            lines.append(f"  ! {risk_id} 해소 처리됐는데 다시 검출 → 상태 되돌림")
        for risk_id in self.stale:
            lines.append(f"  · {risk_id} 최신 분석에서 미검출 → 해소 여부 확인 필요")
        return "\n".join(lines)


def _project_code(project: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9가-힣]", "", project).upper()
    return (cleaned or "PRJ")[:8]


def load_registry(cfg: Config) -> dict:
    data = read_json(cfg.registry_path, {})
    data.setdefault("version", 1)
    data.setdefault("risks", [])
    data.setdefault("runs", [])
    data.setdefault("seq", {})
    return data


def save_registry(cfg: Config, data: dict) -> None:
    data["updated_at"] = now_iso()
    write_json(cfg.registry_path, data)


def effective_severity(record: dict, cfg: Config) -> str:
    override = str(record.get("severity_override") or "").strip()
    if override:
        return override
    return cfg.severity_of(int(record.get("score") or 0))


def _recompute(record: dict, cfg: Config) -> None:
    record["score"] = int(record.get("impact") or 0) * int(record.get("likelihood") or 0)
    record["severity"] = cfg.severity_of(record["score"])
    record["severity_effective"] = effective_severity(record, cfg)
    record["source_files"] = ", ".join(
        dict.fromkeys(doc.get("file_name", "") for doc in record.get("source_docs", []))
    )
    # 이 리스크를 검출한 서로 다른 문서의 수 (재실행해도 값이 튀지 않는다)
    record["detect_count"] = len(record.get("source_docs", []))


#: 제목이 이 정도도 안 닮았으면 상세 내용이 비슷해도 다른 리스크로 본다.
TITLE_GATE = 0.45


def _match_score(risk, record: dict) -> tuple[float, float]:
    """(최종점수, 제목유사도). 상세 내용은 점수를 올려줄 뿐 끌어내리지 않는다."""
    title = similarity(risk.title, record.get("title", ""))
    body = similarity(risk.description, record.get("description", ""))
    score = max(title, title * 0.55 + body * 0.45)
    if record.get("category") == risk.category:
        score += 0.03
    return min(score, 1.0), title


def _find_match(risk, candidates: list[dict], threshold: float,
                project: str) -> dict | None:
    target_fp = fingerprint(project, risk.title, risk.category)
    for record in candidates:
        if target_fp == record.get("fingerprint") or \
                target_fp in record.get("extra_fingerprints", []):
            return record
    best, best_score = None, 0.0
    for record in candidates:
        score, title_score = _match_score(risk, record)
        if title_score < TITLE_GATE:
            continue
        if score > best_score:
            best, best_score = record, score
    return best if best_score >= threshold else None


def merge(cfg: Config, extracts: dict[str, Extract] | None = None) -> MergeReport:
    """extracts.json 전체를 레지스트리에 반영한다 (멱등: 여러 번 돌려도 같은 결과)."""
    from .ingest import load_extracts

    if extracts is None:
        extracts = load_extracts(cfg)

    data = load_registry(cfg)
    risks: list[dict] = data["risks"]
    seq: dict = data["seq"]
    report = MergeReport(run_id=make_run_id())
    history: list[dict] = []
    stamp = today()

    by_project: dict[str, list[dict]] = {}
    for record in risks:
        by_project.setdefault(record["project"], []).append(record)

    processed_docs = set()
    matched_ids: set[str] = set()

    for extract in sorted(extracts.values(), key=lambda e: (e.project, e.file_name)):
        processed_docs.add(extract.doc_id)
        candidates = by_project.setdefault(extract.project, [])

        for risk in extract.risks:
            match = _find_match(risk, candidates, cfg.match_threshold, extract.project)
            source = {"doc_id": extract.doc_id, "file_name": extract.file_name}

            if match is None:
                index = int(seq.get(extract.project, 0)) + 1
                seq[extract.project] = index
                record = {
                    "risk_id": f"R-{_project_code(extract.project)}-{index:03d}",
                    "project": extract.project,
                    "fingerprint": fingerprint(extract.project, risk.title, risk.category),
                    "owner": "",
                    "status": cfg.status_values[0],
                    "due_date": "",
                    "action_log": "",
                    "severity_override": "",
                    "note": "",
                    "flag": "",
                    "source_docs": [source],
                    "first_seen": stamp,
                    "last_seen": stamp,
                    "first_seen_run": report.run_id,
                    "last_seen_run": report.run_id,
                }
                record.update({key: getattr(risk, key) for key in MACHINE_FIELDS})
                _recompute(record, cfg)
                risks.append(record)
                candidates.append(record)
                matched_ids.add(record["risk_id"])
                report.added.append(record)
                history.append({
                    "run_id": report.run_id, "at": now_iso(),
                    "risk_id": record["risk_id"], "project": record["project"],
                    "change": "신규등록", "field": "",
                    "before": "", "after": record["title"],
                })
                continue

            # --- 기존 리스크 갱신 (사람 컬럼은 건드리지 않음) ---
            matched_ids.add(match["risk_id"])
            changed: list[str] = []
            for key in MACHINE_FIELDS:
                new_value = getattr(risk, key)
                old_value = match.get(key)
                if key in ("description", "evidence", "mitigation") and old_value and not new_value:
                    continue  # 새 응답이 비었으면 기존 내용을 지우지 않는다
                if old_value != new_value:
                    changed.append(key)
                    history.append({
                        "run_id": report.run_id, "at": now_iso(),
                        "risk_id": match["risk_id"], "project": match["project"],
                        "change": "내용변경", "field": key,
                        "before": str(old_value), "after": str(new_value),
                    })
                    match[key] = new_value

            if not any(d["doc_id"] == extract.doc_id for d in match["source_docs"]):
                match["source_docs"].append(source)
                changed.append("출처추가")

            match["last_seen"] = stamp
            match["last_seen_run"] = report.run_id
            match["flag"] = ""
            match["fingerprint"] = fingerprint(match["project"], match["title"], match["category"])

            if cfg.reopen_on_rematch and match.get("status") in ("해소", "기각"):
                history.append({
                    "run_id": report.run_id, "at": now_iso(),
                    "risk_id": match["risk_id"], "project": match["project"],
                    "change": "재검출", "field": "status",
                    "before": match["status"], "after": "확인중",
                })
                match["status"] = "확인중"
                match["flag"] = FLAG_REDETECTED
                report.reopened.append(match["risk_id"])

            _recompute(match, cfg)
            if changed:
                report.updated.append((match["risk_id"], changed))
            else:
                report.unchanged += 1

    # 재분석된 문서에서만 나왔던 리스크가 이번엔 안 나왔다면 '해소후보'로 표시
    for record in risks:
        if record["risk_id"] in matched_ids:
            continue
        docs = {d["doc_id"] for d in record.get("source_docs", [])}
        if not docs or not docs.issubset(processed_docs):
            continue
        if record.get("status") in ("해소", "기각") or record.get("flag") == FLAG_STALE:
            continue
        record["flag"] = FLAG_STALE
        report.stale.append(record["risk_id"])
        history.append({
            "run_id": report.run_id, "at": now_iso(),
            "risk_id": record["risk_id"], "project": record["project"],
            "change": "미검출", "field": "flag", "before": "", "after": FLAG_STALE,
        })

    for record in risks:
        _recompute(record, cfg)

    data["runs"].append({
        "run_id": report.run_id,
        "at": now_iso(),
        "documents": len(extracts),
        "added": len(report.added),
        "updated": len(report.updated),
        "reopened": len(report.reopened),
        "stale": len(report.stale),
    })
    save_registry(cfg, data)
    _append_history(cfg, history)
    return report


def _append_history(cfg: Config, rows: list[dict]) -> None:
    if not rows:
        return
    columns = ["run_id", "at", "risk_id", "project", "change", "field", "before", "after"]
    new_file = not cfg.history_path.exists()
    cfg.history_path.parent.mkdir(parents=True, exist_ok=True)
    with open(cfg.history_path, "a", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        if new_file:
            writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, "") for key in columns})


def link(cfg: Config, keep_id: str, dup_id: str) -> str:
    """중복으로 따로 등록된 두 건을 손으로 합친다.

    자동 매칭은 완벽할 수 없으므로, 운영자가 바로잡을 수 있는 통로를 둔다.
    합친 쪽의 지문을 남기는 쪽에 기억시켜 두어서, 다음 실행에도 다시 갈라지지 않는다.
    """
    data = load_registry(cfg)
    index = {r["risk_id"]: r for r in data["risks"]}
    keep, dup = index.get(keep_id), index.get(dup_id)
    if keep is None or dup is None:
        missing = [i for i in (keep_id, dup_id) if i not in index]
        return f"해당 Risk ID 를 찾을 수 없습니다: {', '.join(missing)}"
    if keep_id == dup_id:
        return "같은 ID 끼리는 합칠 수 없습니다."
    if keep["project"] != dup["project"]:
        return (f"프로젝트가 서로 다릅니다 ({keep['project']} / {dup['project']}). "
                "다른 프로젝트의 리스크는 합치지 않습니다.")

    known = {d["doc_id"] for d in keep.get("source_docs", [])}
    for doc in dup.get("source_docs", []):
        if doc["doc_id"] not in known:
            keep.setdefault("source_docs", []).append(doc)

    # 남길 쪽이 비어 있는 사람 컬럼만 합칠 쪽에서 가져온다
    for key in cfg.human_fields:
        if not str(keep.get(key) or "").strip() and str(dup.get(key) or "").strip():
            keep[key] = dup[key]

    fingerprints = set(keep.get("extra_fingerprints", []))
    fingerprints.add(dup.get("fingerprint", ""))
    fingerprints.update(dup.get("extra_fingerprints", []))
    keep["extra_fingerprints"] = sorted(f for f in fingerprints if f)
    keep["first_seen"] = min(keep.get("first_seen", ""), dup.get("first_seen", "")) \
        or keep.get("first_seen", "")
    keep["last_seen"] = max(keep.get("last_seen", ""), dup.get("last_seen", ""))

    data["risks"] = [r for r in data["risks"] if r["risk_id"] != dup_id]
    data.setdefault("aliases", {})[dup_id] = keep_id
    _recompute(keep, cfg)
    save_registry(cfg, data)
    _append_history(cfg, [{
        "run_id": make_run_id(), "at": now_iso(), "risk_id": keep_id,
        "project": keep["project"], "change": "수동병합", "field": "risk_id",
        "before": dup_id, "after": keep_id,
    }])
    return (f"{dup_id} 을 {keep_id} 에 합쳤습니다. "
            f"({keep_id}: 출처 {len(keep['source_docs'])}건)\n"
            "엑셀을 다시 만들려면 `python qa.py report` 를 실행하세요.")


def sorted_risks(cfg: Config, data: dict | None = None) -> list[dict]:
    """등급 → 점수 → ID 순 정렬."""
    data = data or load_registry(cfg)
    order = {"상": 0, "중": 1, "하": 2}
    return sorted(
        data["risks"],
        key=lambda r: (
            r.get("project", ""),
            order.get(effective_severity(r, cfg), 3),
            -int(r.get("score") or 0),
            r.get("risk_id", ""),
        ),
    )
