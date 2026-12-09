"""문제생성 LLM 파인튜닝용 학습 데이터 생성 (A.X 4.0 Light 자체 생성 + 코드 검사).

원칙
- 모델이 배울 응답(assistant 턴)은 전부 A.X 4.0 Light가 생성한다. 사용자 요청 문장도 A.X가 생성한다.
- 생성할 때는 서비스용 system.txt보다 구체적인 "생성용 지시"를 주고(쉬운 논제, 기사 1건씩 쟁점화 등),
  저장할 때는 서비스와 똑같은 형식(system.txt + 사용자 요청 + 응답)으로 저장한다.
  → 모델은 생성용 지시 없이도 그렇게 답하도록 배운다.
- 논제는 후보를 넉넉히 만들고 topic_filters로 걸러 2개를 고른다. 2개를 못 채우면 그 대화는 버린다.
- 개발용 질문셋(devset.jsonl)의 요청 문장과 같은 문장은 쓰지 않는다(평가 누수 방지).
- 책문 72개는 쓰지 않는다.

사용: python gen_data.py --n 100 --out train_pilot.jsonl   (서버, NEWS_OFFLINE=1)
"""
import argparse, json, os, random, re, time
from pathlib import Path

import torch
from transformers import AutoModelForCausalLM, AutoTokenizer

import policy_news
import topic_filters as tf

HERE = Path(__file__).parent
SYSTEM = (HERE / "prompts" / "system.txt").read_text(encoding="utf-8")
CATS = ["자유주제", "사회", "과학", "철학", "예체능"]
FIELDS = {"사회": "정치, 경제, 법과 제도, 노동, 복지, 교육 제도, 인권, 지역·인구 문제",
          "과학": "과학 기술, 인공지능, 환경·기후, 생명 과학, 의학, 우주",
          "철학": "윤리, 도덕, 행복, 자유, 정의, 인간의 본성, 옳고 그름의 기준",
          "예체능": "스포츠, 음악, 미술, 영화, 대중문화, 예술 교육",
          "자유주제": "분야 제한 없음"}
DEV_USERS = {t["user"] for l in open(HERE / "devset.jsonl", encoding="utf-8") for t in json.loads(l)["turns"]}

# 뉴스 요청에서 주제가 아닌 일반 표현(어간 2글자) — 이것만 있으면 "주제 없는 최신 이슈 요청"
NEWS_GENERIC = {"최근", "최신", "요즘", "뉴스", "이슈", "시사", "소식", "사회", "세상", "논제", "논술", "추천", "주제", "관련",
                "생각", "의견", "관점", "정리", "표현", "만들", "알려", "부탁", "제시", "어떤", "무엇", "많이", "자주", "언급",
                "화제", "사건", "너의", "내가", "좋겠", "필요", "논의", "토론", "이야", "기반", "바탕", "중심", "분야", "가지",
                "벌어", "현상", "뜨는", "일이", "일들", "적합", "이해", "변화", "흐름", "동향", "주목", "현재", "흥미", "재미", "가장",
                "언급", "받고", "논의", "되는", "중에", "찾아", "있나", "있니", "있어", "없나", "문제", "중요", "다루", "새로", "트렌", "요새", "근래", "핫한", "인기", "많은", "있을", "있는", "되는", "될까", "주세",
                "제안", "찾고", "있어", "해줘", "줘요", "드려", "들을", "속의", "보고", "싶어", "궁금", "말해", "들려", "오늘", "이번"}
# 청소년이 의견을 내기 어려운 행정·경제 기사 제목
ADMIN = re.compile(r"(부처|위원회 출범|자문기구|예산|세액|과징금|과태료|고시|입찰|담합|펀드|대출|수출|관세|재외공관|염전|증안|금융|공항|항만)")

RULES = SYSTEM[SYSTEM.index("## 좋은 논제와 나쁜 논제"):SYSTEM.index("## 카테고리 자동 전환")]


class Gen:
    def __init__(self, model="skt/A.X-4.0-Light", quant=None):
        """quant: None(bf16) / "4bit"(NF4) / "8bit" — 큰 모델(Qwen3-14B·32B)을 4090에 올릴 때 사용."""
        self.tok = AutoTokenizer.from_pretrained(model)
        self.tok.padding_side = "left"
        self.qwen3 = "qwen3" in model.lower()
        kw = {"dtype": torch.bfloat16, "device_map": "cuda"}
        if quant:
            from transformers import BitsAndBytesConfig
            kw["quantization_config"] = (BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4",
                                                            bnb_4bit_compute_dtype=torch.bfloat16, bnb_4bit_use_double_quant=True)
                                         if quant == "4bit" else BitsAndBytesConfig(load_in_8bit=True,
                                                                                     llm_int8_enable_fp32_cpu_offload=True))
            gpu = os.environ.get("GEN_MAX_GPU")  # 예: "15GiB" — GPU가 모자라면 남는 층을 CPU로
            if gpu:
                kw["device_map"] = "auto"
                kw["max_memory"] = {0: gpu, "cpu": "80GiB"}
                kw["quantization_config"].llm_int8_enable_fp32_cpu_offload = True
        self.model = AutoModelForCausalLM.from_pretrained(model, **kw).eval()

    @torch.no_grad()
    def batch(self, prompts, temperature=0.9, max_new_tokens=900):
        texts = [self.tok.apply_chat_template([{"role": "system", "content": s}, {"role": "user", "content": u}],
                                              tokenize=False, add_generation_prompt=True,
                                              **({"enable_thinking": False} if self.qwen3 else {})) for s, u in prompts]
        enc = self.tok(texts, return_tensors="pt", padding=True).to("cuda")
        out = self.model.generate(**enc, do_sample=True, temperature=temperature, top_p=0.95,
                                  max_new_tokens=max_new_tokens, pad_token_id=self.tok.pad_token_id)
        res = []
        for row in out[:, enc["input_ids"].shape[1]:]:
            t = self.tok.decode(row, skip_special_tokens=False).split("<|im_end|>")[0]
            res.append(re.sub(r"<think>.*?</think>", "", t, flags=re.S).replace("<|endoftext|>", "").strip())
        return res


def jload(text):
    s = re.sub(r"```(?:json)?", "", text)
    for a, b in (("{", "}"), ("[", "]")):
        i, j = s.find(a), s.rfind(b)
        if 0 <= i < j:
            try:
                return json.loads(s[i:j + 1])
            except json.JSONDecodeError:
                pass
    return None


# ---------- 1단계: 사용자 요청 문장 생성 ----------
REQ_KINDS = {
    "general": "그 분야에서 논제를 추천해 달라는 짧은 요청(예: 어떤 종류의 논제를 원하는지 말함)",
    "topic": "구체적인 주제 하나를 말하며 그 주제로 논제를 달라는 요청",
    "news": "최신 이슈, 요즘 뉴스, 최근 소식을 바탕으로 논제를 달라는 요청(구체적인 주제나 사건 이름은 말하지 않음)",
    "clear": "그 분야에만 속하는 것이 분명한 구체적인 주제 하나를 말하며 논제를 달라는 요청(다른 분야로도 볼 수 있는 주제는 피함)",
    "easy": "앞서 받은 논제가 어려우니 더 쉬운 논제로 다시 달라는 요청(분야는 말하지 않음)",
    "again": "앞서 받은 논제 말고 다른 논제로 다시 달라는 요청(분야는 말하지 않음)",
}


def gen_requests(g, cat, kind, n=15):
    sys = "당신은 데이터 작성 도우미입니다. 지시한 형식의 JSON만 출력합니다."
    field = "" if kind in ("easy", "again") else f"분야: {cat}({FIELDS[cat]})\n"
    u = (f"청소년 학습자가 논술 논제 추천 앱의 채팅창에 입력할 만한 문장을 {n}개 만드세요.\n{field}"
         f"종류: {REQ_KINDS[kind]}\n말투는 반말·존댓말을 섞고, 길이와 표현을 다양하게, 주제가 서로 겹치지 않게 합니다.\n"
         f"JSON 문자열 배열 하나만 출력합니다.")
    out = []
    for t in g.batch([(sys, u)] * (4 if kind == "news" else 2), temperature=1.0):
        arr = jload(t)
        if isinstance(arr, list):
            out += [x.strip() for x in arr if isinstance(x, str) and 4 <= len(x.strip()) <= 60]
    if kind == "news":  # 최신 이슈를 달라는 요청만(짧은 것)
        out = [x for x in out if re.search(r"(뉴스|이슈|최근|요즘|최신|시사)", x) and len(x) <= 35]
        if len(out) < 6:  # 생성이 모자라면 기본 문장으로 보충
            f = "" if cat == "자유주제" else f"{cat} "
            out += [f"최신 {f}이슈로 논제 추천해 줘", f"요즘 {f}뉴스로 논제 만들어 주세요", f"최근 {f}이슈 중에 쓸 만한 논제 있어?",
                    f"요새 화제인 {f}뉴스로 논술 주제 부탁해요", f"최신 뉴스 기반 {f}논제 보여 줘", f"최근 {f}시사 이슈로 논제 줘"]
    if kind == "again":
        out = [x for x in out if not re.search(r"(하나만|한 개|하나 더|한 가지)", x)]
    if kind == "general":
        out = [x for x in out if not re.search(r"(깊이|심층|어려운|전문적|난이도)", x)]
    uniq = []
    for x in out:
        if x not in DEV_USERS and not any(tf.too_similar(x, y, 0.7) for y in uniq):
            uniq.append(x)
    return uniq


# ---------- 2단계: 논제 생성(생성용 지시) ----------
def topic_prompt(cat, user, easy=False, avoid=(), article=None, n=10):
    s = ("당신은 청소년 논술 논제를 만드는 출제자입니다. 지시한 JSON만 출력합니다.\n\n" + RULES)
    parts = [f"카테고리: {cat}({FIELDS[cat]})", f"사용자 요청: {user}"]
    if easy:
        field = "" if cat == "자유주제" else f"반드시 {cat} 분야({FIELDS[cat]})의 논제여야 하며, "
        parts.append(f"난이도: 쉬움. {field}청소년이 일상에서 겪는 장면에서 출발하고 배경지식 없이 쓸 수 있게 만드세요. "
                     "정답이 정해진 지식 질문은 피하세요.")
    if article:
        parts.append(f"아래 기사에서 청소년이 찬반이나 주장을 펼 수 있는 쟁점을 찾아 논제를 만드세요. 정책 설명을 그대로 묻지 마세요.\n"
                     f"기사 제목: {article['title']}\n기사 요약: {article['summary'][:400]}")
    if avoid:
        parts.append("다음 논제와 겹치지 않게 하세요: " + " / ".join(avoid))
    parts.append(f'서로 다른 관점의 논제 {n}개와, 사용자에게 건넬 친근한 안내 한 문장(30자 안팎)을 아래 JSON으로 출력하세요.\n'
                 '{"message": "...", "topics": [{"question": "...", "instruction": "..."}]}\n'
                 'question은 물음표로 끝나는 질문 한 문장 또는 "~에 대해 논하시오."로 끝나는 지시문입니다.')
    return s, "\n".join(parts)


def respond(cat, message, topics, changed=False, sources=()):
    return json.dumps({"category": cat, "category_changed": changed, "message": message,
                       "topics": topics, "news_sources": list(sources)}, ensure_ascii=False)


def make_topics(g, jobs):
    """jobs: [(key, (sys,user))] → {key: (message, [후보...])} — 한 번에 배치 생성."""
    res = {}
    for i in range(0, len(jobs), 8):
        chunk = jobs[i:i + 8]
        for (key, _), text in zip(chunk, g.batch([p for _, p in chunk])):
            d = jload(text)
            if isinstance(d, dict) and isinstance(d.get("topics"), list):
                prev = res.get(key, ("", []))
                res[key] = (prev[0] or str(d.get("message") or "").strip(), prev[1] + d["topics"])
    return res


BAD_MSG = ("후보", "다음은", "목록", "형태로", "구성되", "제시되")


def good_msg(m):
    return isinstance(m, str) and 5 <= len(m) <= 50 and not any(b in m for b in BAD_MSG)


def fill(g, prompt, k=2, exclude=(), ignore_text="", ground_text=None, ground_title="", rounds=3):
    """같은 생성용 지시로 최대 rounds번 생성하며 검사를 통과한 논제 k개를 모은다. (message, topics)"""
    cands, msgs = [], []
    for _ in range(rounds):
        for text in g.batch([prompt, prompt]):
            d = jload(text)
            if isinstance(d, dict) and isinstance(d.get("topics"), list):
                cands += d["topics"]
                msgs.append(d.get("message"))
        tp = tf.pick(cands, k=k, exclude=exclude, ignore_text=ignore_text, ground_text=ground_text, ground_title=ground_title)
        if len(tp) == k:
            break
    return next((m.strip() for m in msgs if good_msg(m)), ""), tp


def u_tag(cat, text):
    return f"[현재 카테고리: {cat}]\n{text}"


# ---------- 3단계: 대화 조립 ----------
def build(g, n, seed=0, only=None):
    rnd = random.Random(seed)
    news_items = policy_news.fetch_recent(14)
    reqs = {(c, k): gen_requests(g, c, k) for c in CATS for k in ("general", "topic", "news", "clear")}
    reqs_easy, reqs_again = gen_requests(g, "자유주제", "easy"), gen_requests(g, "자유주제", "again")
    print("요청 문장:", {f"{c}/{k}": len(v) for (c, k), v in reqs.items()}, "easy", len(reqs_easy), "again", len(reqs_again), flush=True)

    plan = []  # (종류, 인자)
    kinds = ["single"] * 45 + ["switch"] * 15 + ["news"] * 15 + ["memory"] * 15 + ["again"] * 10
    if only:
        kinds = [only]
    for _ in range(n):
        plan.append(rnd.choice(kinds))

    out, stats, used_q = [], {}, []
    for idx, kind in enumerate(plan):
        cat = rnd.choice(CATS)
        msgs = [{"role": "system", "content": SYSTEM}]
        ok = True
        try:
            if kind == "single":
                user = rnd.choice(reqs[(cat, rnd.choice(["general", "topic"]))])
                m, tp = fill(g, topic_prompt(cat, user), ignore_text=user, exclude=used_q[-400:])
                ok = len(tp) == 2 and bool(m)
                msgs += [{"role": "user", "content": u_tag(cat, user)},
                         {"role": "assistant", "content": respond(cat, m, tp)}]
            elif kind == "switch":
                cur = rnd.choice([c for c in CATS if c not in ("자유주제",)])
                target = rnd.choice([c for c in CATS if c not in ("자유주제", cur)])
                user = rnd.choice(reqs[(target, "clear")])
                _, tp = fill(g, topic_prompt(target, user), ignore_text=user)
                ok = len(tp) == 2
                msg = f"{target} 주제를 요청하셔서 {target} 카테고리에서 추천했어요."  # 노션 개편 문서의 문구
                msgs += [{"role": "user", "content": u_tag(cur, user)},
                         {"role": "assistant", "content": respond(target, msg, tp, changed=True)}]
            elif kind == "news":
                ncat = cat
                user = rnd.choice(reqs[(ncat, "news")])
                scored = policy_news.search_news(query=user, category=ncat, k=5, with_score=True)
                theme = tf._stems(user) - NEWS_GENERIC
                def relevant(a):
                    text = a["title"] + " " + a["summary"]
                    if tf.ADULT.search(a["title"]) or ADMIN.search(a["title"]):
                        return False
                    if theme:  # 요청에 구체적 주제가 있으면 기사가 그 주제와 맞아야 함
                        return bool(theme & tf._stems(text))
                    return ncat == "자유주제" or a["score"] >= 2
                arts = [a for a in scored["articles"] if relevant(a)]
                for a in scored["articles"]:
                    a.pop("score", None)
                res = {k: v for k, v in scored.items()}

                tp, used, seen, mlist = [], [], [], []
                for a in arts:  # 기사마다 기사에 근거한 논제를 1~2개씩
                    need = 2 - len(tp)
                    if need <= 0:
                        break
                    m, pk = fill(g, topic_prompt(ncat, user, article=a, n=5), k=need, exclude=seen,
                                 ground_text=a["title"] + " " + a["summary"], ground_title=a["title"], rounds=2)
                    if pk:
                        tp += pk; seen += [x["question"] for x in pk]; used.append(a); mlist.append(m)
                msg = next((x for x in mlist if x), "")
                if len(tp) < 2 or not msg:
                    # 사용자 결정(2026-12-08, A안): 관련 뉴스로 2개를 못 채우면 억지로 채우지 않고 일반 논제로
                    kind = "news_fallback"
                    msg = "관련된 최신 뉴스가 적어서, 일반 논제로 추천했어요."
                    _, tp = fill(g, topic_prompt(ncat, "이 분야에서 생각해 볼 만한 논제를 추천해 줘"), exclude=used_q[-400:])
                    used = []
                ok = len(tp) == 2
                src = [{"title": a["title"], "press": a["press"], "date": a["date"], "url": a["url"]} for a in used]
                msgs += [{"role": "user", "content": u_tag(ncat, user)},
                         {"role": "assistant", "content": "",
                          "tool_calls": [{"function": {"name": "search_news", "arguments": {"query": user, "category": ncat}}}]},
                         {"role": "tool", "content": json.dumps(res, ensure_ascii=False)},
                         {"role": "assistant", "content": respond(ncat, msg, tp, sources=src)}]
            elif kind in ("memory", "again"):
                c1 = rnd.choice(CATS)
                u1 = rnd.choice(reqs[(c1, "general")])
                m1, t1 = fill(g, topic_prompt(c1, u1), ignore_text=u1, exclude=used_q[-400:])
                u2 = rnd.choice(reqs_easy if kind == "memory" else reqs_again)
                avoid = [t["question"] for t in t1]
                m2, t2 = fill(g, topic_prompt(c1, u2, easy=(kind == "memory"), avoid=avoid), exclude=avoid + used_q[-400:])
                ok = len(t1) == 2 and len(t2) == 2 and bool(m1) and bool(m2)
                msgs += [{"role": "user", "content": u_tag(c1, u1)},
                         {"role": "assistant", "content": respond(c1, m1, t1)},
                         {"role": "user", "content": u_tag(c1, u2)},
                         {"role": "assistant", "content": respond(c1, m2, t2)}]
                if kind == "memory" and ok:  # 사용자가 카테고리를 직접 바꾼 뒤에도 쉬운 논제 유지
                    c3 = rnd.choice([c for c in CATS if c not in (c1, "자유주제")])
                    u3 = rnd.choice(reqs[(c3, "general")])
                    _, t3 = fill(g, topic_prompt(c3, u3, easy=True), ignore_text=u3)
                    ok = len(t3) == 2
                    msg3 = f"쉬운 {c3} 논제로 추천해드릴게요."  # 노션 개편 문서의 시나리오 문구
                    msgs += [{"role": "user", "content": u_tag(c3, u3)},
                             {"role": "assistant", "content": respond(c3, msg3, t3)}]
        except Exception as e:  # 생성 실패는 버리고 계속
            ok = False
            print("error", kind, e, flush=True)
        stats[kind] = stats.get(kind, [0, 0])
        stats[kind][1] += 1
        if ok:
            stats[kind][0] += 1
            for m in msgs:
                if m["role"] == "assistant" and m["content"]:
                    used_q += [t["question"] for t in json.loads(m["content"])["topics"]]
            out.append({"id": f"g{idx:05d}", "kind": kind, "messages": msgs})
        if idx % 10 == 0:
            print(idx, {k: f"{a}/{b}" for k, (a, b) in stats.items()}, flush=True)
    return out, stats


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=100)
    ap.add_argument("--out", default=str(HERE / "train_pilot.jsonl"))
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--only", choices=["single", "switch", "news", "memory", "again"])
    a = ap.parse_args()
    torch.manual_seed(a.seed)
    t0 = time.time()
    g = Gen()
    data, stats = build(g, a.n, a.seed, a.only)
    with open(a.out, "w", encoding="utf-8") as f:
        for d in data:
            f.write(json.dumps(d, ensure_ascii=False) + "\n")
    print("완료", len(data), "개 /", {k: f"{x}/{y}" for k, (x, y) in stats.items()}, f"{time.time() - t0:.0f}초")


if __name__ == "__main__":
    main()
