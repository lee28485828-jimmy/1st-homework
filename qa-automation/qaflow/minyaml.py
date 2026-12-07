"""PyYAML 이 없는 환경을 위한 최소 YAML 파서.

사내 PC에서 pip 설치가 막혀 있어도 config.yaml 을 읽을 수 있게 하려는 용도다.
이 프로젝트의 config.yaml 이 쓰는 문법만 지원한다.

    key: value          스칼라 (문자열 / 숫자 / true·false / 빈 값)
    key:                중첩 매핑 (들여쓰기)
      sub: value
    key:                문자열 목록
      - item
    key: {}             빈 매핑
    # 주석              줄 전체 주석 / 값 뒤 주석

탭 들여쓰기, 여러 줄 문자열, 앵커, 중첩 목록 등은 지원하지 않는다.
그런 문법이 보이면 그대로 두지 않고 오류를 낸다 (조용히 틀린 값을 쓰는 것보다 낫다).
"""

from __future__ import annotations

import re

_INLINE_COMMENT = re.compile(r"\s+#.*$")


class MiniYamlError(ValueError):
    """지원하지 않는 문법을 만났을 때."""


def _strip_comment(line: str) -> str:
    if line.lstrip().startswith("#"):
        return ""
    return _INLINE_COMMENT.sub("", line).rstrip()


def _scalar(raw: str):
    text = raw.strip()
    if not text:
        return None
    if text in ("{}", "[]"):
        return {} if text == "{}" else []
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'":
        return text[1:-1]
    low = text.lower()
    if low in ("true", "yes", "on"):
        return True
    if low in ("false", "no", "off"):
        return False
    if low in ("null", "~"):
        return None
    try:
        return int(text)
    except ValueError:
        pass
    try:
        return float(text)
    except ValueError:
        pass
    return text


def _indent_of(line: str) -> int:
    if "\t" in line[: len(line) - len(line.lstrip())]:
        raise MiniYamlError("탭 들여쓰기는 지원하지 않습니다. 공백을 사용하세요.")
    return len(line) - len(line.lstrip(" "))


def _parse_block(lines: list[tuple[int, int, str]], start: int, indent: int):
    """(다음 줄 번호, 값) 을 돌려준다. lines 는 (원본줄번호, 들여쓰기, 내용)."""
    index = start
    if index < len(lines) and lines[index][2].lstrip().startswith("- "):
        items = []
        while index < len(lines):
            line_no, level, text = lines[index]
            if level != indent or not text.lstrip().startswith("- "):
                break
            items.append(_scalar(text.lstrip()[2:]))
            index += 1
        return index, items

    mapping: dict = {}
    while index < len(lines):
        line_no, level, text = lines[index]
        if level < indent:
            break
        if level > indent:
            raise MiniYamlError(f"{line_no}번째 줄: 들여쓰기가 맞지 않습니다.")
        stripped = text.strip()
        if ":" not in stripped:
            raise MiniYamlError(f"{line_no}번째 줄: '키: 값' 형식이 아닙니다 → {stripped!r}")
        key, _, rest = stripped.partition(":")
        key = key.strip().strip("\"'")
        index += 1
        if rest.strip():
            mapping[key] = _scalar(rest)
            continue
        # 값이 다음 줄부터 (중첩 매핑 또는 목록)
        if index < len(lines) and lines[index][1] > indent:
            index, mapping[key] = _parse_block(lines, index, lines[index][1])
        else:
            mapping[key] = None
    return index, mapping


def safe_load(text: str) -> dict:
    lines: list[tuple[int, int, str]] = []
    for line_no, raw in enumerate(text.splitlines(), start=1):
        cleaned = _strip_comment(raw)
        if not cleaned.strip():
            continue
        if cleaned.lstrip().startswith(("&", "*", "<<", "---", "...")):
            raise MiniYamlError(f"{line_no}번째 줄: 지원하지 않는 YAML 문법입니다.")
        lines.append((line_no, _indent_of(cleaned), cleaned))
    if not lines:
        return {}
    index, value = _parse_block(lines, 0, lines[0][1])
    if index != len(lines):
        raise MiniYamlError(f"{lines[index][0]}번째 줄부터 읽지 못했습니다.")
    return value if isinstance(value, dict) else {}
