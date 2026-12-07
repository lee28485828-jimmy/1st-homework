"""레지스트리 누적 관리 테스트 — 운영에서 제일 중요한 부분."""

from qaflow.ingest import save_extracts
from qaflow.models import Extract, Risk
from qaflow.registry import link, load_registry, merge
from qaflow.util import similarity


def _extract(doc_id="PRJ-A~aaaaaaaaaa", project="PRJ-A", file_name="설계검토서.pdf",
             risks=(), summary="문서 요약 내용이다."):
    return Extract(doc_id=doc_id, project=project, file_name=file_name,
                   summary=summary, risks=list(risks))


def _risk(title, category="설계", description="상세 내용이다.", impact=4, likelihood=4):
    return Risk(title=title, category=category, description=description,
                impact=impact, likelihood=likelihood, mitigation="대응 조치")


def _put(cfg, *extracts):
    save_extracts(cfg, {e.doc_id: e for e in extracts})


def test_신규_등록과_등급_산정(cfg):
    _put(cfg, _extract(risks=[_risk("방열 실측 미수행", impact=4, likelihood=4),
                              _risk("문서 오타", impact=1, likelihood=2)]))
    report = merge(cfg)
    assert len(report.added) == 2
    records = {r["title"]: r for r in load_registry(cfg)["risks"]}
    assert records["방열 실측 미수행"]["score"] == 16
    assert records["방열 실측 미수행"]["severity"] == "상"
    assert records["문서 오타"]["severity"] == "하"
    assert records["방열 실측 미수행"]["risk_id"].startswith("R-PRJA-")
    assert records["방열 실측 미수행"]["status"] == "신규"


def test_같은_데이터_재실행은_멱등(cfg):
    _put(cfg, _extract(risks=[_risk("방열 실측 미수행")]))
    merge(cfg)
    first = [r["risk_id"] for r in load_registry(cfg)["risks"]]
    report = merge(cfg)
    assert report.added == []
    assert [r["risk_id"] for r in load_registry(cfg)["risks"]] == first


def test_사람이_입력한_컬럼은_덮어쓰지_않는다(cfg):
    _put(cfg, _extract(risks=[_risk("방열 실측 미수행")]))
    merge(cfg)
    data = load_registry(cfg)
    record = data["risks"][0]
    record.update(owner="김품질", status="조치중", action_log="12/07 일정 확보",
                  due_date="2026-12-20", note="보고 대상")
    from qaflow.registry import save_registry
    save_registry(cfg, data)

    # Copilot이 내용을 조금 바꿔 말한 상태로 다시 머지
    _put(cfg, _extract(risks=[_risk("방열 실측이 수행되지 않음", description="새로운 설명이다.")]))
    merge(cfg)

    records = load_registry(cfg)["risks"]
    assert len(records) == 1, "같은 리스크인데 새로 등록됐다"
    assert records[0]["owner"] == "김품질"
    assert records[0]["status"] == "조치중"
    assert records[0]["action_log"] == "12/07 일정 확보"
    assert records[0]["description"] == "새로운 설명이다.", "기계 컬럼은 갱신돼야 한다"


def test_서로_다른_리스크는_합쳐지지_않는다(cfg):
    _put(cfg, _extract(risks=[
        _risk("방열 실측 미수행", category="검증/시험"),
        _risk("커넥터 규격 미확정", category="설계"),
        _risk("단일 공급처 의존", category="공급망"),
    ]))
    merge(cfg)
    assert len({r["risk_id"] for r in load_registry(cfg)["risks"]}) == 3


def test_프로젝트가_다르면_별도_관리(cfg):
    _put(cfg,
         _extract(doc_id="A~1", project="PRJ-A", risks=[_risk("방열 실측 미수행")]),
         _extract(doc_id="B~1", project="PRJ-B", risks=[_risk("방열 실측 미수행")]))
    merge(cfg)
    records = load_registry(cfg)["risks"]
    assert len(records) == 2
    assert {r["project"] for r in records} == {"PRJ-A", "PRJ-B"}


def test_해소_처리_후_재검출되면_되살린다(cfg):
    _put(cfg, _extract(risks=[_risk("방열 실측 미수행")]))
    merge(cfg)
    from qaflow.registry import save_registry
    data = load_registry(cfg)
    data["risks"][0]["status"] = "해소"
    save_registry(cfg, data)

    report = merge(cfg)
    record = load_registry(cfg)["risks"][0]
    assert record["status"] == "확인중"
    assert record["flag"] == "재검출"
    assert report.reopened


def test_재분석에서_사라진_리스크는_해소후보(cfg):
    _put(cfg, _extract(risks=[_risk("방열 실측 미수행"), _risk("커넥터 규격 미확정")]))
    merge(cfg)
    # 같은 문서를 다시 분석했는데 두 번째 리스크가 안 나온 상황
    _put(cfg, _extract(risks=[_risk("방열 실측 미수행")]))
    report = merge(cfg)
    records = {r["title"]: r for r in load_registry(cfg)["risks"]}
    assert records["커넥터 규격 미확정"]["flag"] == "해소후보"
    assert records["방열 실측 미수행"]["flag"] == ""
    assert len(report.stale) == 1


def test_여러_문서에서_같은_리스크가_나오면_출처가_쌓인다(cfg):
    _put(cfg,
         _extract(doc_id="A~1", file_name="설계검토서.pdf", risks=[_risk("방열 실측 미수행")]),
         _extract(doc_id="A~2", file_name="회의록.docx", risks=[_risk("방열 실측이 미수행 상태")]))
    merge(cfg)
    records = load_registry(cfg)["risks"]
    assert len(records) == 1, [r["title"] for r in records]
    assert records[0]["detect_count"] == 2
    assert "설계검토서.pdf" in records[0]["source_files"]
    assert "회의록.docx" in records[0]["source_files"]


def test_등급_수동조정이_우선한다(cfg):
    _put(cfg, _extract(risks=[_risk("문서 오타", impact=1, likelihood=1)]))
    merge(cfg)
    from qaflow.registry import effective_severity, save_registry
    data = load_registry(cfg)
    data["risks"][0]["severity_override"] = "상"
    save_registry(cfg, data)
    merge(cfg)
    record = load_registry(cfg)["risks"][0]
    assert record["severity"] == "하"
    assert effective_severity(record, cfg) == "상"


def test_수동_병합(cfg):
    _put(cfg, _extract(risks=[_risk("방열 실측 미수행"),
                              _risk("냉각 성능 검증 누락", category="검증/시험")]))
    merge(cfg)
    ids = sorted(r["risk_id"] for r in load_registry(cfg)["risks"])
    message = link(cfg, ids[0], ids[1])
    assert "합쳤습니다" in message
    records = load_registry(cfg)["risks"]
    assert len(records) == 1
    assert records[0]["risk_id"] == ids[0]

    # 병합한 뒤 다시 머지해도 갈라지지 않는다
    merge(cfg)
    assert len(load_registry(cfg)["risks"]) == 1


def test_병합_대상이_없으면_안내만(cfg):
    assert "찾을 수 없습니다" in link(cfg, "R-X-001", "R-X-002")


def test_변경이력이_쌓인다(cfg):
    _put(cfg, _extract(risks=[_risk("방열 실측 미수행", impact=3)]))
    merge(cfg)
    _put(cfg, _extract(risks=[_risk("방열 실측 미수행", impact=5)]))
    merge(cfg)
    rows = cfg.history_path.read_text(encoding="utf-8-sig").splitlines()
    assert any("신규등록" in row for row in rows)
    assert any("내용변경" in row and "impact" in row for row in rows)


def test_유사도_경계(cfg):
    # 같은 리스크의 표현 변화는 높게
    assert similarity("방열 설계 실측 검증 미수행", "방열 설계 실측 검증이 수행되지 않음") > 0.6
    assert similarity("고온 동작시험 2건 미수행", "고온 동작 시험 2건이 수행되지 않았음") > 0.6
    # 다른 리스크는 낮게
    assert similarity("방열 설계 실측 검증 미수행", "외부 커넥터 규격 미확정") < 0.45
    assert similarity("승인 서명 누락", "인증 적용 범위 불명확") < 0.45
