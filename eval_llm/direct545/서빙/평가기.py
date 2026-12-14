"""앱용 평가기: 학생 글 → (평가 모델 점수 + Claude 설명 + 바른 API + 사전) → 훈장님이 받는 평가JSON (MLOps 걸음 7).

흐름
  1. 문장 분리: 앱과 같은 tools/split_sentences.py
  2. 점수: 4090 vLLM(OpenAI 호환 /completions)에 올린 LoRA(josun-eval)로 학습 때와 같은 프롬프트(make_samples.build_prompt)를
     탐욕 생성하고, 점수 자리마다 top_logprobs에서 0~3 네 토큰 확률을 읽어 기댓값 E = Σ k·p(k)를 낸 뒤
     레지스트리 판의 절단점(cutpoints.json)으로 0~3점을 정한다(학습설정 5장, predict_direct.py·score_direct.py와 같은 방식).
  3. 문법 점수: 바른 API 오류 문장 비율로 규칙 채점(params 문법규칙, 2026-12-11). API 실패 시 모델 점수로 대신하고 표시한다
  3b. 구조 보정(params 구조보정, 2026-12-14 앱 QA E1): 문단이 하나이고 문장이 아주 많은 글은 글 구조의 완결성·문단 내 구조의
     적절성에 상한을 둔다. 보정 여부·모델 점수를 측정조건.구조보정에 남기고, 보정 사유를 설명(Claude)에 [채점 참고]로 준다
  3c. 논제 관련 보정(params 논제관련보정, 2026-12-15 재검사 E2): 점수 모델은 앱의 한 줄 논제와 어긋난 글을 거의 못 잡는다.
     같은 vLLM의 기본 모델(A.X-4.0-Light)에게 "이 글이 논제에 답하는 글인가"를 묻고 '예' 확률이 기준 이하이면
     프롬프트 독해력·주제의 명료성에 상한을 둔다. 측정조건.논제관련보정에 남기고 사유를 설명에 준다
  4. 설명: explain.explain_scores (Sonnet 설명·잘한 점·한줄평, 문법은 바른 API, 단어는 사전)
  5. 조립: 평가JSON.make_eval_json

입력은 앱이 넘기는 논제와 학생 답안뿐이다. 학습 프롬프트도 같은 것만 받는다(프롬프트 v2, 학년·글 종류 없음).

명령줄(훈장님이 다른 프로세스로 부를 때): 표준 입력 JSON {"topic", "text", "topic_id"?} → 표준 출력 평가JSON
  python -X utf8 서빙/평가기.py [--점수 vllm|mock] [--설명 claude|mock] [--맞춤법 api|mock]
  vLLM 주소는 환경 변수 EVAL_LLM_URL이 있으면 그것(훈장님 API와 같은 변수), 없으면 params 서빙.vllm_url
"""
import argparse
import json
import math
import os
import re
import sys
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent           # direct545
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE / "explain"))
from common import CODES, NAME, load_params               # noqa: E402
from make_samples import PROMPT_VERSION, chat, prompt_from   # noqa: E402
from 평가JSON import make_eval_json, volume_item          # noqa: E402

KEY_BEFORE = re.compile(r'"([a-z_]+)":$')                 # predict_direct.py와 같다


class 평가기오류(RuntimeError):
    pass


def 문장나누기(text):
    sys.path.insert(0, str(HERE.parent.parent / "tools"))   # 저장소 루트 tools/ (앱과 같은 분리기)
    from split_sentences import split_sentences
    return [(i, s) for i, s in enumerate(split_sentences(text), 1)]


def 프롬프트(topic, text, codes=CODES):
    return prompt_from(topic, text.replace("#@문장구분#", ""), list(codes))


def 자르기(ev, th):
    """score_direct.cut과 같다: np.searchsorted(th, x, side='right')"""
    return sum(1 for t in th if t <= ev)


def logprobs_점수(tokens, top, cutpoints):
    """vLLM completions logprobs → ({코드: 기댓값}, {코드: [p0..p3]}, {코드: 점수})."""
    probs, prefix = {}, ""
    for t, cand in zip(tokens, top):
        if t in ("0", "1", "2", "3"):
            m = KEY_BEFORE.search(prefix)
            if m and m.group(1) not in probs:
                probs[m.group(1)] = [math.exp(cand[str(k)]) if cand and str(k) in cand else 0.0 for k in range(4)]
        prefix += t
    ev = {c: sum(k * p for k, p in enumerate(ps)) for c, ps in probs.items()}
    return ev, probs, {c: 자르기(v, cutpoints[c]) for c, v in ev.items() if c in cutpoints}


class VLLM점수기:
    def __init__(self, url, model, cutpoints, top_logprobs=20, max_tokens=96, timeout=120):
        self.url, self.model, self.th = url.rstrip("/"), model, cutpoints
        self.top, self.max_tokens, self.timeout = top_logprobs, max_tokens, timeout

    def __call__(self, prompt_text):
        body = {"model": self.model, "prompt": chat(prompt_text), "max_tokens": self.max_tokens, "temperature": 0,
                "logprobs": self.top, "skip_special_tokens": False}
        req = urllib.request.Request(self.url + "/completions", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                ch = json.loads(r.read())["choices"][0]
        except Exception as e:  # noqa: BLE001
            raise 평가기오류(f"vLLM 호출 실패({self.url}, {self.model}): {type(e).__name__}: {e}") from e
        lp = ch.get("logprobs") or {}
        ev, probs, sc = logprobs_점수(lp.get("tokens") or [], lp.get("top_logprobs") or [], self.th)
        return {"raw": ch.get("text", ""), "기댓값": ev, "probs": probs, "점수": sc}


class 목업점수기:
    """GPU 없이 흐름을 시험할 때. 글 길이로 정한 가짜 점수(진짜 평가가 아니다)."""
    def __call__(self, prompt_text):
        n = len(prompt_text)
        return {"raw": "", "기댓값": {}, "probs": {}, "점수": {c: (n + i) % 4 for i, c in enumerate(CODES)}}


USAGE_KEYS = ("input", "output", "cache_read", "cache_write")


def 설명_사용량(meta):
    """Claude 설명 호출마다 토큰 수(다시 쓰기 포함)와 합계, 그 호출의 검사 결과(통과/실패+문제/통과·단어 뜻풀이 확인 요청). 목업이면 빈 dict."""
    calls = [c for c in meta.get("calls") or [] if c.get("usage")]
    if not calls:
        return {}
    return {"호출": [{"model": c.get("model"), "stop_reason": c.get("stop_reason"), **{k: c["usage"].get(k, 0) for k in USAGE_KEYS},
                    **{k: c[k] for k in ("검사", "문제") if k in c}}
                   for c in calls],
            "토큰": {k: sum(c["usage"].get(k, 0) or 0 for c in calls) for k in USAGE_KEYS}}


관련_질문 = """[학생 글]
{essay}

[논제]
{topic}

위 학생 글이 이 논제에 대한 답으로 쓴 글인가? 글이 논제와 관련 없는 다른 주제를 다루면 '아니오', 논제에 답하는 글이면 '예'라고만 답하라."""
관련_질문_버전 = "v1"   # 2026-12-15 (질문 꼴 A·B·C 중 B. 검증_E2/결과.md)


def 예확률(top):
    """첫 토큰 top_logprobs {토큰: logprob} → '예' / ('예' + '아니…') 비율. 둘 다 없으면 None."""
    y = sum(math.exp(v) for k, v in top.items() if k.strip().startswith("예"))
    n = sum(math.exp(v) for k, v in top.items() if k.strip().startswith("아"))
    return y / (y + n) if y + n > 0 else None


class VLLM관련판정기:
    """같은 vLLM의 기본 모델에 논제-글 관련 여부를 묻는다(새 패키지·새 모델 없음, 1토큰 생성)."""
    def __init__(self, url, model, timeout=60):
        self.url, self.model, self.timeout = url.rstrip("/"), model, timeout

    def __call__(self, topic, text):
        body = {"model": self.model, "prompt": chat(관련_질문.format(topic=topic.strip(), essay=text)), "max_tokens": 1,
                "temperature": 0, "logprobs": 20}
        req = urllib.request.Request(self.url + "/completions", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                top = json.loads(r.read())["choices"][0]["logprobs"]["top_logprobs"][0]
        except Exception as e:  # noqa: BLE001
            raise 평가기오류(f"관련 판정 호출 실패({self.url}, {self.model}): {type(e).__name__}: {e}") from e
        p = 예확률(top)
        if p is None:
            raise 평가기오류(f"관련 판정 답에 '예'·'아니오'가 없다: {sorted(top)[:5]}")
        return p


낱말 = re.compile(r"[가-힣A-Za-z0-9]+")


def _바이그램(s):
    out = set()
    for w in 낱말.findall(s or ""):
        out |= {w[i:i + 2] for i in range(len(w) - 1)}
    return out


def 흔한바이그램(rule):
    return set(json.loads((HERE / rule["흔한바이그램"]).read_text(encoding="utf-8"))["바이그램"])


def 낱말겹침(topic, text, 흔한, 최소):
    """논제의 내용 바이그램(흔한 것 뺌) 가운데 글에 나온 비율. 내용 바이그램이 최소보다 적으면 None(판정 안 함)."""
    T = _바이그램(topic) - 흔한
    return None if len(T) < 최소 else round(len(T & _바이그램(text)) / len(T), 4)


def 논제관련보정(topic, text, scores, rule, 판정기):
    """E2: 판정기(topic, text) → '예' 확률 p. p ≤ rule[기준_예확률_이하] 이거나, p ≤ rule[겹침없을때_예확률_이하] 이고 논제 내용 낱말이
    글에 하나도 없으면(낱말겹침 0) rule[상한]({코드: 점수})으로 낮춘다.
    scores를 고친다. 판정기가 없거나(점수 목업·시험) 실패하면 보정하지 않고 그렇게 적는다. 반환 (측정조건, 채점 참고 목록)."""
    base = {"방식": f"기본 모델 판정({rule['모델']}, 질문 {관련_질문_버전}) + 낱말 겹침",
            "기준": f"'예' 확률 {rule['기준_예확률_이하']} 이하, 또는 {rule['겹침없을때_예확률_이하']} 이하이고 논제 낱말 겹침 0",
            "적용": False}
    if 판정기 is None or not (topic or "").strip():
        return {**base, "판정": "안 함(" + ("논제 없음" if 판정기 else "점수 목업·시험") + ")"}, []
    try:
        p = 판정기(topic, text)
    except Exception as e:  # noqa: BLE001  판정이 안 돼도 평가는 낸다
        print(f"[관련 판정] 실패, 보정하지 않음: {e}", file=sys.stderr)
        return {**base, "판정": f"실패: {e}"[:300]}, []
    겹침 = 낱말겹침(topic, text, 흔한바이그램(rule), rule["최소바이그램"])
    해당 = p <= rule["기준_예확률_이하"] or (p <= rule["겹침없을때_예확률_이하"] and 겹침 == 0)
    info = {**base, "판정": "함", "예확률": round(p, 4), "낱말겹침": 겹침, "해당": 해당}
    notes = []
    if info["해당"]:
        바뀐 = {c: scores[c] for c, cap in rule["상한"].items() if scores.get(c) is not None and scores[c] > cap}
        for c, cap in rule["상한"].items():   # 점수가 이미 상한 이하여도 사유는 준다(054: 명료성 2점 그대로인데 설명에 논제 이야기가 없었다)
            if scores.get(c) is None:
                continue
            글 = f"{NAME[c]}: 글이 논제('{topic.strip()[:60]}')가 묻는 것이 아니라 다른 주제를 다룬다고 판정됐다"
            if c in 바뀐:
                scores[c] = cap
                글 += f". 그래서 {cap}점 이하로 정했다"
            notes.append({"code": c, "text": 글, "꼭": "논제"})
        if 바뀐:
            info.update(적용=True, 모델점수={NAME[c]: s for c, s in 바뀐.items()})
    return info, notes


def 문단수(text):
    """앱 답안의 문단 = 줄바꿈으로 나뉜 빈 줄 아닌 덩어리(원고지 문단과 같다)."""
    return sum(1 for p in (text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n") if p.strip())


def 구조보정(text, 문장, scores, rule):
    """E1: 문단 rule[문단수_이하]개 이하이고 문장 rule[문장수_이상]개 이상이면 rule[항목] 점수를 rule[상한]으로 낮춘다.
    scores를 고친다. 반환 (측정조건.구조보정, 설명에 줄 채점 참고 목록). 기준값 근거는 params.yaml 구조보정 주석."""
    nd, ns, cap = 문단수(text), len(문장), rule["상한"]
    names = "·".join(NAME[c] for c in rule["항목"])
    info = {"규칙": f"문단 {rule['문단수_이하']}개 이하·문장 {rule['문장수_이상']}개 이상이면 {names} {cap}점 이하",
            "문단수": nd, "문장수": ns, "해당": nd <= rule["문단수_이하"] and ns >= rule["문장수_이상"], "적용": False}
    notes = []
    if info["해당"]:
        바뀐 = {c: scores[c] for c in rule["항목"] if scores.get(c) is not None and scores[c] > cap}
        for c in 바뀐:
            scores[c] = cap
            notes.append(f"{NAME[c]}: 글 전체가 문단 {nd}개에 문장 {ns}개를 이어 쓴 꼴이라 {cap}점 이하로 정했다"
                         "(문단을 나누지 않아 처음·가운데·끝이 드러나지 않음)")
        if 바뀐:
            info.update(적용=True, 모델점수={NAME[c]: s for c, s in 바뀐.items()})
    return info, notes


def 판_절단점(P):
    p = HERE / P["서빙"]["판폴더"] / "cutpoints.json"
    if not p.exists():
        raise 평가기오류(f"절단점이 없다: {p} (make -f 평가LLM.mk 판받기)")
    return json.loads(p.read_text(encoding="utf-8"))


def 평가(topic, text, topic_id="T-app", 점수기=None, 설명="claude", P=None, 맞춤법=None, explainer=None, 관련판정기=None):
    """관련판정기: 없고 점수기도 없으면(실제 서빙) vLLM 기본 모델 판정기를 쓴다. 점수기를 주면(목업·시험) 따로 주지 않는 한 판정하지 않는다."""
    P = P or load_params()
    S = P["서빙"]
    맞춤법 = 맞춤법 or S.get("맞춤법") or ("mock" if 설명 == "mock" else "api")
    t0 = time.time()
    url = os.environ.get("EVAL_LLM_URL") or S["vllm_url"]
    if 점수기 is None and 관련판정기 is None:
        관련판정기 = VLLM관련판정기(url, P["논제관련보정"]["모델"])
    점수기 = 점수기 or VLLM점수기(url, S["어댑터이름"], 판_절단점(P), S["top_logprobs"], P["예측"]["최대새토큰"])
    sents = 문장나누기(text)
    r = 점수기(프롬프트(topic, text))
    scores = {c: r["점수"].get(c) for c in CODES}
    빠진 = [c for c, v in scores.items() if v is None]
    if len(빠진) == len(CODES):
        raise 평가기오류(f"평가 모델이 어떤 항목도 판정하지 못했다(답: {r['raw'][:120]!r})")
    t1 = time.time()
    from explain import explain_scores
    from grammar import grammar_rule_score, spellcheck
    # 문법 점수는 규칙: 바른 API 오류 문장 비율 → params "문법규칙" (학습설정 변경 기록 2026-12-11)
    spell, 문법 = None, {"방식": "모델", "이유": "문법 항목 없음"}
    if "exp_grammar" in scores:
        spell = spellcheck(text) if 맞춤법 != "mock" else None   # 설명이 목업이어도 문법 점수는 바른 API로 낼 수 있다
        문장 = [(int(i), t) for i, t in sents if isinstance(t, str) and t.strip()]
        rs = grammar_rule_score(text, 문장, spell, P["문법규칙"])
        if rs is not None:
            문법 = {"방식": "규칙(바른 API 오류 문장 비율)", **{k: v for k, v in rs.items() if k != "score"}, "모델점수": scores["exp_grammar"]}
            scores["exp_grammar"] = rs["score"]
        else:
            if P["문법규칙"]["API실패시"] != "모델점수":
                raise 평가기오류("맞춤법 검사 실패, 문법 점수를 낼 수 없다")
            문법 = {"방식": "모델(맞춤법 검사 실패로 대신 씀)"}
    보정, notes = 구조보정(text, [(i, t) for i, t in sents if isinstance(t, str) and t.strip()], scores, P["구조보정"])
    관련, notes2 = 논제관련보정(topic, text.replace("#@문장구분#", ""), scores, P["논제관련보정"], 관련판정기)
    notes += notes2
    vol = volume_item(text, topic)
    설명결과, meta = explain_scores(topic, sents, {c: v for c, v in scores.items() if v is not None}, text=text, spell=spell,
                                 backend=설명, explainer=explainer, volume=vol, notes=notes)
    측정 = {"모델": f"{P['학습']['원본모델']} + {S['어댑터이름']}", "점수방식": "기댓값+절단점", "판이름": S.get("판이름", P["판이름"]),
          "점수프롬프트": PROMPT_VERSION, "판정실패": 빠진 or None,
          "문법점수": 문법, "구조보정": 보정, "논제관련보정": 관련,
          "설명": {"모델": meta.get("model"), "프롬프트": meta.get("prompt_version"), "시도": meta.get("tries"),
                 "맞춤법": meta.get("spell_ok"), **설명_사용량(meta)},
          "점수초": round(t1 - t0, 1), "설명초": round(time.time() - t1, 1)}
    판정보 = HERE / S["판폴더"] / "판정보.json"
    if 판정보.exists():   # 레지스트리에서 받은 판이면 어느 버전인지 남긴다
        j = json.loads(판정보.read_text(encoding="utf-8"))
        측정["레지스트리"] = {k: j.get(k) for k in ("name", "alias", "version", "run_id", "학습실행")}
    return make_eval_json(topic, text, sents, scores, 설명결과, topic_id=topic_id, 측정조건=측정)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--점수", default="vllm", choices=["vllm", "mock"])
    ap.add_argument("--설명", default=None, choices=["claude", "mock"])
    ap.add_argument("--맞춤법", default=None, choices=["api", "mock"])
    a = ap.parse_args()
    q = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    P = load_params()
    try:
        ev = 평가(q["topic"], q["text"], q.get("topic_id", "T-app"),
                점수기=목업점수기() if a.점수 == "mock" else None, 설명=a.설명 or P["서빙"]["설명"], P=P, 맞춤법=a.맞춤법)
    except Exception as e:  # noqa: BLE001
        sys.stdout.buffer.write(json.dumps({"error": f"{type(e).__name__}: {e}"}, ensure_ascii=False).encode("utf-8"))
        sys.exit(1)
    sys.stdout.buffer.write(json.dumps(ev, ensure_ascii=False).encode("utf-8"))


if __name__ == "__main__":
    main()
