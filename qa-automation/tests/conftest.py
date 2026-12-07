import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from qaflow.config import Config  # noqa: E402
from qaflow.models import Document  # noqa: E402


@pytest.fixture()
def cfg(tmp_path: Path) -> Config:
    shutil.copy(ROOT / "config.yaml", tmp_path / "config.yaml")
    config = Config.load(tmp_path / "config.yaml")
    config.ensure_dirs()
    return config


@pytest.fixture()
def doc() -> Document:
    return Document(
        doc_id="PRJ-A~abc1234567",
        project="PRJ-A",
        file_name="설계검토서.pdf",
        rel_path="PRJ-A/설계검토서.pdf",
        sha256="abc1234567" + "0" * 54,
        size=1024,
        mtime="2026-12-01 09:00:00",
    )
