"""설정 로딩."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

try:                                  # 사내 PC에 PyYAML 이 없을 수 있다
    import yaml
except ImportError:                   # pragma: no cover - 설치 환경에 따라 갈림
    from . import minyaml as yaml     # config.yaml 문법의 부분집합만 읽는 대체 파서

DEFAULTS: dict[str, Any] = {
    "paths": {"inbox": "inbox", "work": "work", "data": "data", "out": "out"},
    "file_types": [
        ".pdf", ".docx", ".doc", ".xlsx", ".xls", ".pptx", ".ppt",
        ".hwp", ".hwpx", ".txt", ".md", ".csv",
    ],
    "severity": {"high_min": 15, "medium_min": 8},
    "matching": {"threshold": 0.72, "reopen_on_rematch": True},
    "human_fields": ["owner", "status", "due_date", "action_log", "severity_override", "note"],
    "categories": [
        "설계", "공정", "부품/자재", "검증/시험", "문서화",
        "일정", "공급망", "규제/인증", "안전", "기타",
    ],
    "status_values": ["신규", "확인중", "조치중", "해소", "보류", "기각"],
    "owners": [],
    "word": {"font": "바탕체", "font_size": 9.5, "max_risks": 6},
    "project_name_map": {},
}


def _deep_merge(base: dict, override: dict) -> dict:
    out = dict(base)
    for key, value in (override or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], value)
        elif value is not None:
            out[key] = value
    return out


@dataclass
class Config:
    root: Path
    raw: dict[str, Any] = field(default_factory=dict)

    #: 설정 파일이 있는 폴더가 곧 '작업공간'이 된다.
    #: 현재 폴더에 config.yaml 이 있으면 그 폴더를, 없으면 코드가 설치된 폴더를 쓴다.
    @classmethod
    def load(cls, path: str | Path | None = None, root: str | Path | None = None) -> "Config":
        package_root = Path(__file__).resolve().parent.parent
        if path:
            cfg_path = Path(path).resolve()
        else:
            candidates = [Path.cwd() / "config.yaml", package_root / "config.yaml"]
            cfg_path = next((c for c in candidates if c.exists()), candidates[-1])
        root_path = Path(root).resolve() if root else cfg_path.parent
        data: dict[str, Any] = {}
        if cfg_path.exists():
            data = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
        return cls(root=root_path, raw=_deep_merge(DEFAULTS, data))

    # --- 경로 ---
    def _path(self, key: str) -> Path:
        value = Path(self.raw["paths"][key])
        return value if value.is_absolute() else self.root / value

    @property
    def inbox(self) -> Path:
        return self._path("inbox")

    @property
    def work(self) -> Path:
        return self._path("work")

    @property
    def data(self) -> Path:
        return self._path("data")

    @property
    def out(self) -> Path:
        return self._path("out")

    @property
    def prompts_dir(self) -> Path:
        return self.work / "prompts"

    @property
    def responses_dir(self) -> Path:
        return self.work / "responses"

    @property
    def documents_path(self) -> Path:
        return self.data / "documents.json"

    @property
    def extracts_path(self) -> Path:
        return self.data / "extracts.json"

    @property
    def registry_path(self) -> Path:
        return self.data / "registry.json"

    @property
    def history_path(self) -> Path:
        return self.data / "history.csv"

    @property
    def registry_xlsx(self) -> Path:
        return self.out / "risk_registry.xlsx"

    # --- 값 ---
    @property
    def file_types(self) -> set[str]:
        return {str(ext).lower() for ext in self.raw["file_types"]}

    @property
    def categories(self) -> list[str]:
        return list(self.raw["categories"])

    @property
    def status_values(self) -> list[str]:
        return list(self.raw["status_values"])

    @property
    def human_fields(self) -> list[str]:
        return list(self.raw["human_fields"])

    @property
    def owners(self) -> list[str]:
        return [str(o) for o in (self.raw.get("owners") or [])]

    @property
    def match_threshold(self) -> float:
        return float(self.raw["matching"]["threshold"])

    @property
    def reopen_on_rematch(self) -> bool:
        return bool(self.raw["matching"]["reopen_on_rematch"])

    def severity_of(self, score: int) -> str:
        sev = self.raw["severity"]
        if score >= int(sev["high_min"]):
            return "상"
        if score >= int(sev["medium_min"]):
            return "중"
        return "하"

    def project_label(self, project: str) -> str:
        return str(self.raw.get("project_name_map", {}).get(project, project))

    def ensure_dirs(self) -> None:
        for path in (self.inbox, self.work, self.prompts_dir, self.responses_dir,
                     self.data, self.out):
            path.mkdir(parents=True, exist_ok=True)
