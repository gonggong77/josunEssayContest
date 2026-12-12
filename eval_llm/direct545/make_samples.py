"""split.json → 분할별 학습/평가 샘플(jsonl). 학습설정 3장.

사용: python -X utf8 direct545/make_samples.py [--tokenizer 경로/tokenizer.json]
출력: direct545/data/samples/{train,val,test_seen,test_unseen,main100}.jsonl
      한 줄 = {"id", "split", "messages": [user, assistant], "labels"}
--tokenizer 를 주면 공식 템플릿 기준 토큰 길이를 재서 data/samples/stats.json 에 남긴다.
"""
import argparse
import json
import statistics

from common import CODES, DATA, NAME, ROOT, essay_text, read

PROMPT_V1 = """다음은 {grade} 학생이 쓴 {etype} 글이다. 아래 평가 항목마다 0~3점으로 채점하라.

[논제]
{topic}

[평가 항목]
{items}

[학생 글]
{essay}

[답 형식]
항목 코드를 키로, 점수(0~3 정수)를 값으로 하는 JSON 한 줄로만 답하라. 항목 순서는 위와 같게 한다."""

# v2(2026-12-10, 학습 전): 학년·글 종류를 뺐다. 앱이 넘기는 것은 논제와 학생 답안뿐이라 학습과 서빙의 입력을 맞춘다(사용자 결정).
PROMPT_V2 = """다음은 학생이 쓴 논술문이다. 아래 평가 항목마다 0~3점으로 채점하라.

[논제]
{topic}

[평가 항목]
{items}

[학생 글]
{essay}

[답 형식]
항목 코드를 키로, 점수(0~3 정수)를 값으로 하는 JSON 한 줄로만 답하라. 항목 순서는 위와 같게 한다."""
PROMPT, PROMPT_VERSION = PROMPT_V2, "v2"

SPLITS = ["train", "val", "test_seen", "test_unseen", "main100"]


def prompt_from(topic, essay, codes):
    """논제·학생 글·채점 항목 → 프롬프트. 학습 샘플과 앱 평가기가 같이 쓴다."""
    items = "\n".join(f"{c}: {NAME[c]}" for c in codes)
    return PROMPT.format(topic=topic.strip(), items=items, essay=essay)


def build_prompt(d, codes):
    return prompt_from(d["info"]["essay_prompt"], essay_text(d), codes)


def answer(labels):
    return json.dumps({c: labels[c] for c in CODES if c in labels}, ensure_ascii=False, separators=(",", ":"))


def chat(u, a=None):
    s = "<|im_start|><|user|>" + u + "<|im_end|><|im_start|><|assistant|>"
    return s if a is None else s + a + "<|im_end|>"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tokenizer")
    a = ap.parse_args()
    sp = json.loads((DATA / "split.json").read_text(encoding="utf-8"))["essays"]
    out = DATA / "samples"
    out.mkdir(parents=True, exist_ok=True)
    tok = None
    if a.tokenizer:
        from tokenizers import Tokenizer
        tok = Tokenizer.from_file(a.tokenizer)
    stats = {}
    for split in SPLITS:
        ids = sorted(e for e, r in sp.items() if r["split"] == split)
        lens, ans_lens = [], []
        with open(out / f"{split}.jsonl", "w", encoding="utf-8") as fp:
            for e in ids:
                r = sp[e]
                d = read(ROOT / r["path"])
                codes = [c for c in CODES if c in r["labels"]]
                u, ans = build_prompt(d, codes), answer(r["labels"])
                fp.write(json.dumps({"id": e, "split": split, "messages": [{"role": "user", "content": u},
                                     {"role": "assistant", "content": ans}], "labels": r["labels"]},
                                    ensure_ascii=False) + "\n")
                if tok:
                    p = len(tok.encode(chat(u), add_special_tokens=False).ids)
                    f = len(tok.encode(chat(u, ans), add_special_tokens=False).ids)
                    lens.append(f); ans_lens.append(f - p)
        if tok:
            q = statistics.quantiles(lens, n=100)
            stats[split] = {"n": len(ids), "tokens_median": statistics.median(lens), "p90": q[89], "p99": q[98],
                            "max": max(lens), "answer_tokens_max": max(ans_lens), "total_tokens": sum(lens)}
        print(split, len(ids), stats.get(split, ""))
    if tok:
        (out / "stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
