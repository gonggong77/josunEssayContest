"""평가 LLM 평가기: 파인튜닝한 A.X 4.0 Light로 평가 JSON을 만든다. 형식은 hyeonkyeong/평가JSON예시.json.

엔진은 params 평가.엔진으로 고른다.
  - direct545(기본, 2026-12-12~): 545 교사 점수를 직접 배운 평가 모델(교사분포). eval_llm/direct545/서빙/평가기.py 를
    다른 프로세스로 돌려 평가 JSON을 통째로 받는다(점수 = vLLM josun-eval 어댑터 logprobs 기댓값 + 절단점,
    문법 = 바른 API 오류 문장 비율 규칙, 설명 = Claude Sonnet 또는 목업). 아래 항목별 설명은 pipeline_v7 이야기다.
  - pipeline_v7: 이전 평가 LLM(eval_llm/pipeline/app_eval.py, Ollama 또는 vLLM eval-lora).

항목별로 어디서 점수가 나오나(근거: eval_llm/README.md '항목별로 어떻게 쓰나')
  - 평가 LLM: 단어 사용 · 문장 표현 · 문단 내 구조 · 글 구조의 완결성 · 구조의 일관성 · 주제의 명료성 · 설명의 구체성 · 프롬프트 독해력
  - 맞춤법 API(바른): 문법의 정확성   (교사 라벨이 띄어쓰기 등에서 틀려서 LLM 판정은 쓰지 않는다)
  - 코드: 분량의 적절성(제시 분량 ±), 사고의 창의성(구성 3항목 점수로 계산, creativity_by_rule)

평가 LLM 호출은 eval_llm/pipeline/app_eval.py 를 다른 프로세스로 돌려 받는다(프롬프트·분리기 모듈 이름이 서버와 섞이지 않게).
LLM이 안 되면(Ollama 꺼짐 등) 예외를 던진다. 목업으로 바꿀지는 부르는 쪽(service)이 정한다.
"""
import json
import os
import re
import subprocess
import sys
import urllib.request
from fractions import Fraction as F

from . import config, korean_tools
from .rubric import ITEMS
from .wongoji import wongoji_count

PIPELINE_DIR = config.REPO / "eval_llm" / "pipeline"
DIRECT545 = config.REPO / "eval_llm" / "direct545" / "서빙" / "평가기.py"
CACHE_DIR = config.ROOT / "data" / "평가" / "eval_llm_cache"      # data/평가/ 는 .gitignore
SCORE_NAMES = {n for n, _ in ITEMS}
STRUCTURE = ("글 구조의 완결성", "문단 내 구조의 적절성", "구조의 일관성")


class LLMEvalError(RuntimeError):
    pass


def settings(params):
    s = dict((params or {}).get("평가") or {})
    s.setdefault("엔진", "pipeline_v7")
    s.setdefault("model", "ax4light-ft-main150:q4_k_m")
    s.setdefault("설명", "mock")        # direct545: claude | mock
    s.setdefault("맞춤법", "api")       # direct545: api | mock
    s.setdefault("점수", "vllm")        # direct545: vllm | mock(GPU 없이 흐름 시험, 가짜 점수)
    s.setdefault("python", None)
    s.setdefault("timeout_sec", 1800)
    return s


def check_ollama(model, url="http://127.0.0.1:11434"):
    """Ollama가 켜져 있고 모델이 올라와 있는지 본다. 아니면 LLMEvalError.
    (평가 코드는 호출 오류를 '판정 실패'로 삼켜서, 미리 보지 않으면 전 항목이 조용히 실패한다)"""
    try:
        with urllib.request.urlopen(url + "/api/tags", timeout=5) as r:
            names = {m.get("name") for m in json.loads(r.read()).get("models", [])}
    except Exception as e:  # noqa: BLE001
        raise LLMEvalError(f"Ollama에 연결할 수 없음({url}): {type(e).__name__}") from e
    if model not in names:
        raise LLMEvalError(f"Ollama에 모델 '{model}' 이 없음. eval_llm/README.md 대로 만들어 올려야 함")


def check_openai(model, url):
    """vLLM(OpenAI 호환)에 그 모델(어댑터 이름)이 올라와 있는지 본다. 아니면 LLMEvalError."""
    try:
        with urllib.request.urlopen(url.rstrip("/") + "/models", timeout=5) as r:
            names = {m.get("id") for m in json.loads(r.read()).get("data", [])}
    except Exception as e:  # noqa: BLE001
        raise LLMEvalError(f"vLLM에 연결할 수 없음({url}): {type(e).__name__}") from e
    if model not in names:
        raise LLMEvalError(f"vLLM에 모델 '{model}' 이 없음(--lora-modules 로 올려야 함). 있는 것: {sorted(names)}")


def run_pipeline(task, text, model, python=None, timeout=1800):
    """app_eval.py 를 돌려 평가 LLM 결과를 받는다. 실패하면 LLMEvalError.
    환경 변수 EVAL_LLM_URL(OpenAI 호환, 예: vLLM)이 있으면 그쪽을 쓴다(app_eval 도 같은 변수를 본다)."""
    if os.environ.get("EVAL_LLM_URL"):
        check_openai(model, os.environ["EVAL_LLM_URL"])
    else:
        check_ollama(model)
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    req = json.dumps({"task": task, "text": text, "model": model, "cache_dir": str(CACHE_DIR)}, ensure_ascii=False)
    try:
        p = subprocess.run([python or sys.executable, "-X", "utf8", str(PIPELINE_DIR / "app_eval.py")], input=req.encode("utf8"),
                           capture_output=True, timeout=timeout, cwd=str(PIPELINE_DIR))
    except subprocess.TimeoutExpired as e:
        raise LLMEvalError(f"평가 LLM 시간 초과({timeout}초)") from e
    if p.returncode != 0:
        raise LLMEvalError("평가 LLM 실행 실패: " + p.stderr.decode("utf8", "replace")[-400:])
    try:
        return json.loads(p.stdout.decode("utf8"))
    except ValueError as e:
        raise LLMEvalError("평가 LLM 출력을 읽을 수 없음: " + p.stdout.decode("utf8", "replace")[:200]) from e


def grammar_score(err, total):
    """eval_llm/pipeline pipeline_v7.grammar_score 와 같은 구간(오류 문장 비율)."""
    if total <= 0:
        return None
    e = F(err, total)
    return 3 if e == 0 else 2 if e < F(1, 10) else 1 if e <= F(3, 10) else 0


def volume_item(text, topic_text):
    m = re.search(r"(\d{3,4})\s*자", topic_text or "")
    target = int(m.group(1)) if m else 800
    chars = wongoji_count(text)
    diff = (chars - target) / target
    sc = 3 if abs(diff) <= 0.1 else 2 if abs(diff) <= 0.2 else 1 if abs(diff) <= 0.3 else 0
    return {"이름": "분량의 적절성", "영역": "구성", "score": sc, "measured": True, "구간상태": "임시", "근거": [],
            "글자수": chars, "제시분량": target, "차이": round(diff, 2)}


def creativity_by_rule(scores):
    """사고의 창의성: 기본 2점에서 구성 3항목 점수에 따라 ±(사용자 결정 2026-12-10).
      구성 3항목(글 구조의 완결성·문단 내 구조의 적절성·구조의 일관성)이 모두 3점 → 3점
      그렇지 않으면 구성 3항목 평균 m: m ≥ 1.5 → 2점, 1.0 ≤ m < 1.5 → 1점, m < 1.0 → 0점
    표현·내용·분량 항목은 보지 않는다. 구성 항목 중 미평가(None)는 뺀다. 셋 다 미평가이면 None.
    (이전 '3차 확정'은 3점에 표현·내용 항목도 모두 3점일 것을 요구했으나, 평가 LLM이 문장 표현을 거의 항상 2점으로 주어 3점이 나올 수 없어 바꿨다)"""
    org = [scores.get(n) for n in STRUCTURE if scores.get(n) is not None]
    if not org:
        return None
    if all(s == 3 for s in org):
        return 3
    m = sum(org) / len(org)
    return 2 if m >= 1.5 else 1 if m >= 1.0 else 0


def grammar_item(text):
    sc = korean_tools.spellcheck(text, "auto")
    if not sc.get("ok"):
        return {"이름": "문법의 정확성", "영역": "표현", "score": None, "measured": False, "구간상태": "임시",
                "사유": "맞춤법 검사 실패: " + "; ".join(sc.get("notes", [])), "근거": []}
    total = max(1, sc.get("total_sentences") or 1)
    err = sc.get("error_sentences", 0)
    src = "바른AI" if sc.get("backend") == "bareun" else "목업"
    return {"이름": "문법의 정확성", "영역": "표현", "유형": "A", "score": grammar_score(err, total), "measured": True,
            "ratio": round(err / total, 4), "구간상태": "임시", "맞춤법": sc.get("backend"),
            "근거": [{"문장": e["sentence"] + 1, "인용": e["origin"], "판정": "오류", "이유": e["이유"], "출처": src, "범주": e.get("category"),
                    "규정": e["규정"]} for e in sc["errors"][:5]]}


def assemble(topic_text, text, topic_id, result, grammar, model):
    """app_eval 결과 + 맞춤법 + 코드 규칙 → 평가 JSON."""
    llm_items = result["항목"]
    by = {"문법의 정확성": grammar, "분량의 적절성": volume_item(text, topic_text)}
    for name, area in ITEMS:
        if name in by or name == "사고의 창의성":
            continue
        it = dict(llm_items.get(name) or {})
        it.setdefault("이름", name)
        it["영역"] = area
        it.setdefault("구간상태", "임시")
        if it.get("score") is None:
            it["score"], it["measured"] = None, False
        else:
            it["measured"] = True
        it.pop("초", None)
        by[name] = it
    sc = creativity_by_rule({n: v.get("score") for n, v in by.items()})
    by["사고의 창의성"] = {"이름": "사고의 창의성", "영역": "내용", "유형": "코드", "score": sc, "measured": sc is not None,
                       "구간상태": "임시", "근거": [], "사유": "기본 2점에서 구성 3항목 점수로 ±(전부 3점이면 3점, 평균 1.5 미만이면 1점, 1.0 미만이면 0점)"}
    items = [by[n] for n, _ in ITEMS]
    areas = {}
    for it in items:
        if it.get("measured") and it["score"] is not None:
            areas.setdefault(it["영역"], []).append(it["score"])
    sents = result["문장"]
    return {
        "schema_version": "0.1",
        "논제": {"id": topic_id, "text": topic_text},
        "답안": {"text": text, "글자수": wongoji_count(text), "문장": [{"i": i, "text": s} for i, s in enumerate(sents, 1)]},
        "측정조건": {"모델": model, "프롬프트": result.get("프롬프트버전"), "평가기": "llm", "맞춤법": grammar.get("맞춤법"),
                 "문장분리": "tools/split_sentences.py", "LLM호출": result.get("호출"), "LLM초": result.get("초")},
        "항목": items,
        "영역": {a: {"평균": round(sum(v) / len(v), 2)} for a, v in areas.items()},
        "한줄평": {"전반": "평가 LLM(파인튜닝한 A.X 4.0 Light)이 항목별로 매긴 점수입니다."},
    }


def run_direct545(topic_text, text, topic_id, st):
    """eval_llm/direct545/서빙/평가기.py → 평가 JSON. vLLM 주소는 EVAL_LLM_URL(없으면 평가기 params의 서빙.vllm_url)."""
    url = os.environ.get("EVAL_LLM_URL")
    if url and st["점수"] != "mock":
        check_openai(st["model"], url)
    req = json.dumps({"topic": topic_text, "text": text, "topic_id": topic_id}, ensure_ascii=False)
    cmd = [st["python"] or sys.executable, "-X", "utf8", str(DIRECT545), "--점수", st["점수"], "--설명", st["설명"], "--맞춤법", st["맞춤법"]]
    try:
        p = subprocess.run(cmd, input=req.encode("utf8"), capture_output=True, timeout=st["timeout_sec"], cwd=str(DIRECT545.parent))
    except subprocess.TimeoutExpired as e:
        raise LLMEvalError(f"평가 모델 시간 초과({st['timeout_sec']}초)") from e
    out = p.stdout.decode("utf8", "replace")
    try:
        ev = json.loads(out)
    except ValueError as e:
        raise LLMEvalError("평가 모델 출력을 읽을 수 없음: " + (out[:200] or p.stderr.decode("utf8", "replace")[-400:])) from e
    if p.returncode != 0 or "error" in ev:
        raise LLMEvalError("평가 모델 실행 실패: " + str(ev.get("error") or p.stderr.decode("utf8", "replace")[-400:]))
    return ev


def evaluate(topic_text, text, topic_id="T-llm", params=None):
    st = settings(params)
    if st["엔진"] == "direct545":
        return run_direct545(topic_text, text, topic_id, st)
    result = run_pipeline(topic_text, text, st["model"], st["python"], st["timeout_sec"])
    judged = [v for v in result["항목"].values() if v.get("score") is not None]
    if not judged:
        raise LLMEvalError("평가 LLM이 어떤 항목도 판정하지 못함(모델 응답 오류)")
    return assemble(topic_text, text, topic_id, result, grammar_item(text), st["model"])
