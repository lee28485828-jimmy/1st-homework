#!/usr/bin/env python3
"""문서 요약 · 품질 리스크 자동화 진입점.

사용법:
    python qa.py init      # 폴더 준비
    python qa.py scan      # inbox 스캔
    python qa.py prep      # Copilot 프롬프트 생성
    python qa.py run       # 응답 파싱 → 레지스트리 머지 → 산출물 생성
    python qa.py status    # 현황
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from qaflow.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
