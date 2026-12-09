"""정답지 생성 개발용 셋(dev) 만들기. 선정 규칙은 테스트셋_설계.md 6장과 같다(규칙을 먼저 적고 이 코드가 계산한다).

실행:  python build_devset.py [--data C:\\josunContest\\data_finetune]
만드는 파일: devset_v0_ids.json(본문 없음), devset_v0.json(원문 포함, git에 올리지 말 것), gold_dev_v0.json(빈 틀, 있으면 덮어쓰지 않음)
"""
import argparse, csv, hashlib, json, os, sys
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(HERE)), "tools"))
from build_testset import structure_index, essay_text   # noqa: E402
from split_sentences import split_sentences             # noqa: E402

SEED = 20261209
TYPE_QUOTA = {"주장": 7, "찬성반대": 7, "대안제시": 6}
STRUCT_QUOTA = {"낮음": 10, "그외": 10}
MAX_PER_PROMPT = 2
MIN_SENTENCES = 3
LOW_FRACTION = 1 / 3
MAX_ATTEMPTS = 500


def hh(*parts):
    return hashlib.sha1(":".join(str(p) for p in (SEED,) + parts).encode("utf-8")).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=r"C:\josunContest\data_finetune")
    a = ap.parse_args()
    test = json.load(open(os.path.join(HERE, "testset_v0_ids.json"), encoding="utf-8"))["items"]
    ex_essay, ex_pair = ({m[k] for m in test} for k in ("essay_id", "pair_id"))   # 논제는 빼지 않는다(설계서 6장 변경 기록 1)
    csv_path = os.path.join(a.data, "학습목록_1대1.csv")
    csv_sha1 = hashlib.sha1(open(csv_path, "rb").read()).hexdigest()
    rows = [r for r in csv.DictReader(open(csv_path, encoding="utf-8-sig")) if r["split"] == "Training"]
    n_train, pool, no_index, dropped = len(rows), [], 0, Counter()
    for r in rows:
        if r["essay_id"] in ex_essay: dropped["에세이 겹침"] += 1; continue
        if r["pair_id"] in ex_pair: dropped["pair 겹침"] += 1; continue
        path = os.path.join(a.data, r["path"].split("data_clean/", 1)[1].replace("/", os.sep))
        label = json.load(open(path, encoding="utf-8"))
        idx = structure_index(label)
        if idx is None: no_index += 1; continue
        pool.append({"essay_id": r["essay_id"], "type": r["type"], "grade": r["grade"], "pair_id": r["pair_id"],
                     "prompt_id": r["prompt_id"], "n_paragraph": int(r["n_paragraph"]), "char_len": int(r["char_len"]),
                     "structure_index": round(idx, 4), "label": label})
    by_idx = sorted(pool, key=lambda e: (e["structure_index"], hh(e["essay_id"])))
    n_low = round(len(pool) * LOW_FRACTION)
    low = {e["essay_id"] for e in by_idx[:n_low]}
    for e in pool:
        e["stratum"] = "낮음" if e["essay_id"] in low else "그외"
    cache = {}
    sents = lambda e: cache.setdefault(e["essay_id"], split_sentences(essay_text(e["label"])))

    def select(attempt):
        nt, ns, pairs, prompts, picked = dict(TYPE_QUOTA), dict(STRUCT_QUOTA), set(), Counter(), []
        for e in sorted(pool, key=lambda e: hh(attempt, e["essay_id"])):
            if (nt.get(e["type"], 0) <= 0 or ns[e["stratum"]] <= 0 or e["pair_id"] in pairs
                    or prompts[e["prompt_id"]] >= MAX_PER_PROMPT or len(sents(e)) < MIN_SENTENCES):
                continue
            picked.append(e); nt[e["type"]] -= 1; ns[e["stratum"]] -= 1; pairs.add(e["pair_id"]); prompts[e["prompt_id"]] += 1
            if len(picked) == sum(TYPE_QUOTA.values()): break
        return picked, {**{k: v for k, v in nt.items() if v}, **{k: v for k, v in ns.items() if v}}

    print(f"Training {n_train}편 중 제외 {dict(dropped)}, 구조 지수 없음 {no_index} → 풀 {len(pool)}편 (낮음 {n_low}편)")
    for attempt in range(MAX_ATTEMPTS):
        picked, left = select(attempt)
        if not left: break
    else:
        print("500번 시도해도 못 채워 멈춘다(규칙을 완화하지 않는다). 부족분:", left); sys.exit(1)
    print(f"선정 시도 {attempt}번째에 할당량이 찼다")
    picked.sort(key=lambda e: (e["type"], e["essay_id"]))
    ids, items = [], []
    for k, e in enumerate(picked, 1):
        did = f"D{k:02d}"
        meta = {"essay_id": e["essay_id"], "type": e["type"], "grade": e["grade"], "pair_id": e["pair_id"],
                "prompt_id": e["prompt_id"], "n_paragraph": e["n_paragraph"], "char_len": e["char_len"],
                "n_sentences": len(sents(e)), "stratum": e["stratum"], "structure_index": e["structure_index"]}
        ids.append({"id": did, **meta})
        items.append({"id": did, "meta": meta, "input": {"논제": e["label"]["info"]["essay_prompt"].strip(),
                      "문장": [{"i": i, "text": t} for i, t in enumerate(sents(e), 1)]}, "text": essay_text(e["label"]), "gold": None})
    params = {"seed": SEED, "split": "Training", "type_quota": TYPE_QUOTA, "struct_quota": STRUCT_QUOTA,
              "max_per_prompt": MAX_PER_PROMPT, "min_sentences": MIN_SENTENCES, "pool_size": len(pool),
              "attempt_used": attempt, "csv_sha1": csv_sha1}
    dump = lambda name, obj: open(os.path.join(HERE, name), "w", encoding="utf-8", newline="\n").write(json.dumps(obj, ensure_ascii=False, indent=1) + "\n")
    dump("devset_v0_ids.json", {"version": "dev-v0", "params": params, "items": ids})
    dump("devset_v0.json", {"version": "dev-v0", "params": params, "items": items})
    g = os.path.join(HERE, "gold_dev_v0.json")
    if not os.path.exists(g):
        dump("gold_dev_v0.json", {"version": "dev-v0", "annotator": None, "items": [{"essay_id": m["essay_id"], "id": m["id"], "nodes": []} for m in ids]})
    print(f"선정 {len(picked)}편")
    for name, key in (("유형", "type"), ("구성 점수", "stratum"), ("학년", "grade"), ("문단 수", "n_paragraph")):
        print(f"  {name}:", dict(sorted(Counter(m[key] for m in ids).items(), key=lambda kv: str(kv[0]))))
    print("  논제 수:", len({m["prompt_id"] for m in ids}), "/ 글자 수:", sorted(m["char_len"] for m in ids))
    print("  문장 수:", sorted(m["n_sentences"] for m in ids))


if __name__ == "__main__":
    main()
