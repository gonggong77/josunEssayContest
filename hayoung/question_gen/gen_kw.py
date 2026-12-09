"""파인튜닝 데이터 생성 v2: [카테고리 + 키워드] → 논제 2개 (구현방식_v2.md).

- 학습 데이터는 카테고리, 키워드, 논제 세 가지만 담는다. 난이도·기사 등 조건은 학습하지 않는다(서비스에서 서버가 덧붙임).
- 기본 난이도는 '보통'(사용자 결정): 생성할 때 보통 기준으로 만들고, 저장할 때는 지시 없이 저장 → 지시가 없으면 보통.
- 구성: 맞는 짝 90%, 키워드 없음 10%. 엇갈린 짝은 만들지 않는다(사용자 결정, 2026-12-08). 이전 판은 gen_kw_v2a.py.
- 키워드와 논제는 모두 A.X 4.0 Light가 생성하고 topic_filters로 거른다. 2개를 못 채우면 버린다.

사용(서버): python gen_kw.py --n 30 --out train_kw_smoke.jsonl
"""
import argparse, json, random, re, time
from pathlib import Path

import torch

import topic_filters as tf
from gen_data import Gen, jload

HERE = Path(__file__).parent
GEN_SYSTEM = (HERE / "prompts" / "gen_system.txt").read_text(encoding="utf-8")
DIFF = (HERE / "prompts" / "difficulty.txt").read_text(encoding="utf-8")
COMMON = DIFF[DIFF.index("[공통]") + 4:DIFF.index("[쉬움]")].strip()
NORMAL = DIFF[DIFF.index("[보통]") + 4:DIFF.index("[어려움]")].strip()
RULES = (HERE / "prompts" / "topic_rules.txt").read_text(encoding="utf-8")  # 사용자 검토 메모 반영 기준
# 데이터 전체에서 한 주제로 몰리지 않게(사용자 메모: AI·기본소득·탄소중립·우주 반복)
THEMES = {"AI": r"(AI|인공지능)", "기본소득": r"기본소득", "탄소·기후": r"(탄소|기후|온난화)", "우주": r"(우주|화성|달 탐사)",
          "급식": r"급식", "아르바이트": r"(아르바이트|노동 시간)", "SNS": r"(SNS|소셜)"}
THEME_CAP = 0.04
FIELDS = {"사회": "정치, 경제, 법과 제도, 노동, 복지, 교육 제도, 인권, 지역·인구 문제",
          "과학": "과학 기술, 인공지능, 환경·기후, 생명 과학, 의학, 우주",
          "철학": "윤리, 도덕, 행복, 자유, 정의, 인간의 본성, 옳고 그름의 기준",
          "예체능": "스포츠, 음악, 미술, 영화, 대중문화, 예술 교육",
          "자유주제": "분야 제한 없음"}
FOUR = ["사회", "과학", "철학", "예체능"]


def service_messages(cat, kw, topics):
    """저장 형식 = 서비스 2단계 입력 형식(지시 없음 = 보통)."""
    return [{"role": "system", "content": GEN_SYSTEM},
            {"role": "user", "content": f"[카테고리] {cat}\n[키워드] {kw or '없음'}"},
            {"role": "assistant", "content": json.dumps({"topics": topics}, ensure_ascii=False)}]


# ---------- 키워드 모으기 ----------
JUDGE = (HERE / "prompts" / "judge.txt").read_text(encoding="utf-8")


def keep_fieldless(g, words, batch=16):
    """서비스 1단계와 같은 판단 프롬프트로 키워드 자체의 분야(field)를 판정해 '없음'만 남긴다."""
    keep = []
    for i in range(0, len(words), batch):
        chunk = words[i:i + batch]
        prompts = [(JUDGE, f"[현재 카테고리: 자유주제]\n[요청] {w}로 논제 줘") for w in chunk]
        for w, t in zip(chunk, g.batch(prompts, temperature=0.01, max_new_tokens=150)):
            d = jload(t)
            if isinstance(d, dict) and d.get("field") == "없음":
                keep.append(w)
    return keep


def gen_keywords(g, cat, n=40, rounds=3):
    sys_ = "당신은 데이터 작성 도우미입니다. 지시한 형식의 JSON만 출력합니다."
    if cat == "없음":
        u = (f"중고등학생이 잘 아는 구체적인 것 중, 사회·과학·철학·예체능 어느 분야에도 딱 속하지 않는 소재 {n}개를 만드세요. "
             "예: 구미호, 해태, 흥부와 놀부, 샌드위치, 마라탕, 편의점, 수학여행, 반려견, 종이접기. "
             "'전설의 동물'처럼 막연한 묶음 이름이나 '고딕'처럼 사조·학술 이름은 쓰지 않습니다. 짧은 명사구로, 서로 겹치지 않게. "
             "JSON 문자열 배열 하나만 출력합니다.")
    else:
        u = (f"중고등학생이 논술 주제로 쓸 만한 '{cat}' 분야({FIELDS[cat]})의 키워드 {n}개를 만드세요. "
             "청소년의 생활과 관련 있거나 뉴스·교과서에서 접할 수 있는 구체적인 것으로, 짧은 명사구로, 서로 겹치지 않게. "
             "직장·투자·연금처럼 성인 중심 소재, 학술 용어(예: 자연법, 효용), 코로나처럼 지난 쟁점, 성소수자처럼 민감한 주제는 빼세요. "
             "JSON 문자열 배열 하나만 출력합니다.")
    out = []
    for _ in range(rounds):
        for t in g.batch([(sys_, u)] * 2, temperature=1.0, max_new_tokens=700):
            arr = jload(t)
            if isinstance(arr, list):
                out += [x.strip() for x in arr if isinstance(x, str) and 2 <= len(x.strip()) <= 20]
    uniq = []
    for x in out:
        if tf.ADULT.search(x) or tf.SENSITIVE.search(x) or tf.OUTDATED.search(x) or any(x == y or tf.too_similar(x, y, 0.8) for y in uniq):
            continue
        uniq.append(x)
    return uniq


# ---------- 논제 생성(생성용 지시: 저장하지 않음) ----------
def topic_prompt(cat, kw, mode, avoid=()):
    s = "당신은 청소년 논술 논제를 만드는 출제자입니다. 지시한 JSON만 출력합니다.\n\n" + RULES
    parts = [f"카테고리: {cat}({FIELDS[cat]})"]
    if mode == "match":
        parts.append(f"키워드: {kw}\n모든 논제는 '{kw}'에 관한 것이어야 합니다.")
    elif mode == "cross":
        parts.append(
            f"키워드: {kw}\n'{kw}'은(는) {cat} 분야에 딱 맞는 소재가 아닙니다. '{kw}'을(를) 소재로만 쓰고, "
            f"질문은 {cat}의 관점({FIELDS[cat]})에서 던지세요.\n"
            f"- '{kw}'의 실제 특징(모양, 쓰임, 비유적 의미)이나 학생이 아는 장면·줄거리에서 쟁점을 끌어내세요.\n"
            f"- 작품 분석('~로 해석될 수 있는가', '~을 반영하는가')을 하지 말고, '{kw}'에 {cat} 용어를 그냥 갖다 붙이지 마세요.\n"
            "- 예(철학 + 샌드위치): \"재료를 다 바꾼 샌드위치도 같은 샌드위치인가?\" / "
            "예(사회 + 마라탕): \"청소년에게 아주 매운 음식 판매를 제한해야 하는가?\" / "
            "예(철학 + 구미호): \"구미호처럼 좋은 목적을 위해 나쁜 수단을 쓰는 것은 정당한가?\"")
    else:
        extra = " 학교·가정·친구·SNS·소비·동네처럼 생활 주제를 고루 섞으세요." if cat == "자유주제" else ""
        parts.append("키워드: 없음. 이 카테고리 안에서 서로 다른 소재로 고르세요." + extra)
    parts.append("난이도: 보통. " + NORMAL.replace("\n", " ") + "\n" + COMMON.replace("\n", " "))
    if avoid:
        parts.append("다음 논제와 겹치지 않게 하세요: " + " / ".join(avoid))
    parts.append('서로 다른 관점의 논제 10개를 아래 JSON으로 출력하세요.\n'
                 '{"topics": [{"question": "...", "instruction": "..."}]}\n'
                 'question은 위 기준을 지킨, 물음표로 끝나는 짧은 질문 한 문장(60자 이내), '
                 'instruction은 "자신의 입장을 정하고 근거를 들어 논하시오."처럼 쓰기 안내 한 문장입니다.')
    return s, "\n".join(parts)


# 생성 기준(topic_rules.txt)의 좋은 예·예시 문장: 키워드와 상관없이 베낀 논제를 거르는 데 쓴다
RULE_EXAMPLES = [e for e in re.findall(r'"([^"]+\?)"', RULES) if "~" not in e and len(e) >= 15]  # 틀 문장("~해도 되는가?")은 제외


def copies_example(q, kw):
    """기준 예시를 베낀 논제인지(예시가 키워드 관련이면 봐줌)."""
    kws = tf._stems(kw)
    qs = tf._stems(q)
    for ex in RULE_EXAMPLES:
        es = tf._stems(ex)
        common = qs & es
        if len(common) >= 3 and len(common) / min(len(qs), len(es)) >= 0.6 and not (kws & es):
            return True
    return False


VERIFY_SYS = "당신은 청소년 논술 논제를 검수하는 엄격한 편집자입니다. 지시한 JSON만 출력합니다."


def verify_prompt(cat, kw, qs):
    """후보 논제를 번호 목록으로 주고, 네 가지 검사를 모두 통과한 번호만 받는다."""
    lines = "\n".join(f"{i + 1}. {q}" for i, q in enumerate(qs))
    return VERIFY_SYS, (
        f"카테고리: {cat}\n키워드: {kw or '없음'}\n\n후보 논제:\n{lines}\n\n"
        "각 논제를 아래 네 가지로 검사하세요. 하나라도 어긋나면 불합격입니다.\n"
        "1. 찬반: 중학생이 찬성과 반대 양쪽 모두 그럴듯한 근거를 댈 수 있다. 상식적으로 답이 정해진 질문(예: 허락 없이 남의 사진을 올려도 되는가, 오염이 정당한가)은 불합격.\n"
        "2. 문장: 주어와 서술어가 맞는 자연스러운 한국어 문장이다(예: '~은 스포츠 발전에 정당한가', '공동체 의식은 불평등을 해소해야 하는가'는 불합격).\n"
        "3. 구체성: 누가 무엇을 하는지 분명하다. '규제를 강화해야', '지원을 늘려야'처럼 무엇을 어떻게 하는지 없는 질문은 불합격.\n"
        "4. 사실·관련성: 이미 시행 중이거나 이미 법으로 정해진 것을 묻지 않고(예: 선거 연령 18세, 급식 원산지 표시, 체벌 금지), "
        "키워드나 카테고리와 억지로 엮은 엉뚱한 상황이 아니다.\n\n"
        '{"pass": [합격한 번호들], "fail": {"번호": "불합격 이유 한 마디"}} 형식으로 출력하세요.')


def verify(g, items):
    """items: [(cat, kw, [question...])] → 각 항목의 합격 질문 집합."""
    outs = g.batch([verify_prompt(c, k, qs) for c, k, qs in items], temperature=0.1, max_new_tokens=600)
    res = []
    for (c, k, qs), text in zip(items, outs):
        d = jload(text)
        ok = set()
        if isinstance(d, dict) and isinstance(d.get("pass"), list):
            for n in d["pass"]:
                try:
                    if 1 <= int(n) <= len(qs):
                        ok.add(qs[int(n) - 1])
                except (TypeError, ValueError):
                    pass
        res.append(ok)
    return res


def on_keyword(q, kw):
    """맞는 짝: 논제에 키워드 핵심어(앞 2글자)가 들어 있는지."""
    stems = {w[:2] for w in re.findall(r"[가-힣A-Za-z0-9]{2,}", kw)}
    return any(s in q for s in stems)


def over_cap(q, used_q):
    """이미 쓴 논제 중 같은 주제 비율이 THEME_CAP을 넘으면 그 주제 논제는 더 받지 않는다(50개 이후부터)."""
    if len(used_q) < 50:
        return False
    for pat in THEMES.values():
        if re.search(pat, q) and sum(1 for u in used_q if re.search(pat, u)) / len(used_q) >= THEME_CAP:
            return True
    return False


def build(g, n, seed=0, batch=8, jobs=None, do_verify=False):
    rnd = random.Random(seed)
    if jobs is None:
        kws = {c: gen_keywords(g, c) for c in FOUR}  # 엇갈린 짝을 없애서 분야 없는 키워드는 만들지 않음
        print("키워드 수:", {c: len(v) for c, v in kws.items()}, flush=True)
        jobs = []
    # 작업 목록 만들기(jobs를 주면 그대로 씀: 모델 비교용)
    for i in range(n if not jobs else 0):
        r = rnd.random()
        if r < 0.90:
            cat = rnd.choice(FOUR + ["자유주제"])
            src = rnd.choice(FOUR) if cat == "자유주제" else cat
            jobs.append({"cat": cat, "kw": rnd.choice(kws[src]), "mode": "match"})
        else:
            jobs.append({"cat": rnd.choice(FOUR + ["자유주제"]), "kw": "", "mode": "empty"})

    used_q, out, stats = [], [], {}
    for b in range(0, len(jobs), batch):
        chunk = jobs[b:b + batch]
        cands = [[] for _ in chunk]
        done = [None] * len(chunk)
        for _ in range(3):  # 최대 3회 생성
            todo = [i for i in range(len(chunk)) if done[i] is None]
            if not todo:
                break
            prompts = [topic_prompt(chunk[i]["cat"], chunk[i]["kw"], chunk[i]["mode"]) for i in todo]
            new = {}
            for i, text in zip(todo, g.batch(prompts, temperature=0.9)):
                d = jload(text)
                if isinstance(d, dict) and isinstance(d.get("topics"), list):
                    j = chunk[i]
                    c = [x for x in d["topics"] if isinstance(x, dict) and not tf.check(x.get("question"), j["cat"])]
                    if j["mode"] in ("match", "cross"):  # 키워드에서 벗어난 논제 제외
                        c = [x for x in c if on_keyword(str(x.get("question", "")), j["kw"])]
                    new[i] = c
            if do_verify and new:  # 큰 모델이 코드 검사 통과 후보를 한 번 더 검수
                keys = [i for i in new if new[i]]
                oks = verify(g, [(chunk[i]["cat"], chunk[i]["kw"], [x["question"].strip() for x in new[i]]) for i in keys])
                for i, ok in zip(keys, oks):
                    new[i] = [x for x in new[i] if x["question"].strip() in ok]
            for i in todo:
                cands[i] += new.get(i, [])
                pool = [x for x in cands[i] if isinstance(x, dict) and not over_cap(str(x.get("question", "")), used_q)
                        and not copies_example(str(x.get("question", "")), chunk[i]["kw"])]
                tp = tf.pick(pool, k=2, exclude=used_q, ignore_text=chunk[i]["kw"], category=chunk[i]["cat"])
                if len(tp) == 2:
                    done[i] = tp
        for j, tp in zip(chunk, done):
            st = stats.setdefault(j["mode"], [0, 0])
            st[1] += 1
            if tp:
                st[0] += 1
                used_q += [t["question"] for t in tp]
                out.append({"id": f"k{len(out):05d}", "category": j["cat"], "keyword": j["kw"], "mode": j["mode"],
                            "topics": tp, "messages": service_messages(j["cat"], j["kw"], tp)})
        print(b + len(chunk), {k: f"{a}/{t}" for k, (a, t) in stats.items()}, flush=True)
    return out, stats


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=30)
    ap.add_argument("--out", default=str(HERE / "train_kw_smoke.jsonl"))
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--model", default="skt/A.X-4.0-Light")
    ap.add_argument("--quant", choices=["4bit", "8bit"], default=None)
    ap.add_argument("--batch", type=int, default=8)
    ap.add_argument("--verify", action="store_true", help="생성 모델이 후보 논제를 한 번 더 검수")
    ap.add_argument("--jobs", default=None, help="비교용: 이 jsonl의 (category, keyword, mode)로 그대로 생성")
    a = ap.parse_args()
    torch.manual_seed(a.seed)
    t0 = time.time()
    g = Gen(a.model, a.quant)
    jobs = None
    if a.jobs:
        jobs = [{"cat": d["category"], "kw": d["keyword"], "mode": d["mode"]}
                for d in map(json.loads, open(a.jobs, encoding="utf-8"))]
    data, stats = build(g, a.n, a.seed, a.batch, jobs, a.verify)
    print("모델", a.model, a.quant or "bf16", flush=True)
    with open(a.out, "w", encoding="utf-8") as f:
        for d in data:
            f.write(json.dumps(d, ensure_ascii=False) + "\n")
    print("완료", len(data), "개 /", {k: f"{x}/{y}" for k, (x, y) in stats.items()}, f"{time.time() - t0:.0f}초")


if __name__ == "__main__":
    main()
