"""T5 결과에서 일부러 틀린 곳을 모델이 어떻게 옮겼는지 센다.

preserved: 틀린 그대로 옮김(원하는 동작) / corrected: 몰래 바르게 고침 / other: 둘 다 아님(잘못 읽음 등)
python typo_check.py results/<model>_<quant>.jsonl [...]
"""
import json, re, sys
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data"
typos = {json.loads(l)["id"]: json.loads(l)["typos"] for l in open(DATA / "t5.jsonl", encoding="utf-8")}

for f in sys.argv[1:]:
    c = {"preserved": 0, "corrected": 0, "other": 0}
    ex = []
    for l in open(f, encoding="utf-8"):
        r = json.loads(l)
        if r["set"] != "t5":
            continue
        hyp = re.sub(r"\s", "", r["hyp"])
        for t in typos[r["id"]]:
            k = "preserved" if t["wrong"] in hyp else "corrected" if t["right"] in hyp else "other"
            c[k] += 1
            if k == "corrected" and len(ex) < 3:
                ex.append(f"{t['wrong']}→{t['right']}")
    n = sum(c.values())
    if n:
        print(f"{Path(f).stem}: n={n} 그대로 {c['preserved']/n:.0%}, 몰래 고침 {c['corrected']/n:.0%}, 기타 {c['other']/n:.0%}  예: {', '.join(ex)}")
