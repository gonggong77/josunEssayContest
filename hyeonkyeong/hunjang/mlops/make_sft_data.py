"""도구 호출 학습 데이터 만들기(훈장님 LoRA용, v4). Q12: 도구 호출이 약하면 훈장님 LoRA를 도구 호출 데이터로 학습한다.

본보기 훈장님(목업 정책 = 규칙을 지키는 훈장님)이 여러 상황에서 수업한 대화를 만들고, 에이전트 걸음마다
'그때까지의 대화 → 다음 말 + 도구 호출'을 학습 예시 하나로 쓴다. 형식은 HF chat template 의 tools 꼴(messages + tools).

v3에서 달라진 점(12/10 앱 시험에서 나온 문제를 겨냥):
- 지금 코드의 도구 형식(spellcheck(target=essay|answer), 기다리는 도구 뒤 턴 종료, 분량 짧은 훈수)과 프롬프트 v3로 만든다.
- 가상 학생 반응을 넓힌다('네'의 여러 꼴, 모르겠어요, 짧은 답, 틀리게 고쳐 쓰기).
- 오류 회복: 일부 걸음 앞에 잘못된 도구 호출과 그 오류 결과를 끼워 넣고, 정답은 올바른 다음 걸음으로 둔다.
- 대사 다듬기(--rewrite claude): 도구 호출 순서는 목업 그대로, 학생이 보는 말만 Claude가 스승 말투로 다시 쓴다.
  인용(「」, "")·숫자가 바뀌거나 말투·글자 검사에 걸리면 원래 대사를 쓴다.
- 자동 거르기: 정답 대사가 말투 섞임·영어/코드 조각·마크다운에 걸리면 버린다. 같은 상황은 3개까지만.

v4에서 달라진 점(v3 골든셋에서 표현 스승이 맞춤법 쌍을 잘못 옮겨 적음: G11, G23):
- 표현 스승은 틀린 말·고친 말·학생 문장을 옮겨 적지 않고 [오류N], [오류N 문장]으로 가리킨다(프롬프트 v4).
  서버가 spellcheck 결과에서 원문 그대로 채운다(hunjang/fill.py). 학습 정답은 자리표시 꼴(메시지의 raw)이다.
- 대사 다듬기에서 자리표시가 하나라도 바뀌거나 빠지면 원래 대사를 쓴다.

v5에서 달라진 점(강사님 피드백: 앞 답 기억, 답 따라 다른 지도, 단계별 힌트, 스승 간 학습 연계):
- 가상 학생: 답할 차례마다 답의 종류(좋은 답·반쯤 맞은 답·딴소리·모르겠음·짧은 답)를 뽑고, 훈장님 수업의 답은 Claude가
  학생 글과 스승 질문을 보고 그 종류대로 짓는다(--student claude). 표현 수업은 바르게 고침·그대로 냄·모르겠음.
- 목업 정책이 답 종류에 따라 칭찬·되묻기·힌트 1→2→3단계로 갈라지고, complete_lesson summary 에 학생이 어려워한 점을 적는다.
  서버가 그 메모를 [앞 수업 메모]로 다음 스승 프롬프트에 넣는다(걸음마다 그때까지의 메모만: _snap.done_lessons).
- 같은 글·같은 평가로 학생만 바꾼 대화를 짝지어 만든다(같은 질문, 다른 지도).

골든셋 글은 쓰지 않는다. 글: mlops/학습데이터/연습글_v2.json(없으면 v1).

  python mlops/make_sft_data.py --n 900                                     → 파일 모드(기본): 요청을 data/sft/v5_work/requests 에 뽑고 멈춘다.
      다른 Claude가 answers 에 답을 쓰면 같은 명령을 다시 돌린다. 요청이 없을 때까지 되풀이 → data/sft/hunjang_tools_v5.jsonl (+ 해시)
      학생 답은 훈장님 질문을 보고 지어야 해서 대화가 한 차례에 한 걸음씩 나아간다(씨앗이 같아 다시 돌려도 똑같이 흘러간다).
  python mlops/make_sft_data.py --n 900 --via api                           → Claude API로 한 번에(키 필요)
  python mlops/make_sft_data.py --n 20 --student pool --rewrite none        → 빠른 확인용(Claude 안 씀)
"""
import argparse
import copy
import hashlib
import json
import random
import re
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "mlops"))
from golden_runner import EXPR_END, EXPR_MARK, HUNJANG_END, JUNK_RE, MODERN, QUOTE_RE, run_case  # noqa: E402
from hunjang import config, evaljson, korean_tools, mock_evaluator, mock_policy  # noqa: E402
from hunjang.fill import PLACE_RE  # noqa: E402
from hunjang.graph import model_messages, said  # noqa: E402
from hunjang.rubric import ITEM_NAMES  # noqa: E402
from hunjang.service import Runtime  # noqa: E402
from sft_claude import FileClaude, Pending  # noqa: E402
from hunjang.tools import PERSONA_TOOLS, SPECS, next_hint, run_tool, tool_specs  # noqa: E402

DIR = ROOT / "mlops" / "학습데이터"
CONFIRM = ["네", "네, 배우겠습니다", "좋아요", "네 시작해요", "넵", "알겠습니다"]
UNSURE = ["모르겠어요.", "잘 모르겠어요. 힌트 주세요.", "음... 어렵네요."]
NAME = {"hunjang": "훈장님", "expression": "표현 스승"}


def essays():
    p = DIR / "연습글_v2.json"
    p = p if p.exists() else DIR / "연습글_v1.json"
    return [it for it in json.load(open(p, encoding="utf-8"))["items"] if len(it["input"]["문장"]) >= 4]


def random_profile(rng):
    kind = rng.choices(["required", "choice", "perfect"], [0.7, 0.25, 0.05])[0]
    sc = {n: 3 for n in ITEM_NAMES}
    if kind == "required":
        for n in rng.sample(ITEM_NAMES, rng.randint(1, 4)):
            sc[n] = rng.choice([0, 1])
        for n in rng.sample(ITEM_NAMES, rng.randint(0, 3)):
            if sc[n] == 3:
                sc[n] = 2
    elif kind == "choice":
        for n in rng.sample(ITEM_NAMES, rng.randint(1, 5)):
            sc[n] = 2
    cands = [n for n, v in sc.items() if v == 2]
    script = {"structure": rng.choice(["solve", "give_up"]), "end": rng.choice(["revise", "leave"]),
              "choose": rng.sample(cands, rng.randint(0, len(cands))) if kind == "choice" else [],
              "confirm": rng.choice(CONFIRM)}
    return sc, script


# ---------------- 가상 학생(v5) ----------------
KINDS = {"good": 0.30, "partial": 0.25, "wrong": 0.15, "unsure": 0.20, "short": 0.10}   # 훈장님 수업의 답
EXPR_KINDS = {"fix": 0.55, "same": 0.25, "unsure": 0.20}                               # 맞춤법 수업의 고쳐 쓰기
WORD_KINDS = {"good": 0.45, "wrong": 0.20, "partial": 0.10, "unsure": 0.25}              # 낱말 수업(wrong = 낱말을 안 바꾸고 그대로 냄)
POOL = {   # --student pool(빠른 확인용)과 Claude 실패 때 쓰는 답
    "good": ["제 글 둘째 문장 뒤에 우리 반에서 직접 겪은 일을 예로 넣겠습니다.", "첫 문장에 제 생각을 분명하게 밝히고, 까닭을 두 가지로 나눠 쓸게요."],
    "partial": ["예를 더 넣으면 될 것 같아요.", "좀 더 자세하게 쓰면 될 것 같아요."],
    "wrong": ["글씨를 더 또박또박 쓰면 될 것 같아요.", "맞춤법을 고치면 될 것 같아요."],
    "unsure": UNSURE + ["어떻게 해야 할지 모르겠어요 ㅠ", "힌트 좀 주세요."],
    "short": ["네.", "예시요", "음.."],
}
STUDENT_SYSTEM = """너는 논술 서당 앱으로 공부하는 중학생이다. 스승의 마지막 말에 학생으로서 답한다.
- 평범한 중학생 말투("~요", "~것 같아요", "~할게요"). 가끔 "ㅠ", "음.." 정도. 스승의 사극 말투를 흉내 내지 않는다.
- 아래 '답의 종류'를 반드시 지킨다. 한두 문장, 60자 안쪽.
  good: 질문에 딱 맞고 구체적이다. 학생 자기 글의 내용·문장과 이어지는 겪은 일, 예, 까닭, 이음말 등을 말한다.
  partial: 방향은 맞지만 막연하다. 무엇을 어떻게 할지 구체적으로 말하지 않는다.
  wrong: 질문과 어긋난다(글씨, 맞춤법, 분량, 엉뚱한 주제 등).
  unsure: 모르겠다, 어렵다, 힌트를 달라고 한다. 매번 다르게 말한다.
  short: 한두 낱말.
- 글 전체를 다시 쓰지 않는다."""
STUDENT_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["text"], "properties": {"text": {"type": "string"}}}


def student(rng, ev, claude, log):
    """가상 학생. 훈장님 수업은 종류를 뽑아 Claude(또는 POOL)가 짓고, 표현 수업은 고쳐 쓰기를 흉내 낸다.
    뽑은 종류는 mock_policy.ANSWER_KINDS 에 알린다(목업 훈장님만 본다. 실제 모델은 답을 읽고 판단해야 한다)."""
    sents = "\n".join(f"{i}. {s['text']}" for i, s in enumerate(ev["답안"]["문장"][:15], 1))
    topic = evaljson.topic_text(ev)[:300]

    def say(last, good, q):
        word = bool(last and last["speaker"] == "expression" and "낱말" in last["text"])   # 낱말 수업(목업 대사로 가린다)
        if last and last["speaker"] == "expression" and not word:   # 맞춤법 수업: 고쳐 쓰기를 흉내 낸다
            k = rng.choices(list(EXPR_KINDS), list(EXPR_KINDS.values()))[0]
            text = {"fix": good, "same": q or good, "unsure": rng.choice(POOL["unsure"])}[k]
            mock_policy.ANSWER_KINDS[text] = {"fix": "good", "same": "wrong"}.get(k, k)
            log.append(k)
            return text
        kinds = WORD_KINDS if word else KINDS
        k = rng.choices(list(kinds), list(kinds.values()))[0]
        text = (q or good) if word and k == "wrong" else rng.choice(POOL[k])   # 낱말 수업의 딴소리 = 문장을 그대로 냄
        if claude and k != "short" and not (word and k == "wrong"):
            lesson = "\n[수업] 문제 낱말을 알맞은 낱말로 바꾸어 문장을 다시 쓰는 수업이다. good이면 고친 문장 한 줄만 쓴다." if word else ""
            try:
                text = claude.ask_json(STUDENT_SYSTEM, f"[논제] {topic}\n[내 글]\n{sents}{lesson}\n[스승의 마지막 말] {(last or {}).get('text', '')[:400]}\n"
                                       f"[답의 종류] {k}", STUDENT_SCHEMA)["text"].strip() or text
            except Exception as e:  # noqa: BLE001
                print("  학생 답 짓기 실패:", e, flush=True)
        mock_policy.ANSWER_KINDS[text] = k
        log.append(k)
        return text
    return say


PAIRS = {"은": "는", "이": "가", "을": "를", "과": "와", "으로": "로", "이라는": "라는", "이라고": "라고"}
JOSA_RE = re.compile(r"([가-힣])(['\"」]?(?:\([^()]{1,3}\))?)(은|이|을|과|와|으로)\((는|가|를|와|과|로)\)|([가-힣])(['\"」])(이라는|이라고|라는|라고|은|는|을|를|이|가)(?=[\s,.?!]|$)")


def fix_josa(text):
    """목업 대사의 '은(는)'·'이(가)' 꼴과 인용 뒤 조사를 앞 글자 받침에 맞춘다('외모'이라는 → '외모'라는)."""
    def pick(ch, josa):
        base = next((k for k, v in PAIRS.items() if josa in (k, v)), josa)
        code = (ord(ch) - 0xAC00) % 28
        if not code or (base == "으로" and code == 8):   # 받침 없음(ㄹ 받침 + 으로 → 로)
            return PAIRS[base]
        return base

    def one(m):
        if m.group(1):
            return m.group(1) + m.group(2) + pick(m.group(1), m.group(3))
        return m.group(5) + m.group(6) + pick(m.group(5), m.group(7))
    return JOSA_RE.sub(one, text).replace(" 이로구먼", "이로구먼")


def to_hf(m):
    if m["role"] == "assistant":
        d = {"role": "assistant", "content": fix_josa(said(m))}
        if m.get("tool_calls"):
            d["tool_calls"] = [{"type": "function", "function": {"name": c["name"], "arguments": c["arguments"]}} for c in m["tool_calls"]]
        return d
    if m["role"] == "tool":
        return {"role": "tool", "name": m.get("name"), "content": m["content"]}
    return {"role": m["role"], "content": m["content"]}


# ---------------- 대사 검사 ----------------
def line_ok(text, speaker):
    """정답 대사로 써도 되는가: 영어·코드 조각·마크다운 없음, 스승 말투 섞임 없음, 문장 끝이 스승 말투."""
    if not text:
        return True
    bare = PLACE_RE.sub("", QUOTE_RE.sub("", text))
    if JUNK_RE.search(bare):
        return False
    if (speaker == "expression" and "자네" in bare) or (speaker == "hunjang" and EXPR_MARK.search(bare)):
        return False
    pat = EXPR_END if speaker == "expression" else HUNJANG_END
    ends = [s.strip().strip('"').rstrip(": ") for s in re.split(r"(?<=[.!?])\s+|\n", bare) if len(s.strip()) >= 4 and not s.strip().startswith("-")]
    return all(pat.search(s) and not MODERN.search(s) for s in ends)


def keeps_facts(old, new):
    """다듬은 대사가 인용(「」, "")·숫자·자리표시([오류N])를 그대로 지켰는가."""
    quotes = re.findall(r'「[^」]*」|"[^"]*"', old)
    nums = re.findall(r"\d+", old)
    places = sorted(m.group(0) for m in PLACE_RE.finditer(old))
    return (all(q in new for q in quotes) and all(n in new for n in nums)
            and places == sorted(m.group(0) for m in PLACE_RE.finditer(new)))


# ---------------- 대사 다듬기(Claude) ----------------
REWRITE_SYSTEM = """너는 청소년 논술 서당 앱의 대사 작가다. 대화 기록에서 [다듬을 줄]로 표시한 스승의 말을 더 자연스럽게 다시 쓴다.
- 훈장님: 사극풍 하게체만("~하게", "~일세", "~구먼", "~겠나"). 학생은 "자네". "~하오", "~겠소", "그대"는 쓰지 않는다.
- 표현 스승: 사극풍 하오체만("~이오", "~하시오", "~겠소", "~보시구려"). 학생은 "그대". "자네"는 쓰지 않는다.
- 한 줄에 2~4문장. 쉬운 낱말. 마크다운·영어·기호 목록을 쓰지 않는다. 다만 원래 줄의 "- [오류N]: 까닭" 줄바꿈 목록은 그대로 둔다.
- [오류N], [오류N 문장]은 서버가 맞춤법 검사 결과로 채우는 자리표시다. 글자 하나 바꾸지 않고 같은 개수만큼 그대로 넣는다. 틀린 말·고친 말·학생 문장을 직접 풀어 쓰지 않는다.
- 원래 줄의 뜻과 할 일을 바꾸지 않는다. 원래 줄에 없는 사실(점수, 오류, 문장)을 보태지 않는다.
- 원래 줄의 따옴표 인용("…", 「…」)과 숫자는 글자 하나 바꾸지 않고 그대로 넣는다.
- 바로 앞 학생의 말에 어울리게 받는다(모르겠다고 하면 다독이고, 짧게 답하면 한 번 더 생각해 보게 하는 식). 앞에서 한 말을 되풀이하지 않는다.
- 학생의 답을 받는 줄은 학생이 한 말의 낱말을 짚어 받는다. 원래 줄에 있는 학생 말 인용('…')은 줄이거나 다듬어도 되지만 빼지 않는다.
- 칭찬, 되묻기, 바로잡기, 힌트, 요점 정리 가운데 원래 줄이 하는 일을 그대로 한다. 힌트는 단계(질문 좁히기 → 학생 글 문장 짚기 → 다른 소재 본보기)를 지키고 앞 힌트와 겹치지 않게 쓴다.
- '앞의 … 공부'처럼 앞 수업을 이어 받는 말과 글 고치기 권유에서 어려워한 항목을 짚는 말은 남긴다.
- 도구 이름이나 내부 절차를 말하지 않는다."""
REWRITE_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["lines"], "properties": {"lines": {"type": "array", "items": {
    "type": "object", "additionalProperties": False, "required": ["id", "text"],
    "properties": {"id": {"type": "string"}, "text": {"type": "string"}}}}}}


def transcript(msgs):
    out = []
    for m in msgs:
        if m["role"] == "user":
            out.append(("(앱 알림) " if m["content"].startswith("[") else "학생: ") + m["content"][:200])
        elif m["role"] == "tool":
            out.append(f"(도구 {m.get('name')} 결과) {m['content'][:300]}")
        elif m["role"] == "assistant" and said(m).strip():
            out.append(f"[다듬을 줄 {m['id']}] {NAME.get(m.get('speaker'), '훈장님')}: {said(m)}")
    return "\n".join(out)


def rewrite(claude, msgs, stats):
    """대화의 스승 말을 다듬어 msgs 안에서 바꾼다. 검사에 걸린 줄은 원래 대사를 둔다."""
    lines = {m["id"]: m for m in msgs if m["role"] == "assistant" and said(m).strip()}
    if not lines:
        return
    try:
        got = claude.ask_json(REWRITE_SYSTEM, transcript(msgs), REWRITE_SCHEMA)["lines"]
    except Exception as e:  # noqa: BLE001
        stats["rewrite_fail"] += 1
        print("  다듬기 실패:", e, flush=True)
        return
    for g in got:
        m = lines.get(g["id"])
        new = (g["text"] or "").strip()
        if m and new and keeps_facts(said(m), new) and line_ok(new, m.get("speaker")):
            stats["rewritten" if new != said(m) else "same"] += 1   # same: 다듬기 답이 원래 대사 그대로
            m["raw" if "raw" in m else "content"] = new   # 학습 정답은 모델이 쓸 꼴(자리표시 그대로)
        elif m:
            stats["kept"] += 1


def rewrite_or_wait(claude, msgs, stats):
    try:
        rewrite(claude, msgs, stats)
    except Pending:
        pass


# ---------------- 오류 회복 ----------------
def wrong_step(rng, state, persona, target_calls, rt):
    """정답이 아닌 도구를 하나 골라 실제로 돌려 오류가 나면 (assistant, tool) 메시지 쌍을 돌려준다."""
    names = [n for n in PERSONA_TOOLS.get(persona, []) if n not in {c["name"] for c in target_calls}]
    rng.shuffle(names)
    for name in names[:4]:
        args = {"target": "answer"} if name == "spellcheck" else {}
        if "lesson_id" in SPECS[name][2]:
            args = {"lesson_id": rng.choice(["L1", "L2", "L3"])}
        res, _, _ = run_tool(name, args, copy.deepcopy(state), rt)
        if isinstance(res, dict) and res.get("error"):
            res = dict(res, next=next_hint(state))
            return [{"role": "assistant", "content": "", "tool_calls": [{"type": "function", "function": {"name": name, "arguments": args}}]},
                    {"role": "tool", "name": name, "content": json.dumps(res, ensure_ascii=False)}]
    return None


def write_review(path, rng, n=20):
    """사람이 훑어볼 검수용 샘플 n개(직전 맥락 + 정답 대사·도구 호출)를 .검수20.md 로 남긴다."""
    rows = open(path, encoding="utf-8").read().splitlines()
    out = [f"# 학습 데이터 검수 샘플 {n}개 ({Path(path).name})", "", "각 예시: 직전 맥락 몇 줄 → **정답**(모델이 배울 말과 도구 호출)", ""]
    for k, line in enumerate(rng.sample(rows, min(n, len(rows))), 1):
        d = json.loads(line)
        out.append(f"## {k}. {NAME.get(d['meta']['persona'], d['meta']['persona'])} · 글 {d['meta']['essay']}")
        for m in d["messages"][1:-1][-4:]:
            body = (m.get("content") or "")[:220].replace("\n", " ")
            calls = ", ".join(f"{c['function']['name']}({json.dumps(c['function']['arguments'], ensure_ascii=False)})" for c in m.get("tool_calls") or [])
            out.append(f"- ({m['role']}{' ' + m.get('name', '') if m['role'] == 'tool' else ''}) {body} {('→ ' + calls) if calls else ''}".rstrip())
        t = d["messages"][-1]
        calls = ", ".join(f"{c['function']['name']}({json.dumps(c['function']['arguments'], ensure_ascii=False)})" for c in t.get("tool_calls") or [])
        out += ["", f"**정답** {t.get('content') or '(말 없음)'}" + (f"  → `{calls}`" if calls else ""), ""]
    Path(path + ".검수20.md").write_text("\n".join(out), encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=900, help="만들 대화 수(같은 글·평가로 학생만 바꾼 두 대화씩 짝)")
    ap.add_argument("--student", choices=["claude", "pool"], default="claude", help="훈장님 수업의 학생 답을 지을 곳")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--rewrite", choices=["claude", "none"], default="claude")
    ap.add_argument("--err_ratio", type=float, default=0.12, help="오류 회복 예시를 끼울 걸음 비율")
    ap.add_argument("--via", choices=["files", "api"], default="files", help="files: 요청을 파일로 뽑고 다른 Claude가 쓴 답을 읽는다 / api: Claude API")
    ap.add_argument("--work", default=str(ROOT / "data" / "sft" / "v5_work"), help="--via files 의 요청(requests)·답(answers) 폴더")
    ap.add_argument("--workers", type=int, default=6, help="--via api 의 동시 요청 수")
    ap.add_argument("--cap", type=int, default=3, help="같은 상황(직전 메시지·정답 도구) 예시 최대 수")
    ap.add_argument("--out", default=str(ROOT / "data" / "sft" / "hunjang_tools_v5.jsonl"))
    a = ap.parse_args()
    params = config.load_params(overrides={"모델.backend": "mock", "도구.맞춤법": "mock"})   # 맞춤법도 목업: 컴퓨터마다 같은 데이터(바른 AI 키가 있어도)
    if params["도구"].get("사전", "auto") != "mock" and not (config.REPO_TOOLS / "krdict_cache.json").exists():
        raise SystemExit("멈춤: tools/krdict_cache.json 이 없다(git에 없음). 사전 결과가 달라져 저장된 답과 맞지 않으니, 데이터를 만든 컴퓨터에서 옮겨 온다.")
    pool = essays()
    rng = random.Random(a.seed)
    rt = Runtime(params, db_path=":memory:")   # 오류 회복 예시용
    claude = None
    if a.rewrite == "claude" or a.student == "claude":
        if a.via == "api":
            from sft_claude import Claude
            claude = Claude(params, effort="low")
        else:
            claude = FileClaude(a.work, {STUDENT_SYSTEM: ("학생", 10, {"text": "학생 답"}),
                                         REWRITE_SYSTEM: ("다듬기", 5, {"lines": [{"id": "m_0002", "text": "다듬은 말"}]})})
            a.workers = 1
    stats = {"conv": 0, "examples": 0, "dropped_line": 0, "dropped_dup": 0, "err_steps": 0, "rewritten": 0, "same": 0, "kept": 0, "rewrite_fail": 0}
    seen, bad_lines, kinds = {}, [], []
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    # 1) 목업 훈장님으로 대화를 돈다. 같은 글·평가로 학생만 바꾼 두 대화씩(학생 답을 지으려고 Claude를 부르니 동시에 여럿)
    jobs = []
    typo = [it for it in pool if korean_tools.mock_spellcheck(it["text"])["errors"]]   # 맞춤법 목업이 오류를 잡는 글(105편 중 12편)
    for k in range(0, a.n, 2):
        sc, script = random_profile(rng)
        # 문법 수업이면 대개 오류가 잡히는 글로: 그래야 [오류N]·다시 고쳐 쓰기 예시가 생긴다
        it = rng.choice(typo if sc["문법의 정확성"] <= 1 and typo and rng.random() < 0.7 else pool)
        jobs += [(k + d, it, sc, dict(script), rng.randrange(1 << 30)) for d in range(min(2, a.n - k))]
    local = threading.local()

    def one(job):
        k, it, sc, script, seed = job
        if not hasattr(local, "rt"):
            local.rt = Runtime(params, db_path=":memory:")
        topic = it["input"]["논제"].replace("\r", "")
        ev = mock_evaluator.evaluate(topic, it["text"])
        ev["답안"]["문장"] = it["input"]["문장"]
        for item in ev["항목"]:
            item["score"] = sc[item["이름"]]
        log = []
        script["say"] = student(random.Random(seed), ev, claude if a.student == "claude" else None, log)
        try:
            run = run_case(local.rt, {"eval_json": ev, "script": script})
        except Pending:   # 학생 답이 아직 없다(파일 모드): 다음 차례에 이 대화를 처음부터 다시 돈다
            return None
        kinds.extend(log)
        return None if run["error"] else (k, it, run["state"], copy.deepcopy(run["state"]["messages"]))

    from concurrent.futures import ThreadPoolExecutor
    convs = []
    with ThreadPoolExecutor(a.workers if a.student == "claude" else 1) as px:
        for j, c in enumerate(px.map(one, jobs), 1):
            if c:
                convs.append(c)
            if j % 50 == 0:
                print(f"대화 {j}/{len(jobs)}", flush=True)
    stats["conv"] = len(convs)
    print(f"대화 {len(convs)}개 생성", flush=True)
    # 2) 대사 다듬기(Claude, 동시에 여러 개)
    if a.rewrite == "claude":
        with ThreadPoolExecutor(a.workers) as pool_x:
            for j, _ in enumerate(pool_x.map(lambda c: rewrite_or_wait(claude, c[3], stats), convs), 1):
                if j % 50 == 0:
                    print(f"다듬기 {j}/{len(convs)}", flush=True)
    if getattr(claude, "pending", None):   # 파일 모드: 답이 없는 요청을 뽑고 멈춘다. 답을 채운 뒤 같은 명령을 다시 돌린다
        n = claude.write_requests()
        print(f"멈춤: 답이 필요한 요청 {len(claude.pending)}건 → {a.work}/requests 에 파일 {n}개. "
              f"answers 에 답을 쓴 뒤 같은 명령을 다시 돌리세요(완성 대화 {len(convs)}/{len(jobs)}).")
        return
    # 3) 걸음마다 예시 하나: 그 걸음 때의 상태(_snap)로 시스템 프롬프트를 똑같이 다시 만든다
    with open(a.out, "w", encoding="utf-8") as f:
        for k, it, st, msgs in convs:
            for i, m in enumerate(msgs):
                if m["role"] != "assistant" or not (said(m) or m.get("tool_calls")):
                    continue
                persona = m.get("speaker", "hunjang")
                if not line_ok(said(m), persona):
                    stats["dropped_line"] += 1
                    bad_lines.append(said(m))
                    continue
                prev = next((x["content"] for x in reversed(msgs[:i]) if x["role"] in ("user", "tool")), "")
                sig = (persona, prev, said(m), json.dumps(m.get("tool_calls") or [], ensure_ascii=False, sort_keys=True))
                seen[sig] = seen.get(sig, 0) + 1
                if seen[sig] > a.cap:
                    stats["dropped_dup"] += 1
                    continue
                hist = dict(st, messages=msgs[:i], persona=persona, **(m.get("_snap") or {}))
                mm = [to_hf(x) for x in model_messages(hist, params)]
                if m.get("tool_calls") and rng.random() < a.err_ratio:
                    w = wrong_step(rng, hist, persona, m["tool_calls"], rt)
                    if w:
                        mm += w
                        stats["err_steps"] += 1
                sample = {"messages": mm + [to_hf(m)], "tools": tool_specs(persona),
                          "meta": {"conv": k, "essay": it["id"], "persona": persona}}
                f.write(json.dumps(sample, ensure_ascii=False) + "\n")
                stats["examples"] += 1
    sha = hashlib.sha256(Path(a.out).read_bytes()).hexdigest()[:12]
    Path(a.out + ".sha").write_text(sha)
    stats["student_kinds"] = {k: kinds.count(k) for k in sorted(set(kinds))}
    json.dump(dict(stats, sha=sha, essays=len(pool), rewrite=a.rewrite, student=a.student, seed=a.seed),
              open(a.out + ".stats.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    write_review(a.out, rng)
    print(f"대화 {stats['conv']}개 → 학습 예시 {stats['examples']}개: {a.out} (sha {sha})")
    print(json.dumps(stats, ensure_ascii=False))
    for t in sorted(set(bad_lines))[:5]:
        print("  걸러진 대사 예:", t[:120])


if __name__ == "__main__":
    main()
