"""서버 sub_000033~041 평가 JSON을 입력·기대값으로: 모델 점수(서버 값) 그대로 넣고 구조보정·분량 정보만 새 코드로 본다."""
import json, sys, glob, importlib.util
from pathlib import Path
D = Path(sys.argv[1]); W = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("평가기", W/"서빙/평가기.py"); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
from common import CODES, NAME, load_params
sys.path.insert(0, str(W/"explain")); from explain import volume_line, volume_problems
P = load_params()
for f in sorted(D.glob("sub_*.json")):
    d = json.loads(f.read_text(encoding="utf-8")); ev = d["eval_json"]
    sc = {c: next(i["score"] for i in ev["항목"] if i["이름"] == NAME[c]) for c in CODES}
    before = dict(sc)
    sents = [(x["i"], x["text"]) for x in ev["답안"]["문장"]]
    info, notes = m.구조보정(d["text"], sents, sc, P["구조보정"])
    vol = m.volume_item(d["text"], d["topic_text"])
    ch = {NAME[c]: f"{before[c]}→{sc[c]}" for c in CODES if before[c] != sc[c]}
    print(f.stem, "문단", info["문단수"], "문장", info["문장수"], "보정", ch or "없음", "|", volume_line(vol), "| 기존 한줄평 검사:", volume_problems(ev["한줄평"], vol) or "통과")
