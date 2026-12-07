"""스캔 → 프롬프트 → 파싱 → 머지 → 산출물까지 전체 흐름 테스트."""

import json

from openpyxl import load_workbook

from qaflow.ingest import ingest
from qaflow.prompts import prep
from qaflow.registry import load_registry, merge
from qaflow.report_excel import build_registry_xlsx, sync_from_xlsx
from qaflow.report_html import build_dashboard
from qaflow.report_word import build_all
from qaflow.scan import load_documents, scan
from qaflow.util import file_sha256, make_doc_id

RESPONSE = {
    "doc_title": "설계검토서 v2",
    "doc_type": "설계검토서",
    "summary": "제어기 설계 변경 내용을 검토했다. 방열 실측 검증이 남아 있다.",
    "key_points": ["전원부 변경 승인", "방열 실측 미수행"],
    "risks": [
        {"title": "방열 실측 검증 미수행", "category": "검증/시험",
         "description": "해석만으로 판단해 양산 조건에서 온도 초과 위험이 있다.",
         "evidence": "4.2절", "impact": 4, "likelihood": 4,
         "mitigation": "설계동결 전 실측 완료", "confidence": "high"},
        {"title": "커넥터 규격 미확정", "category": "설계",
         "description": "TBD 상태로 하네스 설계를 확정할 수 없다.",
         "evidence": "3.1절", "impact": 3, "likelihood": 2,
         "mitigation": "11월 말까지 규격 확정", "confidence": "medium"},
    ],
}


def _make_inbox(cfg, project="PRJ-A", name="설계검토서_v2.txt"):
    folder = cfg.inbox / project
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.write_text("설계검토서 본문\n", encoding="utf-8")
    return path


def test_전체_흐름(cfg):
    path = _make_inbox(cfg)

    report = scan(cfg)
    assert len(report.added) == 1
    doc_id = report.added[0].doc_id
    assert doc_id == make_doc_id("PRJ-A", file_sha256(path))

    result = prep(cfg)
    assert result["targets"] == 1
    prompt_files = list(cfg.prompts_dir.glob("*.txt"))
    assert len(prompt_files) == 1
    prompt = prompt_files[0].read_text(encoding="utf-8")
    assert doc_id in prompt and "설계검토서_v2.txt" in prompt
    assert (cfg.work / "worklist.md").exists()

    # 응답을 아직 안 붙여넣은 상태
    waiting = ingest(cfg)
    assert waiting.waiting and not waiting.ok

    (cfg.responses_dir / f"{doc_id}.md").write_text(
        "```json\n" + json.dumps(dict(RESPONSE, doc_id=doc_id), ensure_ascii=False) + "\n```",
        encoding="utf-8")

    ingested = ingest(cfg)
    assert len(ingested.ok) == 1
    assert ingested.risks_found == 2
    assert load_documents(cfg)[doc_id].status == "ingested"

    merged = merge(cfg)
    assert len(merged.added) == 2

    excel = build_registry_xlsx(cfg)
    assert excel["path"].exists() and excel["rows"] == 2
    words = build_all(cfg)
    assert len(words) == 1 and words[0].exists()
    html = build_dashboard(cfg)
    assert html.exists()
    body = html.read_text(encoding="utf-8")
    assert "방열 실측 검증 미수행" in body
    assert "__DATA_JSON__" not in body


def test_내용이_같으면_파일명이_바뀌어도_같은_문서(cfg):
    path = _make_inbox(cfg, name="설계검토서_v2.txt")
    first = scan(cfg).added[0].doc_id
    path.rename(path.parent / "설계검토서_최종.txt")
    report = scan(cfg)
    assert not report.added
    docs = load_documents(cfg)
    assert docs[first].file_name == "설계검토서_최종.txt"


def test_내용이_바뀌면_새_문서(cfg):
    path = _make_inbox(cfg)
    first = scan(cfg).added[0].doc_id
    path.write_text("개정된 본문\n", encoding="utf-8")
    report = scan(cfg)
    assert len(report.added) == 1
    assert report.added[0].doc_id != first


def test_같은_내용_파일이_두_개면_중복_무시(cfg):
    _make_inbox(cfg, name="설계검토서_v2.txt")
    _make_inbox(cfg, name="설계검토서_v2_사본.txt")
    report = scan(cfg)
    assert len(report.added) == 1
    assert len(report.duplicates) == 1


def test_프로젝트_폴더_밖_파일은_미분류(cfg):
    (cfg.inbox / "떠돌이문서.txt").write_text("본문\n", encoding="utf-8")
    report = scan(cfg)
    assert report.root_files
    assert report.added[0].project == "_미분류"


def test_엑셀_왕복_후에도_사람_입력_유지(cfg):
    path = _make_inbox(cfg)
    doc_id = scan(cfg).added[0].doc_id
    (cfg.responses_dir / f"{doc_id}.md").write_text(
        "```json\n" + json.dumps(dict(RESPONSE, doc_id=doc_id), ensure_ascii=False) + "\n```",
        encoding="utf-8")
    ingest(cfg)
    merge(cfg)
    build_registry_xlsx(cfg)

    book = load_workbook(cfg.registry_xlsx)
    sheet = book["Risk Registry"]
    headers = {cell.value: cell.column for cell in sheet[2]}
    sheet.cell(row=3, column=headers["담당자"], value="김품질")
    sheet.cell(row=3, column=headers["상태"], value="조치중")
    book.save(cfg.registry_xlsx)

    assert sync_from_xlsx(cfg).changes
    merge(cfg)
    build_registry_xlsx(cfg)

    record = next(r for r in load_registry(cfg)["risks"] if r["owner"])
    assert record["owner"] == "김품질" and record["status"] == "조치중"

    reopened = load_workbook(cfg.registry_xlsx)["Risk Registry"]
    values = [reopened.cell(row=r, column=headers["담당자"]).value
              for r in range(3, 3 + 2)]
    assert "김품질" in values
    assert path.exists()
