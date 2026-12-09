"""main150 학습 샘플을 학습/검증으로 나눈다 (짝 단위, 시드 20261216).

- 입력: data_finetune/samples/*.jsonl (3-3, 3-10 제외), data_finetune/학습목록_1대1_holdout.csv
- 출력: data_finetune/ft_split_main150.json
- 규칙(학습설정 문서 2장, 결과 보기 전에 적음): 샘플에 나오는 짝(pair_id)을 정렬한 뒤
  random.Random(20261216).sample(짝, 8) → 검증 짝. 한 샘플의 글 중 하나라도 검증 짝이면 검증.
- 시험 100편(holdout=v3_main100)이 샘플에 있으면 멈춘다.
"""
import csv, glob, json, os, random, sys
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SEED, N_VAL_PAIRS = 20261216, 8
EXCLUDE = {"3-3", "3-10"}

rows = list(csv.DictReader(open(os.path.join(ROOT, "data_finetune/학습목록_1대1_holdout.csv"), encoding="utf-8-sig")))
pair_of = {r["essay_id"]: r["pair_id"] for r in rows}
holdout = {r["essay_id"] for r in rows if r["holdout"]}

samples = []
for f in sorted(glob.glob(os.path.join(ROOT, "data_finetune/samples/*.jsonl"))):
    item = os.path.basename(f)[:-6]
    if item in EXCLUDE:
        continue
    for i, line in enumerate(open(f, encoding="utf-8")):
        m = json.loads(line)["meta"]
        essays = m.get("essays") or [m["essay_id"]]
        samples.append((item, i, essays))

bad = [s for s in samples if set(s[2]) & holdout]
if bad:
    sys.exit(f"시험 100편이 샘플에 있음: {bad[:5]}")

pairs = sorted({pair_of[e] for s in samples for e in s[2]})
val_pairs = sorted(random.Random(SEED).sample(pairs, N_VAL_PAIRS))
split = {}
for item, i, essays in samples:
    split.setdefault(item, []).append("val" if any(pair_of[e] in val_pairs for e in essays) else "train")

cnt = Counter(v for vs in split.values() for v in vs)
out = {"seed": SEED, "n_pairs": len(pairs), "val_pairs": val_pairs,
       "counts": dict(cnt), "by_item": {k: dict(Counter(v)) for k, v in split.items()}, "split": split}
json.dump(out, open(os.path.join(ROOT, "data_finetune/ft_split_main150.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("짝", len(pairs), "검증 짝", val_pairs)
print(dict(cnt))
for k, v in out["by_item"].items():
    print(k, v)
