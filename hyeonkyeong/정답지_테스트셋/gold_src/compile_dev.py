import json, sys, importlib
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
D = Path(r"C:\josunEssayContest\hyeonkyeong\정답지_테스트셋")
ts = json.load(open(D / "devset_v0.json", encoding="utf-8"))
gold = json.load(open(D / "gold_dev_v0.json", encoding="utf-8"))

B = {}
for n in range(1, 4):
    B.update(importlib.import_module(f"dev_b{n}").B)

OK_EDGE = {("evidence", "claim"), ("evidence", "counter"), ("evidence", "evidence"),
           ("premise", "claim"), ("counter", "claim")}
errs = []
by_id = {it["id"]: it for it in ts["items"]}
if set(B) != set(by_id):
    errs.append(f"missing/extra: {set(by_id) ^ set(B)}")
for tid, nodes in B.items():
    it = by_id[tid]
    n_sent = len(it["input"]["문장"])
    ids = {n["id"]: n for n in nodes}
    if len(ids) != len(nodes): errs.append(f"{tid}: dup id")
    if sum(n["role"] == "conclusion" for n in nodes) > 1: errs.append(f"{tid}: >1 conclusion")
    if not any(n["role"] == "claim" for n in nodes): errs.append(f"{tid}: no claim")
    used = {}
    for n in nodes:
        for s in n["sentences"]:
            if not 1 <= s <= n_sent: errs.append(f"{tid}/{n['id']}: sentence {s} out of range")
            used.setdefault(s, []).append(n["id"])
        t = n["target"]
        if n["role"] in ("claim", "conclusion"):
            if t is not None: errs.append(f"{tid}/{n['id']}: target on {n['role']}")
        else:
            if t not in ids: errs.append(f"{tid}/{n['id']}: bad target {t}")
            elif (n["role"], ids[t]["role"]) not in OK_EDGE: errs.append(f"{tid}/{n['id']}: edge {n['role']}->{ids[t]['role']}")
    for n in nodes:                       # 사슬은 순환하지 않고 주장에 닿아야 한다
        cur, hops = n, 0
        while cur["role"] not in ("claim", "conclusion") and hops <= len(nodes):
            cur, hops = ids.get(cur["target"], {"role": "?", "target": None}), hops + 1
        if cur["role"] != "claim" and n["role"] != "conclusion":
            errs.append(f"{tid}/{n['id']}: 주장에 닿지 않거나 순환")
    dup = {s: v for s, v in used.items() if len(v) > 1}
    if dup: print(f"[참고] {tid} 문장 중복 사용(의도된 경우만): {dup}")
if errs:
    print("오류:"); [print(" ", e) for e in errs]; sys.exit(1)

gold["annotator"] = "Claude (단일 평가자, 모델 출력 확인 전 작성, 프롬프트 개발용. 근거→근거 허용 뒤 T09·T17만 수정)"
gold["items"] = [{"essay_id": by_id[t]["meta"]["essay_id"], "id": t, "nodes": B[t]}
                 for t in sorted(B)]
json.dump(gold, open(D / "gold_dev_v0.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
roles = {}
for v in B.values():
    for n in v: roles[n["role"]] = roles.get(n["role"], 0) + 1
unc = sum(1 for v in B.values() for n in v if n.get("uncertain"))
print("검증 통과", len(B), "편", roles, "uncertain", unc)
