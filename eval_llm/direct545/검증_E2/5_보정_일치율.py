import json, re, statistics, sys
from pathlib import Path
sys.path.insert(0, "C:/josunContest/eval_test"); from metrics_v4 import qwk
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent.parent)); from common import essay_text
SRC = Path("C:/josunContest")
D = json.load(open("df.json", encoding="utf-8")); stop = {b for b, c in D["df"].items() if c / D["N"] >= 0.15}
TOK = re.compile(r"[가-힣A-Za-z0-9]+")
def bg(s):
    o = set()
    for w in TOK.findall(s): o |= {w[i:i+2] for i in range(len(w) - 1)}
    return o
def rel(t, x, minb=3):
    T = bg(t) - stop
    return None if len(T) < minb else len(T & bg(x)) / len(T)
def 끝(p): return [x for x in p.split("\n") if x.strip()][-1]
sp = json.loads((SRC/"direct545/data/split.json").read_text(encoding="utf-8"))["essays"]
rows = json.load(open("judge_2200.json", encoding="utf-8"))
for r in rows:
    e = sp[r["id"]]; d = json.loads((SRC/e["path"]).read_text(encoding="utf-8")); t = essay_text(d)
    r["rel"] = {"긴": rel(d["info"]["essay_prompt"], t), "끝문단": rel(끝(d["info"]["essay_prompt"]), t), "짧은": rel(e["subject"], t)}
sw = json.load(open("swap_rows.json", encoding="utf-8"))
SWT = {"긴": "swap_topic", "짧은": "swap_subject"}
def met(c, f):
    rs = [r for r in rows if c in r["labels"] and c in r["pred"]]
    pm = [f(r) for r in rs]; tm = [r["labels"][c] for r in rs]
    one = statistics.mean([qwk(pm, [r["raters"][c][i] for r in rs]) or 0 for i in range(3)])
    return (round(qwk(pm, tm), 4), round(one, 4), round(sum(p == t for p, t in zip(pm, tm)) / len(rs), 4))
CAP = {"con_prompt": 1, "con_clearance": 2}
def rule(p, rl, a, b): return p is not None and (p <= a or (p <= b and rl is not None and rl == 0))
print("기존", {c: met(c, lambda r, c=c: r["pred"][c]) for c in CAP})
for a, b in ((0.1, 0.1), (0.1, 0.3), (0.1, 0.5), (0.2, 0.2)):
    for form in ("짧은", "끝문단", "긴"):
        hit = lambda r: rule(r["p"][form], r["rel"][form], a, b)
        n = sum(hit(r) for r in rows)
        if form == "끝문단":
            det = sum(rule(r["p"]["끝문단_뒤바뀜"], rel(끝(r["swap_topic"]), r["text"]), a, b) for r in sw)
        else:
            det = sum(rule(r["p"][f"{form}_뒤바뀜"], rel(r[SWT[form]], r["text"]), a, b) for r in sw)
        print(f"p≤{a} 또는 (p≤{b}·겹침0) {form}: 원래쌍 {n}/2200 뒤바뀜 {det}/240", {c: met(c, lambda r, c=c: min(r["pred"][c], CAP[c]) if hit(r) else r["pred"][c]) for c in CAP})
