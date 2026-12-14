"""hayoung 단위 시험 공통 설정: 모델·네트워크 없이 돌린다.

실행(저장소 루트에서): python -m pytest hayoung/tests -q
"""
import os, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent          # hayoung/
for p in (ROOT / "memo", ROOT / "question_gen", ROOT / "question_gen" / "ft", ROOT / "server"):
    sys.path.insert(0, str(p))

# 시험 중 위키백과·Claude 사용 기록 파일을 실제 서버 파일과 섞지 않는다
_tmp = tempfile.mkdtemp(prefix="hayoung_test_")
os.environ.setdefault("MEMO_WIKI_CACHE", os.path.join(_tmp, "wiki_cache.json"))
os.environ.setdefault("MEMO_WIKI_PAGES", os.path.join(_tmp, "wiki_pages"))
os.environ.setdefault("MEMO_CLAUDE_USAGE", os.path.join(_tmp, "claude_usage.json"))
os.environ["KOREAN_TOOLS_DIR"] = os.path.join(_tmp, "no_tools")  # 사전 도구 없이(시험마다 가짜로 넣음)
os.environ.pop("STDICT_API_KEY", None)
