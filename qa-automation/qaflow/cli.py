"""명령줄 인터페이스."""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path

from .config import Config
from .util import pad

BANNER = "문서 요약 · 품질 리스크 자동화"


def _line(char: str = "─", width: int = 64) -> str:
    return char * width


def _step(title: str) -> None:
    print(f"\n{title}\n{_line()}")


# --------------------------------------------------------------------------
def cmd_init(cfg: Config, args) -> int:
    # 지금 폴더에 설정이 없으면 기본 설정을 복사해 이 폴더를 작업공간으로 만든다
    local = Path.cwd() / "config.yaml"
    package_default = Path(__file__).resolve().parent.parent / "config.yaml"
    if not local.exists() and package_default.resolve() != local.resolve():
        local.write_text(package_default.read_text(encoding="utf-8"), encoding="utf-8")
        print(f"설정 파일을 만들었습니다: {local}")
        cfg = Config.load(local)
    cfg.ensure_dirs()
    # 안내문은 작업공간 루트에 둔다 (inbox 안에 두면 분석 대상 문서로 잡힌다)
    guide = cfg.root / "시작하기.txt"
    if not guide.exists():
        guide.write_text(
            "inbox 아래에 '프로젝트 폴더'를 만들고, 그 안에 문서 파일을 넣으세요.\n\n"
            "  inbox/\n"
            "    PRJ-A/\n"
            "      설계검토서_v2.pdf\n"
            "      시험성적서.xlsx\n"
            "    PRJ-B/\n"
            "      회의록_1120.docx\n\n"
            "폴더 이름이 그대로 프로젝트명이 됩니다.\n"
            "넣은 다음 `python qa.py scan` 을 실행하세요.\n",
            encoding="utf-8",
        )
    print(f"작업 폴더를 준비했습니다: {cfg.root}")
    for path in (cfg.inbox, cfg.work, cfg.data, cfg.out):
        print(f"  {path}")
    print(f"\n먼저 {cfg.inbox} 아래에 프로젝트 폴더를 만들고 파일을 넣으세요.")
    print("안내: " + str(guide))
    return 0


def cmd_scan(cfg: Config, args) -> int:
    from .scan import scan

    _step("1단계 · inbox 스캔")
    report = scan(cfg)
    print(report.summary())
    if report.added:
        print("\n다음: python qa.py prep")
    return 0


def cmd_prep(cfg: Config, args) -> int:
    from .prompts import prep

    _step("2단계 · Copilot 프롬프트 생성")
    result = prep(cfg, force=args.force)
    print(f"대상 {result['targets']}건 (응답파일 신규 {result['created']} / 기존유지 {result['reused']})")
    if result["targets"]:
        print(f"\n작업목록을 열어 순서대로 진행하세요:\n  {result['worklist']}")
        print("\n  1) 파일을 Copilot에 첨부")
        print("  2) prompts/ 의 프롬프트를 붙여넣고 전송")
        print("  3) 답변 전체를 responses/<문서ID>.md 에 붙여넣고 저장")
        print("\n끝나면: python qa.py run")
    else:
        print("프롬프트를 만들 대상이 없습니다. (python qa.py scan 먼저 실행)")
    return 0


def cmd_ingest(cfg: Config, args) -> int:
    from .ingest import ingest

    _step("3단계 · Copilot 응답 파싱")
    report = ingest(cfg, only=args.only, reparse=args.reparse)
    print(report.summary())
    return 1 if report.failed else 0


def cmd_merge(cfg: Config, args) -> int:
    from .registry import merge

    _step("4단계 · Risk Registry 누적 머지")
    print(merge(cfg).summary())
    return 0


def cmd_sync(cfg: Config, args) -> int:
    _step("엑셀 수정내용 가져오기")
    try:
        from .report_excel import sync_from_xlsx
    except ImportError as error:
        print(_missing(error))
        return 1
    print(sync_from_xlsx(cfg).summary())
    return 0


def cmd_link(cfg: Config, args) -> int:
    from .registry import link

    _step("중복 리스크 수동 병합")
    print(link(cfg, args.keep, args.duplicate))
    return 0


MISSING_LIB = {
    "openpyxl": "Excel 레지스트리를 만들려면 openpyxl 이 필요합니다  →  pip install openpyxl",
    "docx": "Word 1장 요약을 만들려면 python-docx 가 필요합니다  →  pip install python-docx",
}


def _missing(error: ImportError) -> str:
    name = (error.name or "").split(".")[0]
    return MISSING_LIB.get(name, f"필요한 라이브러리가 없습니다: {name}")


def cmd_report(cfg: Config, args) -> int:
    _step("5단계 · 산출물 생성")
    made: list[Path] = []
    skipped: list[str] = []

    if not args.only or args.only == "excel":
        try:
            from .report_excel import build_registry_xlsx
            result = build_registry_xlsx(cfg)
            print(f"  Excel  {result['path']}  ({result['rows']}건)")
            made.append(result["path"])
        except ImportError as error:
            skipped.append(_missing(error))

    if not args.only or args.only == "word":
        try:
            from .report_word import build_all
            for path in build_all(cfg):
                print(f"  Word   {path}")
                made.append(path)
        except ImportError as error:
            skipped.append(_missing(error))

    # HTML 대시보드는 표준 라이브러리만 쓰므로 항상 만들 수 있다
    if not args.only or args.only == "html":
        from .report_html import build_dashboard
        path = build_dashboard(cfg)
        print(f"  HTML   {path}")
        made.append(path)

    for message in skipped:
        print(f"  건너뜀 · {message}")
    if not made:
        print("생성된 산출물이 없습니다.")
    return 0


def cmd_run(cfg: Config, args) -> int:
    """응답 입력이 끝난 뒤 한 번에: sync → ingest → merge → report."""
    if cfg.registry_xlsx.exists() and not args.no_sync:
        _step("0단계 · 엑셀 수동 입력 반영")
        try:
            from .report_excel import sync_from_xlsx
            print(sync_from_xlsx(cfg).summary())
        except ImportError as error:
            print(f"건너뜀 · {_missing(error)}")

    code = cmd_ingest(cfg, argparse.Namespace(only=None, reparse=args.reparse))
    cmd_merge(cfg, args)
    cmd_report(cfg, argparse.Namespace(only=None))
    _step("완료")
    print(f"산출물 폴더: {cfg.out}")
    return code


def cmd_status(cfg: Config, args) -> int:
    from .ingest import load_extracts
    from .registry import effective_severity, load_registry
    from .scan import load_documents

    docs = load_documents(cfg)
    extracts = load_extracts(cfg)
    data = load_registry(cfg)
    risks = data["risks"]

    _step("현황")
    states = Counter(d.status for d in docs.values())
    print(f"문서 {len(docs)}건 "
          f"(대기 {states.get('pending', 0) + states.get('prompted', 0)} / "
          f"완료 {states.get('ingested', 0)} / 오류 {states.get('error', 0)})")

    projects = sorted({d.project for d in docs.values()} | {r["project"] for r in risks})
    widths = [24, 6, 6, 8, 5, 5, 5, 8]
    if projects:
        headers = ["프로젝트", "문서", "분석", "리스크", "상", "중", "하", "미해소"]
        print()
        print("".join(pad(h, w, "left" if i == 0 else "right")
                      for i, (h, w) in enumerate(zip(headers, widths))))
        print(_line())
    for project in projects:
        project_risks = [r for r in risks if r["project"] == project]
        counts = Counter(effective_severity(r, cfg) for r in project_risks)
        cells = [
            cfg.project_label(project),
            sum(1 for d in docs.values() if d.project == project),
            sum(1 for e in extracts.values() if e.project == project),
            len(project_risks),
            counts.get("상", 0), counts.get("중", 0), counts.get("하", 0),
            sum(1 for r in project_risks if r.get("status") not in ("해소", "기각")),
        ]
        print("".join(pad(c, w, "left" if i == 0 else "right")
                      for i, (c, w) in enumerate(zip(cells, widths))))

    pending = [d for d in docs.values() if d.status in ("pending", "prompted")]
    errors = [d for d in docs.values() if d.status == "error"]
    if pending:
        print(f"\n응답 대기 {len(pending)}건:")
        for doc in pending[:10]:
            print(f"  · [{doc.project}] {doc.file_name}")
        if len(pending) > 10:
            print(f"  … 외 {len(pending) - 10}건")
    if errors:
        print(f"\n파싱 실패 {len(errors)}건:")
        for doc in errors:
            print(f"  ! [{doc.project}] {doc.file_name} — {doc.error}")
    if data["runs"]:
        last = data["runs"][-1]
        print(f"\n최근 실행: {last['run_id']} ({last['at']}) "
              f"신규 {last['added']} / 갱신 {last['updated']}")
    return 0


# --------------------------------------------------------------------------
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="qa.py", description=BANNER)
    parser.add_argument("-c", "--config", help="설정 파일 경로 (기본: config.yaml)")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("init", help="작업 폴더 생성").set_defaults(func=cmd_init)
    sub.add_parser("scan", help="inbox 스캔 → 문서 인덱스").set_defaults(func=cmd_scan)

    prep = sub.add_parser("prep", help="프롬프트 + 작업목록 생성")
    prep.add_argument("--force", action="store_true", help="완료된 문서까지 다시 생성")
    prep.set_defaults(func=cmd_prep)

    ingest = sub.add_parser("ingest", help="Copilot 응답 파싱")
    ingest.add_argument("--only", help="특정 문서ID / 프로젝트 / 파일명만")
    ingest.add_argument("--reparse", action="store_true", help="이미 처리한 응답도 다시 파싱")
    ingest.set_defaults(func=cmd_ingest)

    sub.add_parser("merge", help="Risk Registry 누적 반영").set_defaults(func=cmd_merge)
    sub.add_parser("sync", help="엑셀에 손으로 쓴 내용 가져오기").set_defaults(func=cmd_sync)

    link = sub.add_parser("link", help="중복 등록된 리스크 두 건 합치기")
    link.add_argument("keep", help="남길 Risk ID")
    link.add_argument("duplicate", help="합쳐서 없앨 Risk ID")
    link.set_defaults(func=cmd_link)

    report = sub.add_parser("report", help="Excel / Word / HTML 생성")
    report.add_argument("--only", choices=["excel", "word", "html"], help="하나만 생성")
    report.set_defaults(func=cmd_report)

    run = sub.add_parser("run", help="sync → ingest → merge → report 한번에")
    run.add_argument("--reparse", action="store_true")
    run.add_argument("--no-sync", action="store_true", help="엑셀 역동기화 건너뛰기")
    run.set_defaults(func=cmd_run)

    sub.add_parser("status", help="현황 보기").set_defaults(func=cmd_status)
    return parser


def _safe_console() -> None:
    """한글 Windows 콘솔(cp949)에서 특수문자 때문에 죽지 않게 한다."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError):   # pragma: no cover - 환경에 따라 다름
            pass


def main(argv: list[str] | None = None) -> int:
    _safe_console()
    args = build_parser().parse_args(argv)
    cfg = Config.load(args.config)
    try:
        return args.func(cfg, args)
    except KeyboardInterrupt:
        print("\n중단했습니다.")
        return 130


if __name__ == "__main__":
    sys.exit(main())
