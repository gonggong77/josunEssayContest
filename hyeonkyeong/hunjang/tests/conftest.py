import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "mlops"))


import pytest  # noqa: E402

from hunjang import korean_tools  # noqa: E402


@pytest.fixture(autouse=True)
def _mock_spellcheck(monkeypatch):
    """시험은 늘 목업 맞춤법으로(.env 에 바른 AI 키가 있는 컴퓨터에서도 결과가 같게)."""
    monkeypatch.setattr(korean_tools, "_env", lambda name: None)
