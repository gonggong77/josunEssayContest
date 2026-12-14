import json, re, random, statistics
from collections import Counter
from pathlib import Path
H = Path(__file__).parent; SRC = Path("C:/josunContest")
import sys; sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent.parent)); from common import essay_text
rows = json.load(open(Path(__file__).parent/"swap_rows.json", encoding="utf-8"))
TOK = re.compile(r"[가-힣A-Za-z0-9]+")
def bigrams(s):
    out = set()
    for w in TOK.findall(s):
        out |= {w[i:i+2] for i in range(len(w) - 1)}
    return out
sp = json.loads((SRC/"direct545/data/split.json").read_text(encoding="utf-8"))["essays"]
used = {r["id"] for r in rows}
pool = sorted(i for i, e in sp.items() if e["split"] == "train"); random.Random(1).shuffle(pool)
N = 3000; df = Counter()
for i in pool[:N]:
    df.update(bigrams(essay_text(json.loads((SRC/sp[i]["path"]).read_text(encoding="utf-8")))))
json.dump({"N": N, "df": {b: c for b, c in df.items() if c / N >= 0.05}}, open(H/"df.json", "w", encoding="utf-8"), ensure_ascii=False)
print("df>=5%", sum(c/N >= .05 for c in df.values()), "df>=15%", sum(c/N >= .15 for c in df.values()))
