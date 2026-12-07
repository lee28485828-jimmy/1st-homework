"""ID 생성, 텍스트 정규화, 유사도."""

from __future__ import annotations

import hashlib
import re
import unicodedata
from datetime import datetime
from difflib import SequenceMatcher
from pathlib import Path

_PUNCT = re.compile(r"[^\w\s가-힣]", re.UNICODE)
_WS = re.compile(r"\s+")
_SAFE = re.compile(r"[^\w가-힣.\-]+", re.UNICODE)

# 유사도 계산에서 빼는 상투어.
# 기술 용어(검증, 시험, 수행 등)는 리스크를 구분하는 핵심 단서이므로 빼지 않는다.
STOPWORDS = {
    "및", "등", "관련", "대한", "대해", "경우", "통한", "따른", "위한", "있는",
    "리스크", "위험", "이슈", "사항",
    "the", "a", "an", "of", "and", "to", "for", "is", "in", "on", "with",
}


def now_iso() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def today() -> str:
    return datetime.now().strftime("%Y-%m-%d")


def run_id() -> str:
    return datetime.now().strftime("%Y%m%d-%H%M%S")


def file_sha256(path: Path, chunk: int = 1 << 20) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while True:
            block = handle.read(chunk)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


def safe_name(text: str, limit: int = 60) -> str:
    cleaned = _SAFE.sub("_", unicodedata.normalize("NFC", text)).strip("_")
    return (cleaned or "unnamed")[:limit]


def make_doc_id(project: str, sha: str) -> str:
    """문서 ID = 프로젝트 + 내용 해시. 파일명이 바뀌어도 같은 문서로 인식된다."""
    return f"{safe_name(project, 16)}~{sha[:10]}"


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", str(text or "")).lower()
    text = _PUNCT.sub(" ", text)
    return _WS.sub(" ", text).strip()


def tokens(text: str) -> set[str]:
    return {t for t in normalize(text).split() if len(t) > 1 and t not in STOPWORDS}


def jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _bigrams(text: str) -> set[str]:
    compact = normalize(text).replace(" ", "")
    return {compact[i:i + 2] for i in range(len(compact) - 1)}


def _dice(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return 2 * len(a & b) / (len(a) + len(b))


def _token_pair_score(x: str, y: str) -> float:
    """한국어는 어미가 붙어 변형되므로 '같은 단어'를 느슨하게 본다.

    예: 검증 ↔ 검증이, 미수행 ↔ 수행되지
    """
    if x == y:
        return 1.0
    if len(x) >= 2 and len(y) >= 2 and (x.startswith(y) or y.startswith(x)):
        return 0.9
    return _dice(_bigrams(x), _bigrams(y))


def soft_token_overlap(a: str, b: str) -> float:
    """어미 변화를 견디는 양방향 토큰 겹침도."""
    ta, tb = sorted(tokens(a)), sorted(tokens(b))
    if not ta or not tb:
        return 0.0
    forward = sum(max(_token_pair_score(x, y) for y in tb) for x in ta)
    backward = sum(max(_token_pair_score(y, x) for x in ta) for y in tb)
    return (forward + backward) / (len(ta) + len(tb))


def similarity(a: str, b: str) -> float:
    """제목/본문 유사도.

    세 가지 척도를 섞는다.
      - 문자열 편집 유사도 (어순 변화에 강함)
      - 느슨한 토큰 겹침 (어미 변화에 강함)
      - 음절 bigram (조사 삽입·삭제에 강함)
    """
    na, nb = normalize(a), normalize(b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    scores = sorted(
        (
            SequenceMatcher(None, na, nb).ratio(),
            soft_token_overlap(a, b),
            _dice(_bigrams(a), _bigrams(b)),
        ),
        reverse=True,
    )
    return scores[0] * 0.6 + scores[1] * 0.3 + scores[2] * 0.1


def fingerprint(project: str, title: str, category: str) -> str:
    key = f"{normalize(project)}|{normalize(category)}|{' '.join(sorted(tokens(title)))}"
    return hashlib.sha1(key.encode("utf-8")).hexdigest()[:12]


def clamp_int(value, low: int = 1, high: int = 5, default: int = 3) -> int:
    try:
        number = int(round(float(str(value).strip())))
    except (TypeError, ValueError):
        return default
    return max(low, min(high, number))


def display_width(text: str) -> int:
    """터미널에서 차지하는 칸 수. 한글·한자는 두 칸을 차지한다."""
    return sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in str(text))


def pad(text: str, width: int, align: str = "left") -> str:
    """한글이 섞여도 표가 어긋나지 않게 맞춘다."""
    text = str(text)
    while display_width(text) > width and text:
        text = text[:-1]
    space = " " * max(width - display_width(text), 0)
    return space + text if align == "right" else text + space


def truncate(text: str, limit: int) -> str:
    text = str(text or "").strip()
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"
