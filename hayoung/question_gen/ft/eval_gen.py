"""시험: 학습에 안 쓴 키워드 20세트 + 학습에 안 쓴 기사 10세트를 생성하고 시간·형식을 잰다.

사용:
    python ft/eval_gen.py --model runs/ax_qg_v1/merged_bf16 --tag bf16
    python ft/eval_gen.py --model runs/ax_qg_v1/merged_nf4  --tag nf4
    python ft/eval_gen.py --model skt/A.X-4.0-Light --adapter runs/ax_qg_v1/adapter --load-4bit --tag adapter_nf4
    python ft/eval_gen.py --model skt/A.X-4.0-Light --load-4bit --tag base_nf4      # 파인튜닝 전(어댑터 없음)
    --news-cache: 기사 10세트를 고를 뉴스 캐시 파일(기본 news_cache.json). 12-08 시험과 같은 기사로 돌리려면
                  그때의 스냅숏(서버 news_cache_bak_20261209.json)을 준다.
    --max-new-tokens: 생성 길이 상한(기본 120). 원본 모델은 형식을 안 지키고 길게 써서 120에서 잘리므로,
                      논제 제목을 끝까지 보려면 크게 준다(파인튜닝 전/후 비교 보조 실행).
결과: runs/ax_qg_v1/eval_{tag}.jsonl
"""
import argparse, csv, json, os, sys, time
from pathlib import Path

import torch
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
os.environ.setdefault("NEWS_OFFLINE", "1")
import qg_format as F  # noqa: E402
import topic_filters as tf  # noqa: E402
import policy_news  # noqa: E402

GENERAL = {  # 학습 데이터의 키워드·논제·기사 제목 어디에도 그대로 나오지 않는 키워드(스크립트가 다시 확인)
    "사회": ["노인 운전면허", "청소년 투표 교육", "플랫폼 배달 노동", "무인 매장"],
    "과학": ["유전자 가위", "소행성 채굴", "해저 탐사", "수소 자동차"],
    "철학": ["운과 노력", "익명성", "자존심", "나이 서열"],
    "예체능": ["e스포츠 병역", "국악 교육", "응원가", "전통 무용"],
    "자유주제": ["반려 식물", "택배 과대 포장", "손편지 문화", "무인 사진관"],
}
ARTICLES = [  # (카테고리, 기사 제목 앞부분) — news_cache.json 중 학습에 안 쓴 기사
    ("사회", "모든 학교에 전문경비인력 배치"),
    ("사회", "수능 시험지 5년 보관 추진"),
    ("사회", "교원 정당한 생활지도 보호 강화"),
    ("과학", "GLP-1 비만치료제"),
    ("과학", "2030년까지 로봇 학습데이터"),
    ("철학", "강력범죄 사전 예방·피해자 보호 강화"),
    ("철학", "야간노동자 건강보호 첫 가이드라인"),
    ("예체능", "방한객 3000만 시대"),
    ("예체능", "'디지털관광주민증' 개선"),
    ("자유주제", "저상 시내버스 보급률"),
]


def article_view(a):
    """search_news와 같은 모양(요약 = 부제 + 본문 300자)."""
    return {"title": a["title"], "summary": (a["subtitle"] + " " + policy_news._clean(a["body"], 300)).strip(),
            "press": f"{policy_news.SOURCE} · {a['ministry']}" if a["ministry"] else policy_news.SOURCE,
            "date": a["date"], "url": a["url"]}


def build_sets(csv_path):
    rows = list(csv.DictReader(open(csv_path, encoding="utf-8-sig")))
    seen_text = " ".join(r["키워드"] + " " + r["논제1"] + " " + r["논제2"] + " " + r["기사 제목"] for r in rows)
    used_titles = {r["기사 제목"].strip() for r in rows if r["기사 제목"].strip()}
    train_qs = [r[c] for r in rows for c in ("논제1", "논제2")]
    sets = []
    for cat, kws in GENERAL.items():
        for k in kws:
            assert k not in seen_text, f"학습 데이터에 있는 키워드: {k}"
            sets.append({"id": f"G{len(sets) + 1:02d}", "type": "일반", "category": cat, "keyword": k})
    items = policy_news.fetch_recent(14)
    for cat, prefix in ARTICLES:
        a = next(x for x in items if x["title"].startswith(prefix))
        assert a["title"].strip() not in used_titles, f"학습에 쓴 기사: {a['title']}"
        v = article_view(a)
        sets.append({"id": f"A{len(sets) - 19:02d}", "type": "기사", "category": cat, "keyword": "", **v})
    return sets, train_qs


def load(model, adapter=None, load_4bit=False):
    tok = AutoTokenizer.from_pretrained(adapter or model)
    kw = {"dtype": torch.bfloat16, "device_map": {"": 0}}
    if load_4bit:
        kw["quantization_config"] = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4",
                                                       bnb_4bit_compute_dtype=torch.bfloat16, bnb_4bit_use_double_quant=True)
    m = AutoModelForCausalLM.from_pretrained(model, **kw)
    if adapter:
        from peft import PeftModel
        m = PeftModel.from_pretrained(m, adapter)
    return tok, m.eval()


@torch.no_grad()
def generate(tok, model, s, sample=False, max_new_tokens=120):
    text = tok.apply_chat_template(F.messages(s["category"], s.get("keyword", ""), s.get("title", ""), s.get("summary", "")),
                                   tokenize=False, add_generation_prompt=True)
    enc = tok(text, return_tensors="pt", add_special_tokens=False).to(model.device)
    torch.cuda.synchronize(); t0 = time.time()
    out = model.generate(**enc, max_new_tokens=max_new_tokens, pad_token_id=tok.pad_token_id, eos_token_id=tok.eos_token_id,
                         **({"do_sample": True, "temperature": 0.8, "top_p": 0.95} if sample else {"do_sample": False}))
    torch.cuda.synchronize()
    raw = tok.decode(out[0, enc["input_ids"].shape[1]:], skip_special_tokens=True).strip()
    return raw, time.time() - t0, int(out.shape[1] - enc["input_ids"].shape[1])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--adapter")
    ap.add_argument("--load-4bit", action="store_true")
    ap.add_argument("--tag", required=True)
    ap.add_argument("--csv", default="학습용_논제_통합_1100.csv")
    ap.add_argument("--out_dir", default="runs/ax_qg_v1")
    ap.add_argument("--max-new-tokens", type=int, default=120)
    ap.add_argument("--news-cache", help="기사 세트를 고를 뉴스 캐시 파일(기본: policy_news의 news_cache.json)")
    a = ap.parse_args()
    if a.news_cache:
        policy_news.CACHE = Path(a.news_cache)
    sets, train_qs = build_sets(a.csv)
    torch.cuda.reset_peak_memory_stats()
    t0 = time.time()
    tok, model = load(a.model, a.adapter, a.load_4bit)
    load_sec = time.time() - t0
    generate(tok, model, sets[0])  # 예열(시간 측정에서 제외)
    rows = []
    for s in sets:
        raw, sec, ntok = generate(tok, model, s, max_new_tokens=a.max_new_tokens)
        qs = F.parse_answer(raw)
        issues = [tf.check(q) for q in qs]
        copied = [any(q.replace(" ", "") == t.replace(" ", "") for t in train_qs) for q in qs]
        near = [next((t for t in train_qs if tf.too_similar(q, t, 0.8)), None) for q in qs]
        rows.append({**{k: s[k] for k in ("id", "type", "category", "keyword")}, "title": s.get("title", ""),
                     "url": s.get("url", ""), "raw": raw, "questions": qs, "n_ok": len(qs) == 2,
                     "check": issues, "copied_from_train": copied, "similar_train": near,
                     "seconds": round(sec, 2), "new_tokens": ntok})
        print(f"{s['id']} [{s['category']}] {s.get('keyword') or s.get('title')} ({sec:.2f}s)\n   " + raw.replace("\n", "\n   "),
              flush=True)
    peak = torch.cuda.max_memory_allocated() / 2**30
    out = Path(a.out_dir) / f"eval_{a.tag}.jsonl"
    with open(out, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    secs = [r["seconds"] for r in rows]
    art = [r for r in rows if r["type"] == "기사"]
    summary = {"tag": a.tag, "model": a.model, "adapter": a.adapter, "load_sec": round(load_sec, 1),
               "peak_gpu_gib": round(peak, 2), "sec_per_set_all": round(sum(secs) / len(secs), 2),
               "sec_per_set_article10": round(sum(r["seconds"] for r in art) / len(art), 2),
               "two_questions": sum(r["n_ok"] for r in rows), "check_fail": sum(bool(x) for r in rows for x in r["check"]),
               "copied_from_train": sum(sum(r["copied_from_train"]) for r in rows)}
    (Path(a.out_dir) / f"eval_{a.tag}_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    main()
