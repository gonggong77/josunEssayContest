"""구조보정 후보 규칙별로 champion 예측(direct545_soft, 2,200편)의 교사 일치율(QWK·개별 QWK·정확 일치)을 잰다. 1 다음에 돌린다."""
import json, sys, statistics
from itertools import combinations
from pathlib import Path
import numpy as np
SRC = Path("C:/josunContest")
sys.path.insert(0, str(SRC/"eval_test")); from metrics_v4 import qwk
H = Path(__file__).parent
R = {r["id"]: r for r in json.load(open(H/"rows.json", encoding="utf-8"))}
sp = json.loads((SRC/"direct545/data/split.json").read_text(encoding="utf-8"))["essays"]
th = json.loads((H.parent / "판/champion/cutpoints.json").read_text(encoding="utf-8"))
chars = {}
for s in ("val", "test_seen", "test_unseen", "main100"):
    for l in open(SRC/f"direct545/preds/direct545_soft/{s}.jsonl", encoding="utf-8"):
        p = json.loads(l)
        if p.get("parsed") is None: continue
        r = R[p["id"]]; r["pred"] = {c: int(np.searchsorted(th[c], float(np.dot(v, range(4))), side="right")) for c, v in p["probs"].items() if c in th}
        d = json.loads((SRC/sp[p["id"]]["path"]).read_text(encoding="utf-8"))
        r["chars"] = sum(len(x["paragraph_txt"].replace("#@문장구분#", "")) for x in d["paragraph"])
rows = [r for r in R.values() if "pred" in r]
def metrics(rows, c, f):
    rs = [r for r in rows if c in r["labels"] and c in r["pred"]]
    pm = [f(r) for r in rs]; tm = [r["labels"][c] for r in rs]
    one = statistics.mean([qwk(pm, [r["raters"][c][i] for r in rs]) or 0 for i in range(3)])
    return len(rs), round(qwk(pm, tm), 4), round(one, 4), round(sum(p == t for p, t in zip(pm, tm)) / len(rs), 4)
RULES = {"없음": lambda r: False}
for n in (20, 25, 30, 40):
    RULES[f"문단1·문장≥{n}"] = (lambda n: lambda r: r["np"] == 1 and r["ns"] >= n)(n)
    RULES[f"문단1·문장≥{n}·평균<25자"] = (lambda n: lambda r: r["np"] == 1 and r["ns"] >= n and r["chars"] / r["ns"] < 25)(n)
print("편수", len(rows))
for name, cond in RULES.items():
    hit = [r for r in rows if cond(r)]
    out = []
    for c in ("org_essay", "org_paragraph"):
        f = lambda r, c=c: min(r["pred"][c], 2) if cond(r) else r["pred"][c]
        out.append((c, metrics(rows, c, f)))
    ch = [r for r in hit if r["pred"].get("org_essay", 0) == 3]
    tl = [r["labels"]["org_essay"] for r in ch]
    print(name, "해당", len(hit), "완결성3→2", len(ch), "그 글 교사중앙값", {k: tl.count(k) for k in range(4)}, out)
print("---- 상한 1, 2 비교 (문단1·문장≥N)")
for n in (35, 40, 45):
    cond = lambda r: r["np"] == 1 and r["ns"] >= n
    for cap in (1, 2):
        print(n, cap, [(c, metrics(rows, c, lambda r, c=c: min(r["pred"][c], cap) if cond(r) else r["pred"][c])) for c in ("org_essay", "org_paragraph")])
    for r in [r for r in rows if cond(r)]:
        print("   ", r["id"], r["split"], r["ns"], "평균", round(r["chars"]/r["ns"],1), "pred", r["pred"].get("org_essay"), r["pred"].get("org_paragraph"), "teacher", r["raters"].get("org_essay"), r["raters"].get("org_paragraph"))
