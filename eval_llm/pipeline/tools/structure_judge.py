"""글 구조의 완결성 판정 (평가LLM_판정기준_확정안.md 4-9).

흐름: 문장 준비 → LLM 3회 판정 → 인용·위치 검사 → 다수결 → 점수(코드 규칙).
LLM 호출부(backend)는 바꿔 끼울 수 있다. 점수·검사·다수결은 순수 함수라 LLM 없이 시험할 수 있다.
"""
import json
import math
import re
import sys
from collections import Counter
from pathlib import Path

MARK = "#@문장구분#"          # 원문 데이터의 문장 구분 표지. 판정 전에 지운다.
LABELS = ("있음", "약함", "없음")
DOWN = {"있음": "약함", "약함": "없음"}   # 위치 불일치 때 한 단계 낮춤
QUESTIONS = ("q1", "q2", "q3")
RUNS = 3


# ---------- 문장 준비 ----------
def prepare_sentences(text, splitter=None):
    text = text.replace(MARK, "")      # 명세 2-1: 표시 제거만, 공백은 바꾸지 않는다 (2026-12-09)
    if splitter is None:
        sys.path.insert(0, str(Path(__file__).parent))
        from split_sentences import split_sentences as splitter
    return [s for s in splitter(text) if s.strip()]


# ---------- 프롬프트 ----------
PROMPT_TEMPLATE = """너는 글의 구조를 판정하는 평가자다. 아래 논제와 답안(문장 번호 포함)을 읽고 네 가지 질문에 답하라.
글 전체를 본다. 문단 수, "서론/본론/결론"이라는 이름, 문단 구분은 따지지 않는다. 1문단 글, 두괄식, "제시문 요약 → 비교 결론" 구조도 인정한다. 짧은 글은 시작과 마무리가 각각 한 문장이어도 "있음"이다.

Q1 시작: 글이 어떻게 시작하는가. 앞부분에 글을 여는 도입(주제 소개, 문제 제기, 배경 중 하나)이 있는가. (주제가 분명한지는 따지지 않는다.) 답: 있음/약함/없음
Q2 전개: 시작에서 연 내용을 설명·근거·예로 풀어 나가는가. 답: 있음/약함/없음
Q3 마무리: 글을 정리·결론·전망으로 맺는가. 본론을 요약하는 결론도 "있음"이다. 앞 문장을 거의 그대로 복사했을 뿐 새 정리나 전망이 한 문장도 없을 때만 "약함", 글이 중간에 끊기면 "없음". 답: 있음/약함/없음
Q4 연결: 마무리가 시작과 전개에서 다룬 내용을 받는가. Q3이 "없음"이면 "아니오". 답: 예/아니오

근거 규칙: "있음"·"약함"이면 답안에서 한 문장을 글자 그대로 인용하고 문장 번호를 쓴다. "없음"이면 가장 가까운 후보 문장을 글자 그대로 인용하고 번호와 함께 왜 부족한지 쓴다. 후보가 정말 없으면 quote에 "후보 없음", n에 0을 쓴다. 모든 질문에 이유를 한 문장 쓴다.

#@이름#, #@소속#은 개인정보를 가린 표시다. 그 자리에 사람 이름이나 소속이 있었다고 보고 읽는다. 표시 자체를 단어·맞춤법·문장 표현의 오류나 판정 근거로 삼지 않는다.
JSON만 출력한다:
{{"q1": {{"label": "...", "n": 0, "quote": "...", "reason": "..."}}, "q2": {{...}}, "q3": {{...}}, "q4": {{"label": "예|아니오", "reason": "..."}}}}

논제: {prompt}

답안:
{numbered}
"""


def build_prompt(task_prompt, sentences):
    numbered = "\n".join(f"[{i + 1}] {s}" for i, s in enumerate(sentences))
    return PROMPT_TEMPLATE.format(prompt=task_prompt, numbered=numbered)


# ---------- 검사 ----------
def _norm(t):
    return re.sub(r"\s+", "", t or "")


def find_quote(quote, sentences, hint=None):
    """인용이 답안 문장에 실제로 있으면 그 문장 번호(1부터)를 돌려준다. 없으면 None.
    LLM이 적은 번호(hint)가 맞으면 그것을 우선한다."""
    q = _norm(quote)
    if len(q) < 5 or q == _norm("후보 없음"):
        return None
    hits = []
    for i, s in enumerate(sentences):
        ns = _norm(s)
        if len(ns) >= 5 and (q in ns or ns in q):
            hits.append(i + 1)
    if not hits:
        return None
    return hint if hint in hits else hits[0]


def position_ok(question, idx, n):
    """① 시작 인용은 앞쪽 1/3, ③ 마무리 인용은 뒤쪽 1/3 문장 안에 있어야 한다. 문장 3개 미만이면 검사하지 않는다."""
    if idx is None or n < 3:
        return True
    third = n / 3
    if question == "q1":
        return idx <= third
    if question == "q3":
        return idx > n - third
    return True


def check_run(run, sentences):
    """한 번의 판정 결과를 검사한다. 질문마다 {label, idx, valid, why}를 돌려준다."""
    out = {}
    for k in QUESTIONS:
        q = (run or {}).get(k) or {}
        label = q.get("label")
        if label not in LABELS:
            out[k] = dict(label=None, idx=None, valid=False, why="label")
            continue
        idx = find_quote(q.get("quote"), sentences, q.get("n"))
        if label in ("있음", "약함") and idx is None:
            out[k] = dict(label=label, idx=None, valid=False, why="quote_missing")
        else:
            out[k] = dict(label=label, idx=idx, valid=True, why=None,
                          quote=q.get("quote"), reason=q.get("reason"))
    q4 = ((run or {}).get("q4") or {}).get("label")
    out["q4"] = dict(label=q4 if q4 in ("예", "아니오") else None,
                     valid=q4 in ("예", "아니오"), reason=((run or {}).get("q4") or {}).get("reason"))
    return out


# ---------- 다수결 ----------
def vote_label(labels):
    """유효한 판정 2개 이상에서 다수결. 셋이 모두 다르면 '약함'. 판정이 2개뿐이고 갈리면 None(재시도)."""
    if len(labels) < 2:
        return None
    c = Counter(labels)
    top, cnt = c.most_common(1)[0]
    if cnt >= 2:
        return top
    if len(labels) == 3 and set(labels) == set(LABELS):
        return "약함"
    return None


def vote_q4(labels):
    if len(labels) < 2:
        return None
    top, cnt = Counter(labels).most_common(1)[0]
    return top if cnt >= 2 else None


# ---------- 점수 ----------
def score(q1, q2, q3, q4):
    labels = [q1, q2, q3]
    none_cnt = labels.count("없음")
    weak_cnt = labels.count("약함")
    if none_cnt >= 2:
        return 0
    if none_cnt == 1:
        return 1
    if weak_cnt >= 2:
        return 1
    if weak_cnt == 1 or q4 == "아니오":
        return 2
    return 3


# ---------- 한 글 판정 (이미 받은 판정들로) ----------
def judge_runs(sentences, runs):
    n = len(sentences)
    checked = [check_run(r, sentences) for r in runs]
    flags, voted, evidence, split = [], {}, {}, []
    for k in QUESTIONS:
        valid = [c[k] for c in checked if c[k]["valid"]]
        if len(valid) < len(runs):
            flags.append(f"{k}:무효판정{len(runs) - len(valid)}")
        v = vote_label([x["label"] for x in valid])
        if v is None:
            return dict(status="needs_retry", reason=f"{k}: 유효 판정 부족 또는 동률", n=n, flags=flags)
        if len({x["label"] for x in valid}) > 1:
            split.append(k)
        voted[k] = v
        mine = [x for x in valid if x["label"] == v]
        if v != "없음" and k in ("q1", "q3"):
            ok = [x for x in mine if position_ok(k, x["idx"], n)]
            evidence[k] = (ok or mine)[0]
            evidence[k]["position_ok"] = bool(ok)
        else:
            evidence[k] = mine[0]
    # 위치 불일치: 한 글에서 한 번만 한 단계 낮춘다 (q1 먼저)
    for k in ("q1", "q3"):
        if voted[k] != "없음" and not evidence[k]["position_ok"]:
            flags.append(f"{k}:위치불일치→낮춤")
            voted[k] = DOWN[voted[k]]
            break
    q4_votes = [c["q4"]["label"] for c in checked if c["q4"]["valid"]]
    q4 = vote_q4(q4_votes)
    if q4 is None and voted["q3"] != "없음":
        return dict(status="needs_retry", reason="q4: 유효 판정 부족 또는 동률", n=n, flags=flags)
    if voted["q3"] == "없음":
        q4 = "아니오"
    elif len(set(q4_votes)) > 1:
        split.append("q4")
    return dict(status="ok", n=n, labels=voted, q4=q4, score=score(voted["q1"], voted["q2"], voted["q3"], q4),
                split=split, flags=flags,
                evidence={k: {kk: vv for kk, vv in e.items() if kk in ("quote", "idx", "reason", "position_ok")}
                          for k, e in evidence.items()})


# ---------- LLM 연결 ----------
class OllamaBackend:
    """로컬 Ollama(예: A.X 4.0 Light를 올려 둔 경우). run(prompt) -> dict"""

    def __init__(self, model, host="http://localhost:11434", temperature=0.3, timeout=300):
        self.model, self.host, self.temperature, self.timeout = model, host, temperature, timeout

    def run(self, prompt):
        import urllib.request
        body = json.dumps({"model": self.model, "stream": False, "format": "json",
                           "options": {"temperature": self.temperature},
                           "messages": [{"role": "user", "content": prompt}]}).encode("utf8")
        req = urllib.request.Request(self.host + "/api/chat", data=body, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=self.timeout) as r:
            return json.loads(json.loads(r.read())["message"]["content"])


def judge_essay(task_prompt, answer_text, backend, runs=RUNS, retries=2, splitter=None):
    sentences = prepare_sentences(answer_text, splitter)
    prompt = build_prompt(task_prompt, sentences)
    results = []
    for _ in range(runs):
        for _try in range(retries + 1):
            try:
                results.append(backend.run(prompt))
                break
            except Exception:
                if _try == retries:
                    results.append(None)
    out = judge_runs(sentences, results)
    out["sentences"] = sentences
    return out


# ---------- 저장된 판정 파일로 채점 (CLI) ----------
def score_saved(input_dir, run_dirs, out_path):
    input_dir = Path(input_dir)
    res = {}
    for f in sorted(input_dir.glob("*.json")):
        inp = json.loads(f.read_text(encoding="utf8"))
        runs = []
        for d in run_dirs:
            p = Path(d) / f.name
            runs.append(json.loads(p.read_text(encoding="utf8")) if p.exists() else None)
        res[inp["essay_id"]] = judge_runs(inp["sentences"], runs)
    Path(out_path).write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf8")
    return res


if __name__ == "__main__":
    # python tools/structure_judge.py <입력폴더> <결과.json> <판정폴더1> <판정폴더2> <판정폴더3>
    if len(sys.argv) < 5:
        print(__doc__)
        sys.exit(1)
    r = score_saved(sys.argv[1], sys.argv[3:], sys.argv[2])
    print(Counter(v.get("score", v["status"]) for v in r.values()))
