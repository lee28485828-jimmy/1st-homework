# 문서 요약 · 품질 리스크 자동화

다운로드한 문서를 사내 Copilot으로 요약·리스크 분석하고,
그 결과를 **프로젝트별 1장 요약**과 **누적 Risk Registry**로 만들어 운영하는 도구입니다.

---

## 설계 요지

사내 Copilot은 보통 외부에서 파일을 첨부해 호출할 공개 API가 없습니다.
그래서 **"사람이 붙여넣는 구간"을 없애려 하지 않고, 파이프라인의 정식 단계로 만들었습니다.**
사람은 복붙만 하고, 그 앞뒤(파일 관리·파싱·누적·문서 생성)는 코드가 전부 책임집니다.

```
 inbox/프로젝트/파일   ─ scan ─▶  문서 인덱스 (내용 해시로 ID 부여)
                                      │
                                    prep
                                      ▼
                      work/prompts/*.txt  +  work/worklist.md
                                      │
                           [ 사람: Copilot에 첨부 → 프롬프트 붙여넣기 ]
                           [ 사람: 답변을 responses/<문서ID>.md 에 저장 ]
                                      │
                                   ingest ─▶  요약 + 리스크 구조화
                                      │
                                   merge  ─▶  누적 Risk Registry
                                      │            ▲
                                   report          │ sync (엑셀 수기 입력 되읽기)
                                      ▼            │
            out/risk_registry.xlsx ───────────────┘
            out/<프로젝트>_1장요약.docx
            out/dashboard.html
```

### 이 구조가 지키는 것

| 원칙 | 구현 |
|---|---|
| 파일명이 바뀌어도 같은 문서 | 문서 ID = 프로젝트 + 파일 **내용** SHA-256 |
| 같은 문서를 두 번 분석하지 않음 | 처리 상태를 인덱스에 기록, 중복 파일은 자동 무시 |
| Copilot 답변이 깨져도 버팀 | JSON → 문법 자동교정 → 마크다운 표, 3단 파서 |
| 리스크 ID가 안 바뀜 | 표현이 달라져도 유사도로 같은 리스크를 찾아 같은 ID에 머지 |
| 사람이 쓴 값이 안 날아감 | 담당자·상태·목표일·조치이력은 코드가 **절대** 덮어쓰지 않음 |
| 무슨 일이 있었는지 추적 | 모든 변경을 `data/history.csv` 에 기록 |

---

## 설치

```bash
pip install -r requirements.txt    # openpyxl, python-docx, PyYAML
```

Python 3.10 이상이면 됩니다. 인터넷 연결이나 외부 서비스는 쓰지 않습니다.

### 라이브러리를 설치할 수 없는 환경

사내 PC에서 `pip` 가 막혀 있어도 **표준 라이브러리만으로 동작합니다.**
없는 라이브러리에 해당하는 산출물만 건너뛰고 나머지는 그대로 만들어집니다.

| 라이브러리 | 없으면 | 대체 |
|---|---|---|
| PyYAML | 영향 없음 | 내장 `qaflow/minyaml.py` 가 config.yaml 을 읽음 |
| openpyxl | Excel 레지스트리 생성·역동기화 불가 | `data/registry.json` 과 HTML 대시보드로 운영 |
| python-docx | Word 1장 요약 불가 | HTML 대시보드로 대체 |

HTML 대시보드는 **항상** 만들어집니다.

### 사내 PC로 코드 옮기기

저장소 접근이 막혀 있으면 전체 소스를 텍스트 파일 하나로 묶어 옮길 수 있습니다.

```bash
python tools/make_bundle.py qa_setup.txt   # 묶기
python qa_setup.txt --list                 # 내용 확인 (풀지 않음)
python qa_setup.txt                        # 현재 폴더에 qa-automation/ 생성
```

내용이 평문이라 보안 검토 시 그대로 읽을 수 있고, 파일마다 해시를 비교해
옮기는 과정에서 깨지지 않았는지 확인합니다.

---

## 사용법

### 처음 한 번

```bash
mkdir ~/품질자동화 && cd ~/품질자동화
python /경로/qa-automation/qa.py init
```

`config.yaml` 과 작업 폴더(`inbox` `work` `data` `out`)가 만들어집니다.
**설정 파일이 있는 폴더가 작업공간**이므로, 프로젝트별로 작업공간을 따로 둘 수도 있습니다.

### 매 회차

**1. 파일 넣기** — `inbox` 아래에 프로젝트 폴더를 만들고 문서를 넣습니다. 폴더명이 곧 프로젝트명입니다.

```
inbox/
  차세대제어기/
    설계검토서_v2.pdf
    시험성적서.xlsx
  충전모듈/
    사양서_rev3.docx
```

**2. 스캔 & 프롬프트 생성**

```bash
python qa.py scan
python qa.py prep
```

**3. Copilot 작업** — `work/worklist.md` 를 열고 위에서부터 진행합니다. 문서 1건당:

1. 파일을 사내 Copilot 대화창에 **첨부**
2. `work/prompts/<문서ID>__<파일명>.txt` 를 **전체 복사 → 붙여넣고 전송**
3. 답변을 **전체 복사 → `work/responses/<문서ID>.md` 에 붙여넣고 저장**

> 답변을 코드블록째 통째로 복사하세요. 설명이 앞뒤에 붙어 있어도 파서가 알아서 걸러냅니다.

**4. 나머지는 한 번에**

```bash
python qa.py run
```

`sync → ingest → merge → report` 가 순서대로 돌고 `out/` 에 산출물 3종이 생깁니다.

### 운영 (2회차 이후)

엑셀에서 **노란색 컬럼**(담당자·상태·목표일·조치이력·비고·등급수동조정)을 채우고 저장한 뒤,
다음 회차에 그냥 `python qa.py run` 을 돌리면 됩니다.
`run` 이 먼저 엑셀을 되읽어 마스터에 반영하므로 **수기 입력이 덮어써지지 않습니다.**

```bash
python qa.py status     # 현황 한눈에 보기
python qa.py sync       # 엑셀 수기 입력만 먼저 반영
```

---

## 명령어

| 명령 | 하는 일 |
|---|---|
| `init` | 작업 폴더와 설정 파일 생성 |
| `scan` | inbox 스캔, 신규/중복/유실 파일 판정 |
| `prep` | 문서별 프롬프트와 작업목록 생성 |
| `ingest` | Copilot 응답 파싱 (`--reparse` 로 재파싱) |
| `merge` | 누적 Risk Registry 반영 |
| `sync` | 엑셀 수기 입력을 마스터로 되읽기 |
| `report` | 산출물 생성 (`--only excel\|word\|html`) |
| `run` | sync → ingest → merge → report |
| `link A B` | 중복 등록된 리스크 두 건 합치기 (B를 A로) |
| `status` | 문서·리스크 현황 |

---

## 산출물

**`out/risk_registry.xlsx`** — 누적 Risk Registry
필터·드롭다운·조건부서식이 들어간 운영용 시트. `요약` 시트에 프로젝트별 집계,
`변경이력` 시트에 전체 변경 기록이 함께 들어갑니다.

**`out/<프로젝트>_1장요약.docx`** — A4 정확히 1장
제목 / 현황 한 줄 / 문서 요약 / 주요 리스크 표 / 조치 필요사항.
문서 수가 늘면 요약 길이를 자동으로 줄여 1장을 유지합니다.

**`out/dashboard.html`** — 단일 파일 대시보드
외부 라이브러리를 쓰지 않아 파일 하나만 열면 사내망에서도 그대로 동작합니다.
필터 한 줄이 차트와 표에 동시에 적용되고, 다크 모드를 지원합니다.

**`data/`** — 마스터 데이터 (이게 원본입니다. 백업 대상)

| 파일 | 내용 |
|---|---|
| `documents.json` | 문서 인덱스와 처리 상태 |
| `extracts.json` | 문서별 요약 + 리스크 원본 |
| `registry.json` | 누적 Risk Registry 마스터 |
| `history.csv` | 전체 변경 이력 |

---

## 설정 (`config.yaml`)

| 항목 | 설명 |
|---|---|
| `severity.high_min` / `medium_min` | 등급 경계. 점수 = 영향(1~5) × 확률(1~5) |
| `matching.threshold` | 동일 리스크 판정 기준(0~1). 기본 0.60 |
| `matching.reopen_on_rematch` | 해소 처리한 리스크가 재검출되면 되살릴지 |
| `categories` / `status_values` | 분류·상태 목록 (프롬프트와 엑셀 드롭다운에 함께 반영) |
| `owners` | 담당자 드롭다운 목록 |
| `word.font` / `max_risks` | 1장 요약 서식과 리스크 표시 건수 |
| `project_name_map` | 폴더명과 다른 공식 프로젝트명 |

### `matching.threshold` 조정

- 같은 리스크가 **두 개로 갈라져 등록**되면 → 값을 낮춥니다 (0.55)
- 서로 다른 리스크가 **하나로 합쳐지면** → 값을 올립니다 (0.68)
- 이미 갈라진 두 건은 `python qa.py link <남길ID> <합칠ID>` 로 합칩니다.
  합친 기록이 남아 다음 회차에 다시 갈라지지 않습니다.

---

## 자주 겪는 상황

**"JSON도 표도 찾지 못했습니다"**
Copilot 답변을 코드블록 포함 전체 복사했는지 확인하세요. 다시 붙여넣고 `python qa.py ingest`.

**"응답의 doc_id가 파일과 다릅니다"**
다른 문서의 답변을 붙여넣은 경우입니다. 경고만 하고 진행하므로, 맞다면 무시해도 됩니다.

**Copilot이 매번 포맷을 조금씩 어긴다**
파서가 세 단계로 받아내므로 대부분 그대로 통과합니다. `ingest` 결과의 `~` 줄이
어떤 보정이 일어났는지 알려줍니다.

**엑셀을 편집했는데 반영이 안 된다**
`python qa.py sync` 를 먼저 돌리세요. `run` 은 이 단계를 자동으로 포함합니다.
엑셀 파일을 **닫은 뒤** 실행해야 합니다.

**리스크를 수동으로 추가하고 싶다**
엑셀에 직접 행을 추가하지 마세요(Risk ID가 없어 무시됩니다).
해당 내용을 문서로 만들어 inbox에 넣거나, `data/registry.json` 에 직접 추가합니다.

---

## 나중에 API로 바꾸려면

Copilot 연동이 가능해지면 바꿀 곳은 한 군데입니다.
`qaflow/prompts.py` 의 프롬프트를 그대로 API 요청으로 보내고, 응답 텍스트를
`work/responses/<문서ID>.md` 에 쓰기만 하면 나머지 단계는 손대지 않아도 됩니다.
파서(`qaflow/parse.py`)와 머지(`qaflow/registry.py`)는 입력이 어디서 왔는지 모릅니다.

---

## 테스트

```bash
python -m pytest tests -q
```

Copilot 없이 전체 흐름을 체험하려면:

```bash
python tools/make_sample.py ~/샘플작업공간
cd ~/샘플작업공간 && python /경로/qa-automation/qa.py run
```

샘플에는 **정상 JSON / 문법이 깨진 JSON / 마크다운 표** 세 가지 응답이 섞여 있어
파서가 실제로 버티는지 확인할 수 있습니다.
