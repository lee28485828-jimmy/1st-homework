"""2단계: 문서별 Copilot 프롬프트 + 작업목록 생성.

사람이 하는 일은 딱 세 가지로 줄인다.
 1) work/worklist.md 를 열고 위에서부터 진행
 2) 해당 파일을 사내 Copilot에 첨부하고, prompts/<doc_id>.txt 의 내용을 붙여넣기
 3) Copilot 답변 전체를 responses/<doc_id>.md 에 붙여넣고 저장
"""

from __future__ import annotations

from pathlib import Path

from .config import Config
from .models import Document
from .scan import load_documents, save_documents
from .util import safe_name

STUB_MARKER = "<!-- 여기에 Copilot 답변 전체를 붙여넣고 저장하세요 (이 줄은 지워도 됩니다) -->"

PROMPT_TEMPLATE = """\
너는 품질보증(QA) 담당 엔지니어다. 첨부한 문서 1건을 읽고, 아래 지시대로만 답하라.

[대상 문서]
- 프로젝트: {project_label}
- 파일명: {file_name}
- 문서 ID: {doc_id}

[작업]
1) 문서의 핵심 내용을 요약한다.
2) 품질 관점의 리스크를 문서에 실제로 근거가 있는 것만 추출한다.

[리스크 추출 기준]
- 문서에 근거가 있는 것만 쓴다. 추측으로 리스크를 만들지 않는다.
- 다음을 특히 살펴본다: 미결 항목(TBD/협의중), 근거 없는 가정, 누락된 검증·시험,
  규격·사양 불일치, 승인/서명 누락, 일정 대비 무리한 범위, 단일 공급처 의존,
  변경 이력과 본문의 불일치, 수치 단위·허용공차 오류, 안전·인증 요구사항 누락.
- 리스크가 없으면 risks 를 빈 배열로 둔다. 억지로 채우지 않는다.
- impact(영향), likelihood(발생확률)은 각각 1~5 정수로 평가한다.
- category 는 반드시 다음 중 하나: {categories}
- confidence 는 high / medium / low 중 하나. 문서 근거가 약하면 low 로 한다.
- evidence 에는 근거 위치(페이지, 장·절 번호, 표 번호)나 짧은 인용을 넣는다.

[출력 형식]
설명이나 인사말 없이, 아래 JSON 하나만 ```json 코드블록 안에 출력한다.
키 이름과 구조를 절대 바꾸지 마라. 값은 모두 한국어로 쓴다.

```json
{{
  "doc_id": "{doc_id}",
  "doc_title": "문서의 공식 제목",
  "doc_type": "문서 종류 (예: 설계검토서, 시험성적서, 회의록, 사양서, 변경요청서)",
  "summary": "문서 핵심 내용 3~5문장. 무엇을 다루고, 결론이 무엇인지 포함.",
  "key_points": [
    "핵심 사실 또는 결정사항 1",
    "핵심 사실 또는 결정사항 2",
    "핵심 사실 또는 결정사항 3"
  ],
  "risks": [
    {{
      "title": "리스크를 25자 이내로 요약한 제목",
      "category": "설계",
      "description": "무엇이 왜 문제인지, 방치하면 어떤 결과가 생기는지 2~3문장",
      "evidence": "근거 위치 또는 문서 인용",
      "impact": 4,
      "likelihood": 3,
      "mitigation": "구체적인 권고 조치 1~2문장",
      "confidence": "high"
    }}
  ]
}}
```
"""


def build_prompt(cfg: Config, doc: Document) -> str:
    return PROMPT_TEMPLATE.format(
        project_label=cfg.project_label(doc.project),
        file_name=doc.file_name,
        doc_id=doc.doc_id,
        categories=" / ".join(cfg.categories),
    )


def prep(cfg: Config, force: bool = False) -> dict:
    """프롬프트 파일 / 응답 스텁 / 작업목록을 만든다."""
    cfg.ensure_dirs()
    docs = load_documents(cfg)

    targets = [
        doc for doc in docs.values()
        if force or doc.status in ("pending", "prompted", "error")
    ]
    targets.sort(key=lambda d: (d.project, d.file_name))

    created, reused = 0, 0
    for doc in targets:
        stem = f"{doc.doc_id}__{safe_name(Path(doc.file_name).stem, 40)}"
        prompt_path = cfg.prompts_dir / f"{stem}.txt"
        response_path = cfg.responses_dir / f"{doc.doc_id}.md"

        prompt_path.write_text(build_prompt(cfg, doc), encoding="utf-8")

        if response_path.exists() and response_path.read_text(encoding="utf-8").strip():
            reused += 1
        else:
            response_path.write_text(
                f"{STUB_MARKER}\n\n"
                f"<!-- 파일: {doc.rel_path} / 문서ID: {doc.doc_id} -->\n",
                encoding="utf-8",
            )
            created += 1

        doc.prompt_file = str(prompt_path.relative_to(cfg.root))
        doc.response_file = str(response_path.relative_to(cfg.root))
        if doc.status == "pending":
            doc.status = "prompted"

    save_documents(cfg, docs)
    worklist = _write_worklist(cfg, targets, docs)
    return {"targets": len(targets), "created": created, "reused": reused, "worklist": worklist}


def _write_worklist(cfg: Config, targets: list[Document], docs: dict[str, Document]) -> Path:
    done = [d for d in docs.values() if d.status == "ingested"]
    lines = [
        "# Copilot 분석 작업목록",
        "",
        f"- 처리 대기: **{len(targets)}건** / 완료: {len(done)}건",
        "",
        "## 진행 방법",
        "",
        "각 항목마다 아래 3단계를 반복합니다.",
        "",
        "1. `파일` 을 사내 Copilot 대화창에 **첨부**합니다.",
        "2. `프롬프트` 파일을 열어 **전체 복사 → Copilot에 붙여넣고 전송**합니다.",
        "3. Copilot 답변을 **전체 복사 → `응답` 파일에 붙여넣고 저장**합니다.",
        "",
        "전부 끝나면 터미널에서 `python qa.py ingest` 를 실행하세요.",
        "",
        "## 대기 목록",
        "",
    ]

    if not targets:
        lines.append("_처리할 문서가 없습니다._")
    current = None
    for doc in targets:
        if doc.project != current:
            current = doc.project
            lines += ["", f"### {cfg.project_label(doc.project)}", ""]
        lines += [
            f"- [ ] **{doc.file_name}**",
            f"  - 파일: `{(cfg.inbox / doc.rel_path)}`",
            f"  - 프롬프트: `{cfg.root / doc.prompt_file}`",
            f"  - 응답: `{cfg.root / doc.response_file}`",
        ]

    path = cfg.work / "worklist.md"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path
