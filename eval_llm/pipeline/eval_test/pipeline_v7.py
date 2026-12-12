"""[v7: v5 + 3-5 Q1·Q2 "약함" 한정 문구, make_pipeline_v7.py] [v5: v4 + 3-2a·3-3·3-6·3-10 판정 범위 문구(너그러운 경계), make_pipeline_v5.py] [v4: v3 + 가림 표시 안내 한 줄, make_pipeline_v4.py] 평가시스템_구현명세.md 의 LLM 항목을 로컬 모델 호출만으로 돌리는 시험용 파이프라인.
- 기존 tools/ 코드(split_sentences, mattr, structure_judge)는 가져다 쓴다. 새 코드는 eval_test/ 에만 둔다.
- 호출 결과는 디스크 캐시에 저장(중단 후 이어하기). 같은 입력·같은 시드면 같은 응답.
- 맞춤법 API(바른AI)는 이번 시험에서 제외 → 명세 3-1의 7번(LLM 대체 경로).
"""
import hashlib
import json
import os
import re
import statistics
import sys
import time
import urllib.request
from collections import Counter
from fractions import Fraction as F
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import structure_judge as SJ          # noqa: E402

# v7: 3-5 Q1·Q2 문구 추가 (채택규칙 9장 결정 12). structure_judge.py 원본은 그대로 둔다.
_SJ_REPL = [
    ("(주제가 분명한지는 따지지 않는다.) 답: 있음/약함/없음",
     "(주제가 분명한지는 따지지 않는다.) 입장이나 주장을 밝히는 첫 문장도 글을 여는 도입으로 본다. "
     "\"약함\"은 첫 문장이 앞 내용을 전제로 해서 글을 열지 못할 때만 준다"
     "(예: '앞서', '그러면서', '~도'로 시작하는 기사 중간 문장, 남의 발언 인용으로 바로 시작하는 문장). 답: 있음/약함/없음"),
    ("Q2 전개: 시작에서 연 내용을 설명·근거·예로 풀어 나가는가. 답: 있음/약함/없음",
     "Q2 전개: 시작에서 연 내용을 설명·근거·예로 풀어 나가는가. "
     "\"약함\"은 시작 뒤에 풀어 나가는 문장이 한 문장뿐이거나, 시작과 다른 이야기만 늘어놓을 때만 준다. 답: 있음/약함/없음"),
    ("Q4 연결: 마무리가 시작과 전개에서 다룬 내용을 받는가. Q3이 \"없음\"이면 \"아니오\". 답: 예/아니오\n",
     "Q4 연결: 마무리가 시작과 전개에서 다룬 내용을 받는가. Q3이 \"없음\"이면 \"아니오\". 답: 예/아니오\n"
     "Q1·Q2에서는 근거가 충분히 깊은지, 글쓴이 자신의 주장인지는 따지지 않는다.\n"),
]
if "첫 문장이 앞 내용을 전제로 해서" not in SJ.PROMPT_TEMPLATE:
    for _a, _b in _SJ_REPL:
        assert SJ.PROMPT_TEMPLATE.count(_a) == 1, f"structure_judge 템플릿에서 못 찾음: {_a[:40]}"
        SJ.PROMPT_TEMPLATE = SJ.PROMPT_TEMPLATE.replace(_a, _b)
from split_sentences import split_sentences   # noqa: E402
import mattr as MT                    # noqa: E402

MODEL = "cookieshake/a.x-4.0-light-imatrix:q4_k_m"
MARK = "#@문장구분#"
MASK_NOTE = ("#@이름#, #@소속#은 개인정보를 가린 표시다. 그 자리에 사람 이름이나 소속이 있었다고 보고 읽는다. "
             "표시 자체를 단어·맞춤법·문장 표현의 오류나 판정 근거로 삼지 않는다.")


def v4_prompt(prompt):
    """v4: 가림 표시 안내 한 줄을 "JSON만 출력" 바로 앞 줄에 넣는다. 이미 있으면 그대로 둔다."""
    if MASK_NOTE in prompt:
        return prompt
    k = prompt.index("JSON만 출력")
    return prompt[:k] + MASK_NOTE + "\n" + prompt[k:]


def _sha(t):
    return hashlib.sha1(t.encode("utf8")).hexdigest()[:12]


PROMPT_HASH = _sha(Path(__file__).read_text(encoding="utf8") + SJ.PROMPT_TEMPLATE)
SPLITTER_HASH = _sha((ROOT / "tools" / "split_sentences.py").read_text(encoding="utf8"))
PROMPT_VERSION = f"pipeline_v7@{PROMPT_HASH}+split@{SPLITTER_HASH}"
LABEL_RE = re.compile(r"[⑴-⒇①-⑳]?\s*[\(\[][가-힣A-Za-z]{1,2}[\)\]]")


def norm(t):
    return re.sub(r"\s+", "", t or "")


# ---------------------------------------------------------------- LLM 호출 + 캐시
class LLM:
    def __init__(self, cache_dir, seed_base=0, model=MODEL):
        self.model = model
        self.cache = Path(cache_dir)
        self.cache.mkdir(parents=True, exist_ok=True)
        self.seed_base = seed_base
        self.calls = 0
        self.cache_hits = 0
        self.secs = 0.0

    def _raw(self, prompt, temp, seed):
        prompt = v4_prompt(prompt)
        key = hashlib.sha1(f"{self.model}|{temp}|{seed}|{prompt}".encode("utf8")).hexdigest()
        f = self.cache / f"{key}.txt"
        if f.exists():
            self.cache_hits += 1
            return f.read_text(encoding="utf8")
        # EVAL_LLM_URL(OpenAI 호환, 예: vLLM http://127.0.0.1:8002/v1)이 있으면 그쪽, 없으면 Ollama.
        # vLLM에서는 self.model 이 어댑터 이름(예: eval-lora)이다. JSON만 내게 하는 것은 Ollama format=json 과 같은 뜻.
        oai = os.environ.get("EVAL_LLM_URL")
        if oai:
            body = json.dumps({"model": self.model, "temperature": temp, "seed": seed, "max_tokens": 2500,
                               "response_format": {"type": "json_object"},
                               "messages": [{"role": "user", "content": prompt}]}).encode("utf8")
            url = oai.rstrip("/") + "/chat/completions"
        else:
            body = json.dumps({"model": self.model, "stream": False, "format": "json", "keep_alive": "30m",
                               "options": {"temperature": temp, "seed": seed, "num_ctx": 8192, "num_predict": 2500},
                               "messages": [{"role": "user", "content": prompt}]}).encode("utf8")
            url = "http://127.0.0.1:11434/api/chat"
        req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
        t0 = time.time()
        with urllib.request.urlopen(req, timeout=900) as r:
            d = json.loads(r.read())
            content = d["choices"][0]["message"]["content"] if oai else d["message"]["content"]
        self.secs += time.time() - t0
        self.calls += 1
        f.write_text(content, encoding="utf8")
        return content

    def ask(self, prompt, validate, temp=0.0, slot=0, retries=2):
        """validate(parsed) -> (ok, value_or_reason). 무효이면 시드를 바꿔 최대 retries번 다시 묻는다.
        돌려주는 값: (value 또는 None, 시도 횟수, 마지막 무효 사유)"""
        why = None
        for a in range(retries + 1):
            seed = self.seed_base + slot + 1000 * a
            t = temp if a == 0 else max(temp, 0.3)
            try:
                parsed = json.loads(self._raw(prompt, t, seed))
            except Exception as e:           # JSON 깨짐, 연결 오류
                why = f"형식오류:{type(e).__name__}"
                continue
            try:
                ok, val = validate(parsed)
            except Exception as e:
                ok, val = False, f"검사오류:{type(e).__name__}"
            if ok:
                return val, a + 1, None
            why = val
        return None, retries + 1, why

    def ask_n(self, prompt, validate, n=3, temp=0.3):
        """3회 호출 항목. 유효한 결과 목록과 실패 사유를 돌려준다."""
        vals, whys = [], []
        for k in range(n):
            v, _, why = self.ask(prompt, validate, temp=temp, slot=k)
            if v is not None:
                vals.append(v)
            else:
                whys.append(why)
        return vals, whys


# ---------------------------------------------------------------- 점수 규칙 (코드)
def ratio_score(good, total, bands=(F(95, 100), F(70, 100), F(30, 100))):
    r = F(good, total)
    return 3 if r >= bands[0] else 2 if r >= bands[1] else 1 if r >= bands[2] else 0


def grammar_score(err, total):
    e = F(err, total)
    return 3 if e == 0 else 2 if e < F(1, 10) else 1 if e <= F(3, 10) else 0


def specific_score(good, total):
    r = F(good, total)
    return 3 if r >= F(95, 100) else 2 if r >= F(70, 100) else 1 if r >= F(10, 100) else 0


def mattr_score(m):
    return 3 if m >= 0.68 else 2 if m >= 0.60 else 1 if m >= 0.50 else 0


def combine(scores):
    """2-3: 측정 가능한 기준 점수 평균의 내림. 하나뿐이면 그 점수. 없으면 None."""
    s = [x for x in scores if x is not None]
    if not s:
        return None
    return sum(s) // len(s) if len(s) > 1 else s[0]


def median_int(vals):
    return int(statistics.median(vals)) if vals else None


def numbered(sentences, start=1):
    return "\n".join(f"[{i}] {s}" for i, s in enumerate(sentences, start))


# ---------------------------------------------------------------- 문장 단위 판정 공통
def per_sentence(llm, sentences, instruction, labels, quote_labels, extra="", temp=0.0, slot=0, key_name="판정"):
    """문장마다 라벨 하나를 받는다. quote_labels 에 든 라벨이면 그 문장에서 글자 그대로 인용해야 한다."""
    prompt = (f"{instruction}\n\n라벨은 {' / '.join(labels)} 중 하나만 쓴다. "
              f"{'/'.join(quote_labels)} 라벨이면 quote에 해당 문장에서 글자 그대로 가져온 부분을 쓴다(없으면 빈 문자열). "
              f"문장은 모두 {len(sentences)}개다. 1번부터 {len(sentences)}번까지 빠짐없이 정확히 {len(sentences)}개를 판정한다.\n"
              f'JSON만 출력: {{"{key_name}": [{{"n": <문장 번호>, "label": "<{" 또는 ".join(labels)}>", "quote": "<인용 또는 빈 문자열>", "reason": "<한 문장>"}}, ...]}}\n\n'
              f"{extra}문장 목록:\n{numbered(sentences)}\n")
    n = len(sentences)

    def validate(p):
        arr = p.get(key_name)
        if not isinstance(arr, list):
            return False, "목록없음"
        seen = {}
        for it in arr:
            i = it.get("n")
            if not isinstance(i, int) or not 1 <= i <= n or i in seen:
                continue
            if it.get("label") not in labels:
                return False, "라벨오류"
            if it["label"] in quote_labels:
                q = norm(it.get("quote"))
                if len(q) < 2 or q not in norm(sentences[i - 1]):
                    return False, "인용없음"
            seen[i] = it
        if len(seen) != n:
            return False, "문장누락"
        return True, [seen[i] for i in range(1, n + 1)]

    return llm.ask(prompt, validate, temp=temp, slot=slot)


def ratio_item(name, area, kind, res, good_label, scorer, state="임시"):
    arr, tries, why = res
    if arr is None:
        return dict(이름=name, 영역=area, 유형=kind, score=None, measured=False, 사유=f"판정 실패({why})", 구간상태=state)
    good = sum(1 for it in arr if it["label"] == good_label)
    ev = [dict(문장=it["n"], 인용=it.get("quote"), 판정=it["label"], 이유=it.get("reason"))
          for it in arr if it["label"] != good_label][:3]
    return dict(이름=name, 영역=area, 유형=kind, score=scorer(good, len(arr)), measured=True,
                ratio=round(good / len(arr), 4), 시도=tries, 근거=ev, 구간상태=state)


# ---------------------------------------------------------------- 항목 판정
def item_grammar(llm, S):
    ins = ("너는 한국어 맞춤법·문법 검사자다. 학생이 쓴 글의 각 문장에 맞춤법, 띄어쓰기, 문법(호응·조사·어미) 오류가 있는지 판정한다. "
           "문체나 내용의 좋고 나쁨은 보지 않는다. 오류가 없으면 '오류 없음', 있으면 '오류 있음'이다.")
    arr, tries, why = per_sentence(llm, S, ins, ["오류 없음", "오류 있음"], ["오류 있음"])
    if arr is None:
        return dict(이름="문법의 정확성", 영역="표현", 유형="A", score=None, measured=False, 사유=f"판정 실패({why})", 구간상태="임시")
    err = sum(1 for it in arr if it["label"] == "오류 있음")
    ev = [dict(문장=it["n"], 인용=it["quote"], 판정="오류", 이유=it.get("reason"), 출처="LLM") for it in arr if it["label"] == "오류 있음"][:3]
    return dict(이름="문법의 정확성", 영역="표현", 유형="A", score=grammar_score(err, len(arr)), measured=True,
                ratio=round(err / len(arr), 4), 출처="LLM", 사유="맞춤법 API 미사용(시험 제외)", 시도=tries, 근거=ev, 구간상태="임시")


def content_tokens_by_sentence(S):
    return [MT.lemmas(s) for s in S]


def mattr_part(llm, S):
    per = content_tokens_by_sentence(S)
    flat = [(w, i) for i, ws in enumerate(per, 1) for w in ws]
    cnt = Counter(w for w, _ in flat)
    first = {}
    for k, (w, _) in enumerate(flat):
        first.setdefault(w, k)
    cands = sorted(cnt, key=lambda w: (-cnt[w], first[w]))[:10]
    cands = [w for w in cands if cnt[w] >= 2]
    labels3 = ["핵심 용어", "바꿀 수 있는 반복", "동음이의어"]
    votes = {w: [] for w in cands}
    groups = {w: [] for w in cands}
    judged = 0
    if cands:
        ctx = []
        for w in cands:
            nums = sorted({i for ww, i in flat if ww == w})[:4]
            ctx.append(f"- {w} (총 {cnt[w]}회) 쓰인 문장: " + " / ".join(f"[{i}] {S[i - 1][:80]}" for i in nums))
        prompt = ("글에서 자주 반복된 단어들이다. 단어마다 문맥을 보고 하나를 고른다.\n"
                  "핵심 용어: 논제와 요점을 설명하는 개념어라 반복이 자연스럽다.\n"
                  "바꿀 수 있는 반복: 다른 말로 바꿔 쓸 수 있는데 반복했다.\n"
                  "동음이의어: 문장에 따라 서로 다른 뜻으로 쓰였다(이때 groups에 뜻별 문장 번호 묶음을 쓴다).\n"
                  'JSON만 출력: {"단어": [{"word": "<단어>", "label": "<핵심 용어 또는 바꿀 수 있는 반복 또는 동음이의어>", "groups": "<동음이의어일 때만 뜻별 문장 번호 묶음, 아니면 빈 목록>", "reason": "<한 문장>"}, ...]}\n\n'
                  + "\n".join(ctx) + f"\n\n문장 수: {len(S)}\n")

        def validate(p):
            arr = p.get("단어")
            if not isinstance(arr, list):
                return False, "목록없음"
            got = {}
            for it in arr:
                if it.get("word") in votes and it.get("label") in labels3:
                    got[it["word"]] = it
            if len(got) != len(cands):
                return False, "단어누락"
            return True, got

        runs, whys = llm.ask_n(prompt, validate, n=3, temp=0.3)
        judged = len(runs)
        for r in runs:
            for w, it in r.items():
                votes[w].append(it["label"])
                if it["label"] == "동음이의어" and isinstance(it.get("groups"), list):
                    groups[w].append(it["groups"])
    final = {}
    for w in cands:
        c = Counter(votes[w])
        lab = next((l for l, k in c.most_common() if k >= 2), "바꿀 수 있는 반복")   # 다수 없으면 바꿀 수 있는 반복
        final[w] = lab
    core = [w for w in cands if final[w] == "핵심 용어"][:5]
    homs = [w for w in cands if final[w] == "동음이의어" and groups[w]]
    # 동음이의어: 뜻별로 다른 단어로 센다
    toks = []
    for i, ws in enumerate(per, 1):
        for w in ws:
            if w in homs:
                g = next((k for k, grp in enumerate(groups[w][0]) if isinstance(grp, list) and i in grp), 0)
                w = f"{w}#{g}"
            toks.append((w, i))
    all_w = [w for w, _ in toks]
    kept = [w for w, _ in toks if w.split("#")[0] not in core]
    if len(kept) >= 50:
        m, used, n_content = MT.mattr(kept), core, len(kept)
    else:
        m, used, n_content = MT.mattr(all_w), [], len(all_w)
    ev = [dict(문장=None, 인용=w, 판정=final[w], 이유=f"{cnt[w]}회 반복") for w in cands][:3]
    base = dict(이름="다양성", MATTR=None if m is None else round(m, 4), 제외한_핵심용어=used, 내용어수=n_content,
                호출=dict(성공=judged, 후보=cands, 라벨=final), 근거=ev, 구간상태="임시")
    if m is None:
        return dict(base, score=None, measured=False, 사유=f"내용어 {n_content}개라 측정 불가(최소 50)")
    return dict(base, score=mattr_score(m), measured=True)


def item_vocab(llm, S):
    ins = ("너는 한국어 단어 사용 검사자다. 각 문장에서 문맥에 맞지 않거나 어색한 단어 선택(예: '회사를 올렸다' → '회사를 설립했다'가 알맞다)이 있는지 판정한다. "
           "맞춤법·띄어쓰기 오류는 보지 않는다. 단어가 알맞으면 '적절', 어색한 단어가 있으면 '부적절'이다. quote에는 부적절한 단어가 든 부분을 쓴다. 부적절로 보는 것: 문맥과 뜻이 맞지 않는 단어, 함께 쓰지 않는 단어 짝(예: '경제력이 많다' → '경제력이 높다'), 글에 어울리지 않는 구어('근데', '그치만' 등). 부적절로 보지 않는 것: 맞춤법·오타, 조사·어미 오류, 문장 전체 구조의 어색함, 뜻이 통하는 딱딱하거나 덜 세련된 표현. 애매하면 적절로 본다.")
    res = per_sentence(llm, S, ins, ["적절", "부적절"], ["부적절"])
    a = ratio_item("적절성", "표현", "A", res, "적절", ratio_score)
    b = mattr_part(llm, S)
    score = combine([a["score"], b["score"]])
    return dict(이름="단어 사용의 적절성", 영역="표현", 유형="A+D", score=score, measured=score is not None, 기준=[a, b],
                근거=a.get("근거", []), 구간상태="임시")


def structure_stats(S):
    k = MT._kiwi or None
    if k is None:
        MT.lemmas("초기화")
        k = MT._kiwi
    lens = [len(s) for s in S]
    firsts = Counter(s.split()[0] for s in S if s.split())
    s1 = max(firsts.values()) / len(S)
    s2 = statistics.pstdev(lens) / (sum(lens) / len(lens))
    ecs, ec_sent, maj = Counter(), 0, Counter()
    for s in S:
        toks = k.tokenize(LABEL_RE.sub(" ", s))
        e = [t.form for t in toks if t.tag == "EC" and t.form not in ("지", "다고", "라고")]
        ecs.update(e)
        ec_sent += bool(e)
        maj.update(t.form for t in toks if t.tag == "MAJ")
    s4 = (max(maj.values()) / sum(maj.values())) if maj else None
    return dict(S1_시작반복=round(s1, 3), S2_길이변동=round(s2, 3), S3_연결어미종류=len(ecs),
                S3_연결어미문장비율=round(ec_sent / len(S), 3), S4_접속부사최다비중=None if s4 is None else round(s4, 3),
                접속부사수=sum(maj.values()))


def item_style(llm, S):
    lens_ok = sum(1 for s in S if 10 <= len(s) <= 140)
    a_score = ratio_score(lens_ok, len(S))
    out_of = [dict(문장=i, 인용=s[:60], 판정="길이 범위 밖", 이유=f"{len(s)}자") for i, s in enumerate(S, 1) if not 10 <= len(s) <= 140][:3]
    a = dict(이름="문장 길이", score=a_score, measured=True, ratio=round(lens_ok / len(S), 4), 근거=out_of, 구간상태="임시")
    stats = structure_stats(S) if len(S) >= 1 else {}
    prompt = ("너는 문장 표현의 구조 다양성을 평가한다. 아래 문장 목록과 통계를 보고 0~3점을 매긴다.\n"
              "3 유창하게 적절히 사용(문장 시작·길이·연결 방식이 다양하고 자연스럽다) / 2 다양하게 쓰려고 시도함 / "
              "1 다소 부족함(비슷한 구조가 자주 반복된다) / 0 천편일률(거의 모든 문장이 같은 틀이다)\n"
              "1점과 2점의 경계: 같은 틀(같은 문장 시작, 같은 연결어미·종결 형태)이 문장의 3분의 2 이상에서 되풀이될 때만 1점 이하다. 그보다 적거나, 틀을 바꿔 쓴 문장이 몇 개라도 있으면 2점 이상이다. 애매하면 높은 점수를 준다.\n"
              "근거 문장 2~3개를 글자 그대로 인용하고 문장 번호를 쓴다.\n"
              f"통계: {json.dumps(stats, ensure_ascii=False)}\n"
              'JSON만 출력: {"점수": <0~3 정수>, "근거": [{"n": <문장 번호>, "quote": "<인용>", "reason": "<이유>"}, ...]}\n\n'
              f"문장 목록:\n{numbered(S)}\n")

        # 코드 후보 점수: sentence_structure 임계값이 모두 null 이므로 내지 않는다.
    def validate(p):
        sc = p.get("점수")
        ev = p.get("근거")
        if sc not in (0, 1, 2, 3) or not isinstance(ev, list) or not ev:
            return False, "형식오류"
        good = []
        for e in ev:
            i = e.get("n")
            if isinstance(i, int) and 1 <= i <= len(S) and len(norm(e.get("quote"))) >= 2 and norm(e["quote"]) in norm(S[i - 1]):
                good.append(e)
        if not good:
            return False, "인용없음"
        return True, dict(점수=sc, 근거=good[:3])

    runs, whys = llm.ask_n(prompt, validate)
    if not runs:
        b = dict(이름="구조 다양성", score=None, measured=False, 사유=f"판정 실패({whys[:1]})", 구간상태="임시")
    else:
        scs = [r["점수"] for r in runs]
        b = dict(이름="구조 다양성", score=median_int(scs), measured=True, 호출=dict(점수=scs, 중앙값=median_int(scs)), 통계=stats,
                 코드후보="임계값 null이라 미사용", 근거=[dict(문장=e["n"], 인용=e["quote"], 이유=e.get("reason")) for e in runs[0]["근거"]], 구간상태="임시")
    score = combine([a["score"], b["score"]])
    return dict(이름="문장 표현의 적절성", 영역="표현", 유형="A+D", score=score, measured=score is not None, 기준=[a, b],
                근거=b.get("근거", []) or a["근거"], 구간상태="임시")


def as_int(x):
    """v3: 번호를 "1"(문자열)·[1](한 칸 목록)로 내도 정수로 읽는다."""
    if isinstance(x, list) and len(x) == 1:
        x = x[0]
    if isinstance(x, str) and x.strip().isdigit():
        return int(x.strip())
    return x


def item_paragraph(llm, paras):
    """paras: [(시작번호, [문장...]), ...]"""
    sup_total, sup_ok, ev, why_fail = 0, 0, [], None
    for pi, (start, ss) in enumerate(paras):
        if len(ss) == 1:
            continue
        prompt = ("아래는 한 문단이다. 문단의 주제문장 번호를 하나 고르고, 나머지 보조문장마다 주제문장과 내용이 연결되는지 판정한다.\n"
                  "연결됨: 주제문장을 설명·근거·예·보충하거나 이어간다. 안 됨: 주제와 상관없는 내용이다.\n"
                  '안 됨이면 quote에 그 문장에서 글자 그대로 가져온 부분을 쓴다.\nJSON만 출력: {"주제문장": <번호>, "보조": [{"n": <번호>, "label": "<연결됨 또는 안 됨>", "quote": "<인용 또는 빈 문자열>", "reason": "<한 문장>"}, ...]}  (label은 연결됨 또는 안 됨)\n\n'
                  f"문단:\n{numbered(ss, start)}\n")
        lo, hi = start, start + len(ss) - 1

        def validate(p, ss=ss, lo=lo, hi=hi, start=start):
            t = as_int(p.get("주제문장"))
            if not isinstance(t, int) or not lo <= t <= hi:
                return False, "주제문장오류"
            sup = {}
            for it in p.get("보조", []):
                i = as_int(it.get("n"))
                if not isinstance(i, int) or not lo <= i <= hi or i == t or i in sup:
                    continue
                if it.get("label") not in ("연결됨", "안 됨"):
                    return False, "보조오류"
                if it["label"] == "안 됨" and not (len(norm(it.get("quote"))) >= 2 and norm(it["quote"]) in norm(ss[i - start])):
                    return False, "인용없음"
                sup[i] = it
            if len(sup) != len(ss) - 1:
                return False, "보조문장누락"
            return True, dict(topic=t, sup=sup)

        r, tries, why = llm.ask(prompt, validate, temp=0.0, slot=pi)
        if r is None:
            why_fail = why
            continue
        for i, it in r["sup"].items():
            sup_total += 1
            if it["label"] == "연결됨":
                sup_ok += 1
            elif len(ev) < 3:
                ev.append(dict(문장=i, 인용=it["quote"], 판정="안 됨", 이유=it.get("reason")))
    base = dict(이름="문단 내 구조의 적절성", 영역="구성", 유형="A", 구간상태="임시")
    if sup_total == 0:
        return dict(base, score=None, measured=False, 사유="보조문장 없음" if why_fail is None else f"판정 실패({why_fail})")
    return dict(base, score=ratio_score(sup_ok, sup_total), measured=True, ratio=round(sup_ok / sup_total, 4), 근거=ev)


def item_whole_structure(llm, task_prompt, S):
    prompt = SJ.build_prompt(task_prompt, S)
    last = None
    for attempt in range(3):          # 명세 2-4: 재판정 최대 2번
        runs = []
        for k in range(3):
            try:
                runs.append(json.loads(llm._raw(prompt, 0.3, llm.seed_base + k + 1000 * attempt)))
            except Exception:
                runs.append(None)
        last = SJ.judge_runs(S, runs)
        if last["status"] == "ok":
            break
    base = dict(이름="글 구조의 완결성", 영역="구성", 유형="C", 구간상태="확정")
    if last["status"] != "ok":
        return dict(base, score=None, measured=False, 사유=f"판정 실패({last.get('reason')})")
    ev = [dict(문장=e.get("idx"), 인용=e.get("quote"), 이유=e.get("reason"), 판정=last["labels"][k]) for k, e in last["evidence"].items()]
    return dict(base, score=last["score"], measured=True, 라벨=last["labels"], q4=last["q4"], split=last["split"], flags=last["flags"], 근거=ev)


def item_coherence(llm, S):
    base = dict(이름="구조의 일관성", 영역="구성", 유형="A", 구간상태="임시")
    if len(S) < 2:
        return dict(base, score=None, measured=False, 사유="문장 2개 미만")
    pairs = len(S) - 1
    prompt = ("글의 인접한 두 문장 쌍마다 앞 문장에서 뒤 문장으로 자연스럽게 이어지는지 판정한다. "
              "이어짐: 내용·논리가 자연스럽게 이어진다. 끊김: 갑자기 화제가 바뀌거나 연결이 어색하다.\n"
              "같은 주제 안에서 새 예시·근거로 넘어가는 것은 연결어가 없어도 이어짐이다. 앞 문장과 이어 읽으면 한 문장이 되는 조각(예: '…일까?' 다음의 '라는 생각이 든다.')도 이어짐이다. 접속어가 앞뒤 관계와 맞지 않으면(대립이 없는데 '하지만', 인과가 없는데 '그렇기 때문에') 끊김이다. 애매하면 이어짐으로 본다.\n"
              '끊김이면 quote에 뒤 문장에서 글자 그대로 가져온 부분을 쓴다. 모든 쌍을 판정한다.\n'
              f'쌍은 1번부터 {pairs}번까지 정확히 {pairs}개다.\n'
              'JSON만 출력: {"쌍": [{"i": <쌍 번호>, "label": "<이어짐 또는 끊김>", "quote": "<인용 또는 빈 문자열>", "reason": "<한 문장>"}, ...]}  (i는 문장 i와 i+1의 쌍, label은 이어짐 또는 끊김)\n\n'
              f"문장 목록:\n{numbered(S)}\n")

    def validate(p):
        got = {}
        for it in p.get("쌍", []):
            i = it.get("i")
            if not isinstance(i, int) or not 1 <= i <= pairs or i in got:
                continue
            if it.get("label") not in ("이어짐", "끊김"):
                return False, "쌍오류"
            if it["label"] == "끊김":
                q = norm(it.get("quote"))
                if len(q) < 2 or q not in norm(S[i]) + norm(S[i - 1]):
                    return False, "인용없음"
            got[i] = it
        if len(got) != pairs:
            return False, "쌍누락"
        return True, [got[i] for i in range(1, pairs + 1)]

    arr, tries, why = llm.ask(prompt, validate)
    if arr is None:
        return dict(base, score=None, measured=False, 사유=f"판정 실패({why})")
    ok = sum(1 for it in arr if it["label"] == "이어짐")
    ev = [dict(문장=it["i"] + 1, 인용=it["quote"], 판정="끊김", 이유=it.get("reason")) for it in arr if it["label"] == "끊김"][:3]
    return dict(base, score=ratio_score(ok, pairs), measured=True, ratio=round(ok / pairs, 4), 근거=ev)


def item_clarity(llm, task_prompt, S):
    base = dict(이름="주제의 명료성", 영역="내용", 유형="A+C", 구간상태="임시")
    p1 = ("논제와 답안을 읽고, 답안에 글쓴이의 주제문(글 전체의 중심 주장·입장을 한 문장으로 밝힌 문장)이 드러나는지 판정한다.\n"
          '드러남이 "예"이면 그 주제문을 글자 그대로 quote에 쓰고 문장 번호 n을 쓴다. "아니오"이면 quote는 빈 문자열이다.\n'
          'JSON만 출력: {"드러남": "<예 또는 아니오>", "n": <문장 번호, 아니오면 0>, "quote": "<인용 또는 빈 문자열>", "reason": "<한 문장>"}\n\n'
          f"논제:\n{task_prompt}\n\n답안:\n{numbered(S)}\n")

    def validate(p):
        if p.get("드러남") not in ("예", "아니오"):
            return False, "라벨오류"
        if p["드러남"] == "예":
            q = norm(p.get("quote"))
            if len(q) < 3 or not any(q in norm(s) for s in S):
                return False, "인용없음"
        return True, p

    a, _, why_a = llm.ask(p1, validate)
    ins = (f"논제:\n{task_prompt}\n\n위 논제에 대해 쓴 답안이다. 각 문장이 글의 주제(논제에 대한 글쓴이의 중심 주장과 그 근거)와 관련 있는지 판정한다. "
           "관련: 주제를 밝히거나 뒷받침한다. 무관: 주제와 상관없는 내용이다.")
    res = per_sentence(llm, S, ins, ["관련", "무관"], ["무관"])
    if res[0] is None or a is None:
        return dict(base, score=None, measured=False, 사유=f"판정 실패(주제문:{why_a}, 관련성:{res[2]})")
    rel = sum(1 for it in res[0] if it["label"] == "관련")
    sc = ratio_score(rel, len(S))
    capped = a["드러남"] == "아니오"
    if capped:
        sc = min(sc, 1)
    ev = [dict(문장=a.get("n"), 인용=a.get("quote"), 판정="주제문 " + a["드러남"], 이유=a.get("reason"))]
    ev += [dict(문장=it["n"], 인용=it["quote"], 판정="무관", 이유=it.get("reason")) for it in res[0] if it["label"] == "무관"][:2]
    return dict(base, score=sc, measured=True, ratio=round(rel / len(S), 4), 주제문=a["드러남"], 상한적용=capped, 근거=ev)


TYPES = ["이유·근거", "사례·예시", "비교·대조", "인용·수치", "인과 설명", "해당 없음"]


def item_description(llm, S):
    ins = ("글의 각 문장이 구체적이고 상세한 설명인지 판정한다. 구체적·상세함: 이유, 예시, 수치, 사례 등 구체적 내용이 있다. "
           "아님: 막연한 주장, 일반적 진술, 요약, 접속 문장이다. quote에는 구체적이라고 본 부분을 쓴다.")
    res = per_sentence(llm, S, ins, ["구체적·상세함", "아님"], ["구체적·상세함"])
    a = ratio_item("구체성", "내용", "A", res, "구체적·상세함", specific_score)
    prompt = ("글의 각 문장이 어떤 설명 방식인지 하나를 고른다: " + " / ".join(TYPES) + ". 주장·요약·접속 등은 '해당 없음'이다.\n"
              f'문장은 {len(S)}개이므로 정확히 {len(S)}개를 판정한다.\n'
              'JSON만 출력: {"판정": [{"n": <문장 번호>, "label": "<유형 중 하나>"}, ...]}\n\n' f"문장 목록:\n{numbered(S)}\n")
    n = len(S)

    def validate(p):
        got = {}
        for it in p.get("판정", []):
            i = it.get("n")
            if not isinstance(i, int) or not 1 <= i <= n or i in got:
                continue
            if it.get("label") not in TYPES:
                return False, "형식오류"
            got[i] = it["label"]
        if len(got) != n:
            return False, "문장누락"
        return True, got

    runs, whys = llm.ask_n(prompt, validate)
    if not runs:
        b = dict(이름="다양성", score=None, measured=False, 사유=f"판정 실패({whys[:1]})", 구간상태="임시")
    else:
        final = {}
        for i in range(1, n + 1):
            c = Counter(r[i] for r in runs)
            lab, k = c.most_common(1)[0]
            final[i] = lab if k >= 2 else "해당 없음"
        types = {v for v in final.values() if v != "해당 없음"}
        b = dict(이름="다양성", score=min(len(types), 3), measured=True, 유형수=len(types), 유형=sorted(types), 호출=dict(성공=len(runs)),
                 근거=[dict(문장=i, 판정=v) for i, v in final.items() if v != "해당 없음"][:3], 구간상태="임시")
    score = combine([a["score"], b["score"]])
    return dict(이름="설명의 구체성", 영역="내용", 유형="A+D", score=score, measured=score is not None, 기준=[a, b], 근거=a.get("근거", []), 구간상태="임시")


def rubric_rows():
    t = (ROOT / "루브릭.md").read_text(encoding="utf8")
    row = next(l for l in t.splitlines() if "사고의 창의성" in l and l.startswith("|"))
    cells = [c.strip() for c in row.strip().strip("|").split("|")]
    cols = [[x.strip(" -") for x in c.split("<br>")] for c in cells[3:7]]    # 3,2,1,0점 설명
    return {"통찰": {s: cols[k][0] for k, s in enumerate((3, 2, 1, 0))},
            "관점": {s: cols[k][1] for k, s in enumerate((3, 2, 1, 0))}}


def item_creativity(llm, task_prompt, S):
    R = rubric_rows()
    desc = lambda k: "\n".join(f"  {s}점: {R[k][s]}" for s in (3, 2, 1, 0))
    prompt = ("논제와 답안을 읽고 사고의 창의성을 두 기준으로 각각 0~3점으로 매긴다. 글솜씨가 아니라 생각의 특이함과 논리를 본다.\n"
              f"기준① 통찰의 특이성:\n{desc('통찰')}\n기준② 관점 전환 시도:\n{desc('관점')}\n"
              "판정 범위(너그럽게 본다): 통찰은 논제에 이미 나온 내용을 되풀이만 하면 0점이고, 자기 나름의 이유·해석·사례를 하나라도 들었으면 특이함이 있다고 보고 논리력에 따라 1~3점을 준다. 관점은 반대 입장을 인정하거나 다른 당사자·다른 입장·다른 분야의 눈으로 문제를 보려는 문장이 하나라도 있으면 시도한 것으로 보고 1점 이상을 준다. 애매하면 높은 점수를 준다.\n"
              "1점 이상이면 근거가 되는 문장을 답안에서 글자 그대로 quote에 쓰고 문장 번호 n을 쓴다. 0점이면 quote는 빈 문자열이다.\n"
              'JSON만 출력: {"통찰": {"점수": <0~3 정수>, "n": <문장 번호, 0점이면 0>, "quote": "<인용, 0점이면 빈 문자열>", "reason": "<이유>"}, "관점": {"점수": <0~3 정수>, "n": <문장 번호, 0점이면 0>, "quote": "<인용, 0점이면 빈 문자열>", "reason": "<이유>"}}\n\n'
              f"논제:\n{task_prompt}\n\n답안:\n{numbered(S)}\n")

    def validate(p):
        out = {}
        for k in ("통찰", "관점"):
            it = p.get(k) or {}
            sc = it.get("점수")
            if sc not in (0, 1, 2, 3):
                return False, "점수오류"
            if sc >= 1:
                q = norm(it.get("quote"))
                if len(q) < 3 or not any(q in norm(s) for s in S):
                    return False, "인용없음"
            out[k] = it
        return True, out

    runs, whys = llm.ask_n(prompt, validate)
    base = dict(이름="사고의 창의성", 영역="내용", 유형="C", 구간상태="임시")
    if not runs:
        return dict(base, score=None, measured=False, 사유=f"판정 실패({whys[:1]})")
    crit = []
    for k in ("통찰", "관점"):
        scs = [r[k]["점수"] for r in runs]
        crit.append(dict(이름=k, score=median_int(scs), measured=True, 호출=dict(점수=scs, 중앙값=median_int(scs))))
    score = combine([c["score"] for c in crit])
    ev = [dict(문장=runs[0][k].get("n"), 인용=runs[0][k].get("quote"), 이유=runs[0][k].get("reason")) for k in ("통찰", "관점") if runs[0][k].get("quote")]
    return dict(base, score=score, measured=True, 기준=crit, 근거=ev[:3])


def key_points(llm, task_prompt):
    """논제 한 번에 한 번 만든다(캐시로 같은 논제는 같은 요점)."""
    prompt = ("아래 논제(제시문 포함)에서 '논제가 요구하는 서술'을 요점으로 뽑는다. 6~10개. 하위 항목별 2~5개씩 묶는다. "
              "논제가 요구하지 않는 제시문 내용은 넣지 않는다. 제시문 없이 논제 한 줄뿐이면 질문이 요구하는 것(입장, 근거 제시, 대안 제시 등)을 요점으로 뽑는다.\n"
              "요점마다 논제 원문에서 근거 문장을 글자 그대로 quote에 쓴다.\n"
              'JSON만 출력: {"요점": [{"묶음": "<묶음 이름>", "내용": "<요점>", "quote": "<논제 원문 인용>"}, ...]}\n\n' f"논제:\n{task_prompt}\n")
    T = norm(task_prompt)

    def validate(p):
        pts = [x for x in p.get("요점", []) if isinstance(x, dict) and x.get("내용") and len(norm(x.get("quote"))) >= 3 and norm(x["quote"]) in T]
        if not 4 <= len(pts) <= 10:
            return False, f"요점수{len(pts)}"
        return True, pts

    return llm.ask(prompt, validate, temp=0.0, slot=0)


def item_reading(llm, task_prompt, S):
    base = dict(이름="프롬프트 독해력", 영역="내용", 유형="A", 구간상태="임시", 요점출처="자동생성")
    pts, _, why = key_points(llm, task_prompt)
    if pts is None:
        return dict(base, score=None, measured=False, 사유=f"요점 목록 실패({why})")
    plist = "\n".join(f"{i}. [{p.get('묶음', '')}] {p['내용']}" for i, p in enumerate(pts, 1))
    prompt = ("논제의 요점 목록과 학생 답안을 읽고, 요점마다 답안이 그 요점을 어떻게 다뤘는지 하나를 고른다.\n"
              "정확: 요점을 바르게 이해해 서술했다. 오해: 요점을 언급했지만 잘못 이해했다. 언급 없음: 답안에 없다.\n"
              "정확·오해이면 근거를 답안에서 글자 그대로 quote에 쓴다.\n"
              f'요점은 {len(pts)}개다. 1번부터 {len(pts)}번까지 정확히 {len(pts)}개를 판정한다.\n'
              'JSON만 출력: {"판정": [{"n": <요점 번호>, "label": "<정확 또는 오해 또는 언급 없음>", "quote": "<인용, 언급 없음이면 빈 문자열>", "reason": "<한 문장>"}, ...]}  (label은 정확, 오해, 언급 없음 중 하나)\n\n'
              f"요점 목록:\n{plist}\n\n답안:\n{numbered(S)}\n")
    n = len(pts)

    def validate(p):
        got = {}
        for it in p.get("판정", []):
            i = it.get("n")
            if not isinstance(i, int) or not 1 <= i <= n or i in got:
                continue
            if it.get("label") not in ("정확", "오해", "언급 없음"):
                return False, "형식오류"
            if it["label"] != "언급 없음":
                q = norm(it.get("quote"))
                if len(q) < 3 or not any(q in norm(s) for s in S):
                    return False, "인용없음"
            got[i] = it
        if len(got) != n:
            return False, "요점누락"
        return True, [got[i] for i in range(1, n + 1)]

    arr, tries, why = llm.ask(prompt, validate)
    if arr is None:
        return dict(base, score=None, measured=False, 사유=f"판정 실패({why})")
    ok = sum(1 for it in arr if it["label"] == "정확")
    wrong = sum(1 for it in arr if it["label"] == "오해")
    p = F(ok, n)
    sc = 3 if (p >= F(95, 100) and wrong == 0) else 2 if p >= F(70, 100) else 1 if p >= F(30, 100) else 0
    ev = [dict(문장=None, 인용=it.get("quote"), 판정=it["label"], 이유=it.get("reason")) for it in arr if it["label"] != "정확"][:3]
    return dict(base, score=sc, measured=True, ratio=round(ok / n, 4), 요점수=n, 오해=wrong, 근거=ev)


# ---------------------------------------------------------------- 한 편 평가
ITEM_ORDER = ["문법의 정확성", "단어 사용의 적절성", "문장 표현의 적절성", "문단 내 구조의 적절성", "글 구조의 완결성",
              "구조의 일관성", "주제의 명료성", "설명의 구체성", "사고의 창의성", "프롬프트 독해력"]


def evaluate(essay, llm):
    task = essay["prompt"]
    paras, S, start = [], [], 1
    text = "\n".join(essay["paragraphs"]).replace(MARK, "")       # v3: 표시만 지운다
    for ptxt in [l for l in text.split("\n") if l.strip()]:      # v3: 줄 = 문단
        ss = [s for s in split_sentences(ptxt) if s.strip()]
        if ss:
            paras.append((start, ss))
            S += ss
            start += len(ss)
    out = dict(id=essay["id"], 글자수=sum(len(p) for p in essay["paragraphs"]), 문장수=len(S), 문단수=len(paras), 항목={})
    jobs = [("문법의 정확성", lambda: item_grammar(llm, S)),
            ("단어 사용의 적절성", lambda: item_vocab(llm, S)),
            ("문장 표현의 적절성", lambda: item_style(llm, S)),
            ("문단 내 구조의 적절성", lambda: item_paragraph(llm, paras)),
            ("글 구조의 완결성", lambda: item_whole_structure(llm, task, S)),
            ("구조의 일관성", lambda: item_coherence(llm, S)),
            ("주제의 명료성", lambda: item_clarity(llm, task, S)),
            ("설명의 구체성", lambda: item_description(llm, S)),
            ("사고의 창의성", lambda: item_creativity(llm, task, S)),
            ("프롬프트 독해력", lambda: item_reading(llm, task, S))]
    for name, fn in jobs:
        t0 = time.time()
        try:
            r = fn()
        except Exception as e:
            r = dict(이름=name, score=None, measured=False, 사유=f"오류:{type(e).__name__}:{e}")
        r["초"] = round(time.time() - t0, 1)
        out["항목"][name] = r
    return out
