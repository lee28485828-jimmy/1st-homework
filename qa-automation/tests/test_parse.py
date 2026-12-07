"""파서 테스트 — 사람이 복붙하는 구간이라 '어긋난 입력'이 정상이다."""

import json

from qaflow.parse import parse_response

CLEAN = {
    "doc_id": "PRJ-A~abc1234567",
    "doc_title": "설계검토서",
    "doc_type": "설계검토서",
    "summary": "방열 설계가 해석만으로 검토되었다. 실측 검증이 남아 있다.",
    "key_points": ["방열 해석 완료", "실측 미수행"],
    "risks": [{
        "title": "방열 실측 미수행",
        "category": "검증/시험",
        "description": "해석만으로 판단해 양산 조건에서 초과 위험이 있다.",
        "evidence": "4.2절",
        "impact": 4,
        "likelihood": 4,
        "mitigation": "설계동결 전 실측 완료",
        "confidence": "high",
    }],
}


def test_정상_json_코드블록(cfg, doc):
    text = "분석 결과입니다.\n\n```json\n" + json.dumps(CLEAN, ensure_ascii=False) + "\n```"
    result = parse_response(text, doc, cfg)
    assert result.ok
    assert result.parser == "json-fence"
    assert result.extract.summary.startswith("방열 설계가")
    assert len(result.extract.risks) == 1
    assert result.extract.risks[0].score == 16


def test_코드블록_없는_맨_json(cfg, doc):
    result = parse_response(json.dumps(CLEAN, ensure_ascii=False), doc, cfg)
    assert result.ok
    assert result.parser.startswith("json")


def test_문법_깨진_json_자동교정(cfg, doc):
    text = """```json
{
  “doc_title”: “설계검토서”,
  “summary”: “방열 설계 검토 내용이다. 실측이 남아 있다.”,
  “risks”: [
    {
      “title”: “방열 실측 미수행”,
      “category”: “검증/시험”,
      “description”: “해석만으로 판단했다.”,
      “impact”: “4점”,
      “likelihood”: 4,   // 추정치
      “mitigation”: “실측 완료”,
    },
  ],
}
```"""
    result = parse_response(text, doc, cfg)
    assert result.ok, result.errors
    assert result.extract.risks[0].impact == 4
    assert any("자동 교정" in w for w in result.warnings)


def test_마크다운_표_폴백(cfg, doc):
    text = """## 문서 요약

설계검토 회의록이다. 단일 공급처 의존 문제가 제기되었다.

## 핵심 사항

- 단일 공급처 의존
- 대체품 검토 미착수

## 품질 리스크

| 분류 | 리스크 | 상세 내용 | 근거 | 영향 | 확률 | 대응방안 |
|---|---|---|---|---|---|---|
| 공급망 | 단일 공급처 의존 | 공급 중단 시 생산 정지 | 회의록 2항 | 5 | 3 | 2차 공급처 발굴 |
"""
    result = parse_response(text, doc, cfg)
    assert result.ok, result.errors
    assert result.parser == "markdown"
    assert result.extract.risks[0].category == "공급망"
    assert result.extract.risks[0].impact == 5
    assert result.extract.key_points == ["단일 공급처 의존", "대체품 검토 미착수"]


def test_리스크_없는_정상응답(cfg, doc):
    payload = dict(CLEAN, risks=[])
    result = parse_response("```json\n" + json.dumps(payload, ensure_ascii=False) + "\n```",
                            doc, cfg)
    assert result.ok
    assert result.extract.risks == []


def test_빈_응답은_미입력으로_처리(cfg, doc):
    result = parse_response("<!-- 여기에 Copilot 답변 전체를 붙여넣고 저장하세요 -->\n", doc, cfg)
    assert not result.ok
    assert "아직 붙여넣지 않음" in result.errors[0]


def test_요약이_없으면_실패(cfg, doc):
    payload = dict(CLEAN)
    payload["summary"] = ""
    result = parse_response("```json\n" + json.dumps(payload, ensure_ascii=False) + "\n```",
                            doc, cfg)
    assert not result.ok
    assert any("summary" in e for e in result.errors)


def test_다른_문서의_응답을_붙이면_경고(cfg, doc):
    payload = dict(CLEAN, doc_id="PRJ-B~zzzzzzzzzz")
    result = parse_response("```json\n" + json.dumps(payload, ensure_ascii=False) + "\n```",
                            doc, cfg)
    assert result.ok
    assert any("doc_id" in w for w in result.warnings)


def test_알_수_없는_분류는_기타로(cfg, doc):
    payload = dict(CLEAN)
    payload["risks"] = [dict(CLEAN["risks"][0], category="무언가이상한분류")]
    result = parse_response("```json\n" + json.dumps(payload, ensure_ascii=False) + "\n```",
                            doc, cfg)
    assert result.ok
    assert result.extract.risks[0].category == "기타"


def test_영향도_범위를_벗어나면_보정(cfg, doc):
    payload = dict(CLEAN)
    payload["risks"] = [dict(CLEAN["risks"][0], impact=9, likelihood=-2)]
    result = parse_response("```json\n" + json.dumps(payload, ensure_ascii=False) + "\n```",
                            doc, cfg)
    assert result.extract.risks[0].impact == 5
    assert result.extract.risks[0].likelihood == 1


def test_설명만_있고_구조가_없으면_실패(cfg, doc):
    result = parse_response("문서를 분석했습니다. 특별한 리스크는 없어 보입니다.", doc, cfg)
    assert not result.ok
