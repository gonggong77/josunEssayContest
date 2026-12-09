"""정답지 생성 테스트셋 v0 만들기. 선정 규칙은 테스트셋_설계.md 3장과 같다(규칙을 먼저 정하고 이 코드가 그대로 계산한다).

실행:  python build_testset.py [--data C:\\josunContest\\data_finetune] [--out 이 폴더]
만드는 파일
  testset_v0_ids.json  선정 목록과 층화 정보(학생 글 본문 없음 → git에 올려도 된다)
  testset_v0.json      모델에 넣을 입력(논제, 문장)과 원문 포함(AI Hub 학생 글이 들어 있으니 저장소에 올리지 말 것)
  gold_v0.json         정답(gold) 작성용 빈 틀. 이미 있으면 덮어쓰지 않는다.
"""
import argparse
import csv
import hashlib
import json
import os
import sys
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(HERE)), "tools"))   # josunEssayContest/tools
from split_sentences import split_sentences   # noqa: E402

SEED = 20261208
MARK = "#@문장구분#"
TYPE_QUOTA = {"주장": 10, "찬성반대": 10, "대안제시": 10}
STRUCT_QUOTA = {"낮음": 15, "그외": 15}
LEN_QUOTA = [8, 8, 7, 7]            # 풀의 글자 수 4분위 구간(짧은 쪽부터)
MAX_PER_PROMPT = 3                  # 처음 규칙은 2편이었으나 할당량과 동시에 만족할 수 없어 3편으로 고쳤다(테스트셋_설계.md 5장)
MIN_SENTENCES = 3
LOW_FRACTION = 1 / 3                # 구조 지수 하위 비율
MAX_ATTEMPTS = 500                  # 할당량이 부딪힐 때 후보 순서를 바꿔 다시 뽑는 최대 횟수


def h(essay_id):
    return hashlib.sha1(f"{SEED}:{essay_id}".encode("utf-8")).hexdigest()


def structure_index(label):
    """평가된 칸(가중치 ≠ 0)만 모아 [문단 간 구조, 문단 내 구조]의 평가자 평균을 평균낸다. 둘 다 미평가이면 None."""
    w = label["rubric"]["organization_weight"]
    raters = label["score"]["essay_scoreT_detail"]["essay_scoreT_org"]     # 평가자 3명 × [org_essay, org_paragraph, org_coherence, org_quantity]
    vals = []
    for col, key in ((0, "org_essay"), (1, "org_paragraph")):
        if w.get(key, 0) != 0:
            vals.append(sum(r[col] for r in raters) / len(raters))
    return sum(vals) / len(vals) if vals else None


def essay_text(label):
    return "\n".join(p["paragraph_txt"].replace(MARK, "") for p in label["paragraph"])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=r"C:\josunContest\data_finetune")
    ap.add_argument("--out", default=HERE)
    ap.add_argument("--levels", default="", help="포함할 학교급을 쉼표로(예: 중등,고등). 비우면 모두 포함")
    a = ap.parse_args()

    csv_path = os.path.join(a.data, "학습목록_1대1.csv")
    csv_sha1 = hashlib.sha1(open(csv_path, "rb").read()).hexdigest()
    levels = [x for x in a.levels.split(",") if x]
    rows = [r for r in csv.DictReader(open(csv_path, encoding="utf-8-sig"))
            if r["split"] == "Validation" and (not levels or any(r["grade"].startswith(x) for x in levels))]
    pool, no_index = [], 0
    for r in rows:
        path = os.path.join(a.data, r["path"].split("data_clean/", 1)[1].replace("/", os.sep))
        label = json.load(open(path, encoding="utf-8"))
        idx = structure_index(label)
        if idx is None:
            no_index += 1
            continue
        pool.append({"essay_id": r["essay_id"], "type": r["type"], "grade": r["grade"], "pair_id": r["pair_id"],
                     "prompt_id": r["prompt_id"], "n_paragraph": int(r["n_paragraph"]), "char_len": int(r["char_len"]),
                     "structure_index": round(idx, 4), "path": path, "label": label})

    # 낮음: 풀 안에서 구조 지수 하위 1/3(동점은 시드 해시 순으로 가른다)
    by_idx = sorted(pool, key=lambda e: (e["structure_index"], h(e["essay_id"])))
    n_low = round(len(pool) * LOW_FRACTION)
    low_ids = {e["essay_id"] for e in by_idx[:n_low]}
    lens = sorted(e["char_len"] for e in pool)
    cuts = [lens[int((len(lens) - 1) * q)] for q in (.25, .5, .75)]
    for e in pool:
        e["stratum"] = "낮음" if e["essay_id"] in low_ids else "그외"
        e["len_bin"] = sum(e["char_len"] > c for c in cuts)

    sent_cache = {}

    def sentences_of(e):
        if e["essay_id"] not in sent_cache:
            sent_cache[e["essay_id"]] = split_sentences(essay_text(e["label"]))
        return sent_cache[e["essay_id"]]

    def select(attempt):
        """한 번의 선정 시도. 할당량은 그대로이고 후보를 늘어놓는 순서만 시도 번호로 바뀐다(0번은 시드 해시 그대로)."""
        need_t, need_s, need_l = dict(TYPE_QUOTA), dict(STRUCT_QUOTA), dict(enumerate(LEN_QUOTA))
        got_pairs, got_prompts, picked = set(), Counter(), []
        order = lambda e: h(e["essay_id"]) if attempt == 0 else hashlib.sha1(f"{SEED}:{attempt}:{e['essay_id']}".encode()).hexdigest()
        for e in sorted(pool, key=order):
            if (need_t.get(e["type"], 0) <= 0 or need_s[e["stratum"]] <= 0 or need_l[e["len_bin"]] <= 0
                    or e["pair_id"] in got_pairs or got_prompts[e["prompt_id"]] >= MAX_PER_PROMPT):
                continue
            if len(sentences_of(e)) < MIN_SENTENCES:
                continue
            picked.append(e)
            need_t[e["type"]] -= 1; need_s[e["stratum"]] -= 1; need_l[e["len_bin"]] -= 1
            got_pairs.add(e["pair_id"]); got_prompts[e["prompt_id"]] += 1
            if len(picked) == sum(TYPE_QUOTA.values()):
                break
        left = {"유형": {k: v for k, v in need_t.items() if v}, "구성 점수": {k: v for k, v in need_s.items() if v},
                "분량": {k: v for k, v in need_l.items() if v}}
        return picked, left

    print(f"풀: Validation {len(rows)}편 중 구조 지수 없음 {no_index}편 제외 → {len(pool)}편 (낮음 {n_low}편)")
    print("글자 수 4분위 경계:", cuts, " 풀의 구간별 편수:", [sum(e["len_bin"] == b for e in pool) for b in range(4)])
    chosen = None
    for attempt in range(MAX_ATTEMPTS):
        picked, left = select(attempt)
        if not any(left.values()):
            chosen = picked
            print(f"선정 시도 {attempt}번째에 모든 할당량이 찼다(앞선 {attempt}번은 할당량끼리 부딪혀 {sum(TYPE_QUOTA.values())}편을 못 채움)")
            break
        if attempt == 0:
            print("0번째 시도는 할당량이 부딪혀 못 채움. 부족분:", left)
    if chosen is None:
        print(f"{MAX_ATTEMPTS}번 시도해도 할당량을 못 채워 멈춘다(규칙을 완화하지 않는다). 마지막 부족분:", left)
        sys.exit(1)
    for e in chosen:
        e["sentences"] = sentences_of(e)
    attempt_used = attempt

    chosen.sort(key=lambda e: (e["type"], e["len_bin"], e["essay_id"]))
    ids, items = [], []
    for k, e in enumerate(chosen, 1):
        tid = f"T{k:02d}"
        meta = {"essay_id": e["essay_id"], "type": e["type"], "grade": e["grade"], "pair_id": e["pair_id"],
                "prompt_id": e["prompt_id"], "n_paragraph": e["n_paragraph"], "char_len": e["char_len"],
                "n_sentences": len(e["sentences"]), "len_bin": e["len_bin"], "stratum": e["stratum"],
                "structure_index": e["structure_index"]}
        ids.append({"id": tid, **meta})
        items.append({"id": tid, "meta": meta,
                      "input": {"논제": e["label"]["info"]["essay_prompt"].strip(),
                                "문장": [{"i": i, "text": t} for i, t in enumerate(e["sentences"], 1)]},
                      "text": essay_text(e["label"]), "gold": None})

    os.makedirs(a.out, exist_ok=True)
    dump = lambda name, obj: open(os.path.join(a.out, name), "w", encoding="utf-8", newline="\n").write(
        json.dumps(obj, ensure_ascii=False, indent=1) + "\n")
    params = {"seed": SEED, "split": "Validation", "type_quota": TYPE_QUOTA, "struct_quota": STRUCT_QUOTA,
              "len_quota": LEN_QUOTA, "len_cuts": cuts, "max_per_prompt": MAX_PER_PROMPT,
              "min_sentences": MIN_SENTENCES, "low_fraction": LOW_FRACTION,
              "pool_size": len(pool), "no_structure_index": no_index, "attempt_used": attempt_used,
              "levels": levels or "전체", "csv_sha1": csv_sha1}
    dump("testset_v0_ids.json", {"version": "v0", "params": params, "items": ids})
    dump("testset_v0.json", {"version": "v0", "params": params, "items": items})
    gold = os.path.join(a.out, "gold_v0.json")
    if os.path.exists(gold):
        print("gold_v0.json은 이미 있어 덮어쓰지 않는다")
    else:
        dump("gold_v0.json", {"version": "v0", "annotator": None, "items": [{"essay_id": m["essay_id"], "id": m["id"], "nodes": []} for m in ids]})

    print(f"\n선정 {len(chosen)}편")
    for name, key in (("유형", "type"), ("구성 점수", "stratum"), ("분량 구간", "len_bin"), ("학년", "grade"), ("문단 수", "n_paragraph")):
        print(f"  {name}:", dict(sorted(Counter(m[key] for m in ids).items(), key=lambda kv: str(kv[0]))))
    s = sorted(m["n_sentences"] for m in ids)
    print("  문장 수: 최소", s[0], "중앙값", s[len(s) // 2], "최대", s[-1])
    print("  구조 지수: 낮음 최대", max(m["structure_index"] for m in ids if m["stratum"] == "낮음"),
          "/ 그외 최소", min(m["structure_index"] for m in ids if m["stratum"] == "그외"))


if __name__ == "__main__":
    main()
