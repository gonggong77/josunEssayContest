"""1단계(요청 판단) 프롬프팅 시험.

모델이 학생 요청에서 keyword, category, news(뉴스 필요), easy(쉬운 논제 원함), again(다른 논제 원함)을 판단한다.
카테고리 전환 실행은 코드 규칙: 현재 카테고리가 자유주제면 전환하지 않는다.

사용: python judge.py [--model skt/A.X-4.0-Light] [--load-4bit] [--out judge_results.jsonl]
평가셋: devset.jsonl(50턴) + judge_extra.jsonl(애매한 경우 20개)
"""
import argparse, json, re, statistics, time
from pathlib import Path

import torch
from transformers import AutoModelForCausalLM, AutoTokenizer

HERE = Path(__file__).parent
SYSTEM = (HERE / "prompts" / "judge.txt").read_text(encoding="utf-8")
CATS = ["사회", "과학", "철학", "예체능", "자유주제"]


def load_cases():
    """(id, 현재 카테고리, 요청, 기대값, 대화 묶음 id) 목록. 멀티턴은 순서대로."""
    cases = []
    for line in open(HERE / "devset.jsonl", encoding="utf-8"):
        d = json.loads(line)
        for i, t in enumerate(d["turns"]):
            e = t["expect"]
            cases.append({"id": f"{d['id']}-{i + 1}", "group": d["id"], "category": t["category"], "user": t["user"],
                          "expect": {"category": [e["category"]], "news": e["tool"],
                                     # 이번 요청에서 쉬움을 말했는지(메모로 이월된 것 제외)
                                     "difficulty": "down" if (e["easy"] and e["new"]) else "keep",
                                     "everyday": "일상" in t["user"]}})
    for line in open(HERE / "judge_extra.jsonl", encoding="utf-8"):
        d = json.loads(line)
        cases.append({"id": d["id"], "group": d["id"], "category": d["category"], "user": d["user"], "expect": d["expect"]})
    return cases


def parse(text):
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return None
    try:
        p = json.loads(m.group(0))
    except json.JSONDecodeError:
        return None
    return p if isinstance(p, dict) else None


# 키워드에서 지울 말(설정 항목으로 옮겨지는 말과 형식어)
NON_TOPIC = re.compile(r"(쉬운|쉽고|쉽게|어려운|어렵게|깊이 ?있는|요즘|요새|최근|최신|핫한|화제(가 ?되는)?|뉴스|시사|이슈|"
                       r"일상적인|일상|생활 ?속|우리 ?주변|찬반이? ?(뚜렷하게 )?갈리는|논제|주제|추천|관련(된)?|아무거나)")


def clean_keyword(k):
    k = NON_TOPIC.sub(" ", k or "")
    k = re.sub(r"\s+", " ", k).strip(" ,.·")
    return "" if k in CATS + ["과학 기술", "문화", "스포츠 문화", "예술"] else k  # 분야 이름만 남으면 주제 없음


FREE_REQ = re.compile(r"(자유 ?주제로|카테고리 (상관|관계) ?없이|분야 (상관|관계) ?없이|아무 분야)")


def apply_code_rules(p, current, user=""):
    """코드가 하는 일(사용자 결정 2026-12-08):
    - 자유주제를 분명히 원할 때만 자유주제로 전환
    - 현재가 자유주제면 그대로
    - 그 밖에 모델이 자유주제를 고르면 현재 카테고리 유지((나) 규칙)
    - 안내 멘트는 고정 문구
    """
    cat = p.get("category") if p.get("category") in CATS else current
    if FREE_REQ.search(user):
        cat = "자유주제"
    elif current == "자유주제" or cat == "자유주제":
        cat = current
    keyword = clean_keyword(str(p.get("keyword") or ""))
    # 요청에 없는 말을 지어낸 키워드는 버림(키워드 단어의 앞 2글자가 요청에 하나도 없으면)
    if keyword and not any(w[:2] in user for w in re.findall(r"[가-힣A-Za-z0-9]{2,}", keyword)):
        keyword = ""
    # 키워드가 고른 카테고리 분야에 맞는지: 키워드 자체의 분야(field)와 비교
    fit = not keyword or cat == "자유주제" or p.get("field") == cat
    if cat != current:
        message = f"{cat}로 추천했어요." if cat == "자유주제" else f"{cat} 주제로 추천했어요."
    elif not fit:
        message = f"{cat}의 관점에서 추천했어요."
    else:
        message = ""
    d = p.get("difficulty") if p.get("difficulty") in ("down", "keep", "up") else "keep"
    return {"keyword": keyword, "category": cat, "changed": cat != current, "fit": fit, "message": message,
            "difficulty": d, "news": bool(p.get("news")), "everyday": bool(p.get("everyday"))}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="skt/A.X-4.0-Light")
    ap.add_argument("--load-4bit", action="store_true")
    ap.add_argument("--out", default="judge_results.jsonl")
    a = ap.parse_args()

    tok = AutoTokenizer.from_pretrained(a.model)
    kw = dict(dtype=torch.bfloat16, device_map="cuda")
    if a.load_4bit:
        from transformers import BitsAndBytesConfig
        kw["quantization_config"] = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4",
                                                       bnb_4bit_compute_dtype=torch.bfloat16)
    model = AutoModelForCausalLM.from_pretrained(a.model, **kw).eval()

    rows, memo = [], {}
    for c in load_cases():
        prev_kw = memo.get(c["group"], "")
        user = f"[현재 카테고리: {c['category']}]\n"
        if prev_kw:
            user += f"[메모] 직전 키워드: {prev_kw}\n"
        user += f"[요청] {c['user']}"
        text = tok.apply_chat_template([{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}],
                                       tokenize=False, add_generation_prompt=True)
        ids = tok(text, return_tensors="pt").to("cuda")
        t0 = time.time()
        with torch.no_grad():
            out = model.generate(**ids, do_sample=False, max_new_tokens=180, pad_token_id=tok.pad_token_id)
        sec = time.time() - t0
        raw = tok.decode(out[0, ids["input_ids"].shape[1]:], skip_special_tokens=True).strip()
        p = parse(raw)
        res = apply_code_rules(p, c["category"], c["user"]) if p else None
        if res and res["keyword"]:
            memo[c["group"]] = res["keyword"]  # 서버 메모: 직전 키워드
        rows.append({**c, "raw": raw, "parsed": p, "result": res, "seconds": round(sec, 2)})
        print(c["id"], c["category"], "|", c["user"], "→", res, f"{sec:.1f}s", flush=True)

    with open(HERE / a.out, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    # 채점
    score = {k: [0, 0] for k in ["json", "category", "fit", "news", "difficulty", "everyday"]}
    fails = []
    for r in rows:
        score["json"][1] += 1
        if not r["result"]:
            fails.append((r["id"], "json", r["raw"][:80]))
            continue
        score["json"][0] += 1
        e, res = r["expect"], r["result"]
        for k in ["category", "fit", "news", "difficulty", "everyday"]:
            if e.get(k) is None:
                continue
            ok = res[k] in e[k] if k == "category" else res[k] == e[k]
            score[k][1] += 1
            score[k][0] += ok
            if not ok:
                fails.append((r["id"], k, f"{r['category']} | {r['user']} → {res[k]} (기대 {e[k]})"))
    print("\n== 결과")
    for k, (x, n) in score.items():
        print(f"{k}: {x}/{n} ({x / n * 100:.0f}%)")
    secs = [r["seconds"] for r in rows]
    print(f"시간: 평균 {statistics.mean(secs):.2f}초, 최대 {max(secs):.2f}초")
    print("\n== 틀린 것")
    for f_ in fails:
        print(" ", *f_)


if __name__ == "__main__":
    main()
