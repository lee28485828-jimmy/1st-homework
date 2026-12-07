#!/usr/bin/env python3
"""전체 소스를 '텍스트 파일 하나'로 묶는다 (사내 PC 반입용).

    python tools/make_bundle.py qa_setup.txt

만들어진 파일은 그 자체가 설치 스크립트다. 사내 PC에서:

    python qa_setup.txt

하면 현재 폴더에 qa-automation/ 전체가 풀린다.
파일 내용은 평문으로 들어가므로 보안 검토 시 그대로 읽을 수 있다.
"""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MARKER = "#@@BUNDLE-START@@"
FILE_MARK = "#@@FILE@@"

INCLUDE = [
    "qa.py",
    "config.yaml",
    "requirements.txt",
    "README.md",
    ".gitignore",
    "qaflow/__init__.py",
    "qaflow/config.py",
    "qaflow/minyaml.py",
    "qaflow/models.py",
    "qaflow/util.py",
    "qaflow/scan.py",
    "qaflow/prompts.py",
    "qaflow/parse.py",
    "qaflow/ingest.py",
    "qaflow/registry.py",
    "qaflow/report_excel.py",
    "qaflow/report_word.py",
    "qaflow/report_html.py",
    "qaflow/cli.py",
    "tools/make_sample.py",
    "tools/make_bundle.py",
    "tests/conftest.py",
    "tests/test_parse.py",
    "tests/test_registry.py",
    "tests/test_pipeline.py",
]

INSTALLER = '''#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""문서 요약 · 품질 리스크 자동화 — 설치 파일 (소스 전체가 이 파일 안에 들어 있습니다)

사용법
------
    python qa_setup.txt              현재 폴더에 qa-automation/ 을 풉니다
    python qa_setup.txt C:\\\\도구     지정한 폴더에 풉니다
    python qa_setup.txt --list       무엇이 들어 있는지만 봅니다 (풀지 않음)

이 파일 아래쪽은 전부 소스 코드 원문입니다. 메모장으로 열어 그대로 읽을 수 있습니다.
외부에서 무엇을 내려받거나 설치하지 않으며, 네트워크를 쓰지 않습니다.
"""

import hashlib
import sys
from pathlib import Path

MARKER = "#@@BUNDLE-START@@"
FILE_MARK = "#@@FILE@@"


def read_bundle():
    """이 파일 자신을 읽는다. 데이터 줄은 모두 '#' 로 시작하므로 파이썬은 무시한다."""
    source = Path(__file__).read_text(encoding="utf-8").splitlines()
    try:
        start = next(i for i, line in enumerate(source) if line.startswith(MARKER))
    except StopIteration:
        sys.exit("이 파일에서 소스 데이터를 찾지 못했습니다. 파일이 손상된 것 같습니다.")

    files, path, buffer, expected = [], None, [], None
    for line in source[start + 1:]:
        if line.startswith(FILE_MARK):
            if path is not None:
                files.append((path, "\\n".join(buffer), expected))
            parts = line[len(FILE_MARK):].strip().split(" ")
            path, expected, buffer = parts[0], parts[1], []
        elif path is not None and line.startswith("#"):
            buffer.append(line[1:])
    if path is not None:
        files.append((path, "\\n".join(buffer), expected))
    return files


def main():
    args = [a for a in sys.argv[1:] if a != "--list"]
    listing = "--list" in sys.argv[1:]
    files = read_bundle()

    if listing:
        print(f"{len(files)}개 파일:")
        for path, body, _ in files:
            print(f"  {path:<34} {len(body.encode('utf-8')):>7,} bytes")
        return 0

    target = Path(args[0]).resolve() if args else Path.cwd() / "qa-automation"
    if target.exists() and any(target.iterdir()):
        answer = input(f"{target} 폴더가 이미 있습니다. 덮어쓸까요? [y/N] ")
        if answer.strip().lower() != "y":
            print("취소했습니다.")
            return 1

    broken = []
    for path, body, expected in files:
        out = target / path
        out.parent.mkdir(parents=True, exist_ok=True)
        text = body if body.endswith("\\n") else body + "\\n"
        out.write_text(text, encoding="utf-8", newline="\\n")
        actual = hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]
        if expected and actual != expected:
            broken.append(path)

    print(f"{len(files)}개 파일을 풀었습니다: {target}")
    if broken:
        print("\\n! 내용이 손상된 파일이 있습니다 (복사 중 줄바꿈이 바뀐 것 같습니다):")
        for path in broken:
            print(f"    {path}")
        print("  파일을 메일/메신저로 다시 받아 주세요.")
        return 1

    print()
    print("다음 순서로 진행하세요.")
    print()
    print("  1) 라이브러리 설치 (가능하면)")
    print("       pip install openpyxl python-docx PyYAML")
    print("     설치가 막혀 있어도 HTML 대시보드까지는 그대로 동작합니다.")
    print()
    print("  2) 잘 도는지 확인")
    print(f"       cd {target}")
    print("       python -m pytest tests -q          (pytest 가 있으면)")
    print("       python tools/make_sample.py ..\\\\샘플작업공간")
    print()
    print("  3) 실제 작업공간 만들기")
    print("       mkdir 품질자동화 && cd 품질자동화")
    print(f"       python {target / 'qa.py'} init")
    print()
    print("  자세한 사용법은 README.md 를 보세요.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
'''


def main(destination: str) -> int:
    chunks = [
        INSTALLER.rstrip("\n"), "", MARKER,
        "# 아래는 소스 원문입니다. 모든 줄이 주석(#)이라 파이썬은 실행하지 않습니다.",
        "# 읽으실 때는 각 줄 맨 앞의 # 한 글자만 빼고 보시면 됩니다.",
    ]
    total = 0
    for relative in INCLUDE:
        path = ROOT / relative
        if not path.exists():
            print(f"! 빠진 파일: {relative}")
            return 1
        body = path.read_text(encoding="utf-8")
        text = body if body.endswith("\n") else body + "\n"
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]
        chunks.append(f"{FILE_MARK} {relative} {digest}")
        # 모든 줄을 주석으로 만든다 → 따옴표·역슬래시를 escape 할 필요가 없다
        chunks.extend("#" + line for line in text.rstrip("\n").split("\n"))
        total += len(text.encode("utf-8"))

    out = Path(destination).resolve()
    out.write_text("\n".join(chunks) + "\n", encoding="utf-8", newline="\n")
    size = out.stat().st_size
    print(f"{len(INCLUDE)}개 파일 / 원본 {total:,} bytes → {out} ({size:,} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "qa_setup.txt"))
