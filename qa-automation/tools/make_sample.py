#!/usr/bin/env python3
"""샘플 작업공간 생성기 — Copilot 없이 파이프라인 전체를 시험해 볼 때 사용.

    python tools/make_sample.py /경로/샘플          # 샘플 inbox + 가짜 Copilot 응답 생성
    cd /경로/샘플 && python /경로/qa-automation/qa.py scan && ... run

일부러 '정상 JSON', '문법이 깨진 JSON', '마크다운 표' 세 가지 형태를 섞어
파서가 실제로 버티는지 확인할 수 있게 만들어 두었다.
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from qaflow.config import Config          # noqa: E402
from qaflow.scan import scan              # noqa: E402
from qaflow.prompts import prep           # noqa: E402
from qaflow.util import make_doc_id, file_sha256  # noqa: E402

FILES = {
    "PRJ-A": {
        "설계검토서_v2.txt": "차세대 제어기 설계검토서 v2. 방열 설계 미검증, 커넥터 규격 TBD.",
        "시험성적서_1차.txt": "1차 신뢰성 시험 결과. 고온시험 2건 미수행, 진동시험 합격.",
        "회의록_1120.txt": "11/20 설계검토 회의록. 부품 단일 공급처 이슈 논의.",
    },
    "PRJ-B": {
        "사양서_rev3.txt": "충전 모듈 사양서 rev3. 허용공차 표기 불일치 지적.",
        "변경요청서_CR-07.txt": "CR-07 변경요청. 승인 서명 누락 상태로 접수됨.",
    },
}

# 정상 JSON 응답
RESP_JSON = {
    "설계검토서_v2.txt": {
        "doc_title": "차세대 제어기 설계검토서 (v2)",
        "doc_type": "설계검토서",
        "summary": "차세대 제어기의 전원부·제어부 설계 변경 내용을 검토한 문서다. "
                   "방열 설계는 해석만 수행되었고 실측 검증이 남아 있다. "
                   "외부 커넥터 규격은 협의 중(TBD)으로 확정되지 않았다. "
                   "검토 결론은 조건부 승인이다.",
        "key_points": ["전원부 회로 변경 승인", "방열 해석값 ΔT 18K (실측 미수행)",
                       "외부 커넥터 규격 TBD"],
        "risks": [
            {"title": "방열 설계 실측 검증 미수행", "category": "검증/시험",
             "description": "해석 결과만으로 방열 성능을 판단하고 있어 양산 조건에서 "
                            "온도 상승이 기준을 초과할 수 있다. 재설계 시 일정 지연이 발생한다.",
             "evidence": "4.2절 방열 해석 결과, 표 4-3", "impact": 4, "likelihood": 4,
             "mitigation": "시제품 고온 실측 시험을 설계동결 전에 완료할 것",
             "confidence": "high"},
            {"title": "외부 커넥터 규격 미확정(TBD)", "category": "설계",
             "description": "커넥터 규격이 TBD 상태로 남아 하네스 설계와 조립 공정 "
                            "설계를 확정할 수 없다.",
             "evidence": "3.1절 인터페이스 정의, TBD 표기", "impact": 3, "likelihood": 4,
             "mitigation": "11월 말까지 규격 확정 후 인터페이스 문서 개정",
             "confidence": "high"},
        ],
    },
    "사양서_rev3.txt": {
        "doc_title": "충전 모듈 사양서 rev3",
        "doc_type": "사양서",
        "summary": "충전 모듈의 전기적·기계적 요구사항을 정의한 사양서다. "
                   "본문과 부록의 허용공차 표기가 서로 다르게 기재되어 있다. "
                   "인증 요구사항은 참조 규격만 적혀 있고 적용 범위가 불명확하다.",
        "key_points": ["정격 출력 7.4kW", "본문 ±0.5mm / 부록 ±0.2mm 상충"],
        "risks": [
            {"title": "허용공차 표기 본문-부록 불일치", "category": "문서화",
             "description": "본문은 ±0.5mm, 부록은 ±0.2mm로 기재되어 있어 가공 업체가 "
                            "어느 기준을 적용할지 알 수 없다. 수입검사 기준도 흔들린다.",
             "evidence": "5.2절 vs 부록 A 표 A-1", "impact": 4, "likelihood": 5,
             "mitigation": "설계팀 확인 후 사양서 즉시 개정, 업체 통보",
             "confidence": "high"},
            {"title": "인증 적용 범위 불명확", "category": "규제/인증",
             "description": "참조 규격만 명시되어 어떤 시험 항목이 필수인지 판단할 수 없다.",
             "evidence": "7장 인증 요구사항", "impact": 3, "likelihood": 3,
             "mitigation": "인증기관 사전 협의로 적용 항목 확정", "confidence": "medium"},
        ],
    },
}

# JSON이지만 문법이 깨진 응답 (후행 콤마 + 스마트쿼트 + "4점" 표기)
RESP_BROKEN = """\
문서를 분석했습니다. 결과는 아래와 같습니다.

```json
{
  “doc_title”: “1차 신뢰성 시험 성적서”,
  “doc_type”: “시험성적서”,
  “summary”: “1차 신뢰성 시험 결과를 정리한 성적서다. 진동시험은 합격했으나 고온 동작시험 2건이 미수행 상태로 남아 있다. 미수행 항목에 대한 재시험 일정은 기재되어 있지 않다.”,
  “key_points”: [“진동시험 합격”, “고온 동작시험 2건 미수행”],
  “risks”: [
    {
      “title”: “고온 동작시험 2건 미수행”,
      “category”: “검증/시험”,
      “description”: “고온 조건에서의 동작 검증이 누락되어 하절기 현장 불량 발생 위험이 있다. 양산 승인 근거가 불완전하다.”,
      “evidence”: “시험 항목표 3-2, 미수행 표기”,
      “impact”: “4점”,
      “likelihood”: 3,
      “mitigation”: “재시험 일정을 수립하고 양산 승인 전 완료”,
      “confidence”: “high”,
    },
  ],
}
```
"""

# JSON을 아예 안 준 응답 (마크다운 표)
RESP_MARKDOWN = """\
## 문서 요약

11월 20일 설계검토 회의록이다. 제어기용 핵심 반도체가 단일 공급처에 의존하고 있다는
문제가 제기되었고, 대체품 검토는 아직 착수되지 않았다. 일정 영향은 미평가 상태다.

## 핵심 사항

- 핵심 반도체 단일 공급처 의존
- 대체품 검토 미착수
- 차기 회의에서 재논의 예정

## 품질 리스크

| 분류 | 리스크 | 상세 내용 | 근거 | 영향 | 확률 | 대응방안 |
|---|---|---|---|---|---|---|
| 공급망 | 핵심 반도체 단일 공급처 의존 | 공급 중단 시 생산이 전면 정지되며 대체 설계에 3개월 이상 소요된다. | 회의록 2항 | 5 | 3 | 2차 공급처 발굴 및 대체품 검증 착수 |
| 일정 | 대체품 검토 미착수 | 착수 지연이 길어질수록 양산 일정에 직접 영향을 준다. | 회의록 3항 | 3 | 4 | 담당자 지정 후 2주 내 검토 계획 수립 |
"""

RESP_EMPTY_RISK = """\
```json
{
  "doc_title": "변경요청서 CR-07",
  "doc_type": "변경요청서",
  "summary": "충전 모듈 하우징 형상 변경 요청서다. 변경 사유와 영향 범위는 기재되어 있으나 승인 서명란이 비어 있는 상태로 접수되었다.",
  "key_points": ["하우징 리브 두께 변경", "승인 서명 누락"],
  "risks": [
    {
      "title": "승인 서명 없이 변경 접수",
      "category": "문서화",
      "description": "정식 승인 없이 변경이 반영되면 형상관리가 깨지고 추후 책임 소재를 확인할 수 없다.",
      "evidence": "표지 승인란 공란",
      "impact": 3,
      "likelihood": 4,
      "mitigation": "승인 절차 완료 후 재접수, 미승인 변경 반영 금지",
      "confidence": "high"
    }
  ]
}
```
"""


def main(target: str) -> int:
    root = Path(target).resolve()
    if root.exists() and any(root.iterdir()):
        answer = input(f"{root} 안의 내용을 지우고 다시 만들까요? [y/N] ")
        if answer.strip().lower() != "y":
            print("취소했습니다.")
            return 1
        shutil.rmtree(root)
    root.mkdir(parents=True, exist_ok=True)

    source_config = Path(__file__).resolve().parent.parent / "config.yaml"
    shutil.copy(source_config, root / "config.yaml")
    cfg = Config.load(root / "config.yaml", root=root)
    cfg.ensure_dirs()

    for project, files in FILES.items():
        folder = cfg.inbox / project
        folder.mkdir(parents=True, exist_ok=True)
        for name, body in files.items():
            (folder / name).write_text(body + "\n", encoding="utf-8")

    print(scan(cfg).summary())
    prep(cfg)

    # 가짜 Copilot 응답 채우기
    written = 0
    for project, files in FILES.items():
        for name in files:
            path = cfg.inbox / project / name
            doc_id = make_doc_id(project, file_sha256(path))
            if name in RESP_JSON:
                payload = dict(RESP_JSON[name], doc_id=doc_id)
                body = "```json\n" + json.dumps(payload, ensure_ascii=False, indent=2) + "\n```\n"
            elif name == "시험성적서_1차.txt":
                body = RESP_BROKEN
            elif name == "회의록_1120.txt":
                body = RESP_MARKDOWN
            else:
                body = RESP_EMPTY_RISK
            (cfg.responses_dir / f"{doc_id}.md").write_text(body, encoding="utf-8")
            written += 1

    print(f"\n가짜 Copilot 응답 {written}건을 넣었습니다.")
    print(f"\n이제 아래를 실행하세요:\n  cd {root}\n  python {Path(__file__).resolve().parent.parent / 'qa.py'} run")
    return 0


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(2)
    sys.exit(main(sys.argv[1]))
