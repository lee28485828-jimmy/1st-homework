"""문서 요약 · 품질 리스크 자동화 파이프라인.

단계
----
scan    inbox/<프로젝트>/ 의 파일을 훑어 문서 ID(내용 해시) 부여
prep    문서별 Copilot 프롬프트와 작업목록 생성  ← 여기서 사람이 개입
ingest  붙여넣은 Copilot 응답을 파싱해 요약 + 리스크로 구조화
merge   누적 Risk Registry 에 머지 (ID 고정, 사람 입력 보존)
report  Excel 레지스트리 / 프로젝트별 Word 1장 요약 / HTML 대시보드
sync    엑셀에 손으로 쓴 담당자·상태·조치이력을 마스터로 되읽기
"""

__version__ = "0.1.0"
