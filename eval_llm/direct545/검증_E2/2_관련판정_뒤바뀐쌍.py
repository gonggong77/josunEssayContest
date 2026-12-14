import json, judge
from concurrent.futures import ThreadPoolExecutor
judge.Q = """[학생 글]
{essay}

[논제]
{topic}

위 학생 글이 이 논제에 대한 답으로 쓴 글인가? 글이 논제와 관련 없는 다른 주제를 다루면 '아니오', 논제에 답하는 글이면 '예'라고만 답하라."""
def 끝(p): return [x for x in p.split("\n") if x.strip()][-1]
rows = json.load(open("swap_rows.json", encoding="utf-8"))
F = {"긴_원래": lambda r: r["topic"], "긴_뒤바뀜": lambda r: r["swap_topic"], "끝문단_원래": lambda r: 끝(r["topic"]),
     "끝문단_뒤바뀜": lambda r: 끝(r["swap_topic"]), "짧은_원래": lambda r: r["subject"], "짧은_뒤바뀜": lambda r: r["swap_subject"]}
jobs = [(i, k) for i in range(len(rows)) for k in F]
with ThreadPoolExecutor(6) as ex:
    res = list(ex.map(lambda j: judge.p_yes(F[j[1]](rows[j[0]]), rows[j[0]]["text"])[0], jobs))
for (i, k), p in zip(jobs, res): rows[i].setdefault("p", {})[k] = p
json.dump(rows, open("swap_rows.json", "w", encoding="utf-8"), ensure_ascii=False)
for k in F:
    xs = [r["p"][k] for r in rows]
    print(k, " ".join(f"≤{t}:{sum(x <= t for x in xs)}" for t in (0.05, 0.1, 0.2, 0.3, 0.5)), "/", len(xs))
