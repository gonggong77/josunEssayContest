"""LangGraph: 에이전트(모델) ⇄ 도구 고리. 흐름을 코드로 고정하지 않고, 매 걸음 모델이 다음 도구를 고른다.

   START → agent ─(도구 호출 있음)→ tools ─(앱으로 넘김 아님)→ agent …
              └─(도구 호출 없음)→ END        └─(앱으로 넘김: 구성 스승 도식 수업)→ END
한 턴 = 학생(또는 앱 알림) 메시지 하나 → 훈장님/스승의 말 여러 개.
"""
import json
import operator
import re
from difflib import SequenceMatcher
from datetime import datetime, timezone, timedelta
from typing import Annotated, Any, Optional, TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph

import zlib

from . import config, evaljson, rubric, tools as T
from .fill import CLOSING_FORMS, STOCK_FORMS, drop_inner_dupes, fill, fill_quotes, fill_target, fill_volume, fix_same_start_question, fix_josa, is_stock, vary
from .llm import _call_id
from .tools import memo_lines, next_hint, run_tool, tool_specs

KST = timezone(timedelta(hours=9))


class State(TypedDict, total=False):
    messages: Annotated[list, operator.add]   # 내부 대화 기록(speaker 포함)
    session_id: str
    persona: str              # hunjang | expression | structure | manuscript
    phase: str                # ready | lesson | choosing | structure_lesson | revision_offered | ended
    plan: Optional[dict]
    active_lesson: Optional[str]
    done_lessons: list
    ui: dict
    eval_json: dict
    reeval_json: Optional[dict]
    reeval_submission_id: Optional[str]
    answer_key: Optional[dict]
    answer_key_meta: Optional[dict]
    answer_key_failed: bool
    manuscript_unavailable: bool
    structure_result: Optional[dict]
    spell_last: Optional[dict]  # 가장 최근 spellcheck: {text, errors}. 표현 스승의 [오류N] 채우기용(서버만 씀)
    steps: int                # 이번 턴에 모델을 부른 횟수
    yielded: bool
    trace: Annotated[list, operator.add]      # 골든셋 검사·학습 데이터용 기록(도구 호출, 오류, 지연)


def now():
    return datetime.now(KST).isoformat(timespec="seconds")


def system_prompt(persona, state, params):
    v = params["프롬프트"]["버전"]
    name = "expression" if persona == "expression" else "hunjang"
    base = config.load_prompt(name, v)
    ev = state["eval_json"]
    scores = ", ".join(f"{s['item']}={s['label']}" for s in rubric.item_scores(ev) if s["measured"])
    ctx = [f"\n[오늘 학생의 글]\n논제: {evaljson.topic_text(ev)[:400]}",
           "문장:\n" + "\n".join(f"{i}. {t}" for i, t in evaljson.sentences(ev)[:40]),
           f"\n[평가 요약] {scores}",
           f"[지금 상태] phase={state.get('phase')}, 진행 중 수업={state.get('active_lesson')}"]
    plan = state.get("plan")
    if plan and plan.get("lessons"):
        ctx.append("[수업 계획] " + "; ".join(f"{l['lesson_id']}:{l['teacher']}:{'/'.join(l['items'])}:{l.get('status')}" for l in plan["lessons"]))
    memo = memo_lines(state)
    if memo:
        ctx.append("[앞 수업 메모] 앞 수업에서 알게 된 학생의 모습이다. 이어지는 수업과 글 고치기 권유에 살려 쓴다.\n" + "\n".join(memo))
    return base + "\n".join(ctx)


def said(m):
    """모델이 실제로 쓴 말(자리표시 그대로). 학생에게 보인 말은 content."""
    return m["raw"] if "raw" in m else (m.get("content") or "")


def model_messages(state, params):
    persona = state.get("persona", "hunjang")
    msgs = [{"role": "system", "content": system_prompt(persona, state, params)}]
    answered = {m["tool_call_id"] for m in state["messages"] if m["role"] == "tool"}
    for m in state["messages"]:
        if m["role"] == "assistant":
            calls = [c for c in m.get("tool_calls") or [] if c["id"] in answered]   # 걸음 한도로 실행 못 한 호출은 뺀다
            if not calls and not said(m).strip():
                continue
            msgs.append({"role": "assistant", "content": said(m), "tool_calls": calls})
        elif m["role"] == "tool":
            msgs.append({"role": "tool", "content": m["content"], "tool_call_id": m["tool_call_id"], "name": m["name"]})
        elif m["role"] == "user":
            msgs.append({"role": "user", "content": m["content"]})
        # role=event(앱 화면용 말풍선: 구성 스승 마무리 멘트 등)는 모델에 보내지 않는다
    return msgs


def turn_volume(msgs):
    """바로 앞 도구 결과가 이번 턴의 teach_content 분량 결과이면 {"글자수", "제시분량"}, 아니면 None
    (분량 훈수 바로 다음 말에만 숫자를 바로잡는다)."""
    for m in reversed(msgs):
        if m["role"] == "user":
            return None
        if m["role"] == "tool":
            if m.get("name") != "teach_content":
                return None
            try:
                r = json.loads(m.get("content") or "{}")
            except ValueError:
                return None
            return r if isinstance(r, dict) and "제시분량" in r else None
    return None


def repeats(text, msgs):
    """앞서 한 말과 같거나 거의 같다(골든 '반복_없음'과 같은 잣대: 60자 넘는 말의 앞 200자가 85% 넘게 겹침)."""
    return bool(text) and any(m["role"] == "assistant" and (said(m) == text or (len(text) >= 60 and SequenceMatcher(
        None, text[:200], said(m)[:200]).ratio() > 0.85)) for m in msgs)


def spell_pairs(msgs):
    """이 대화에서 맞춤법 도구가 찾은 (틀린 말, 고친 말) 쌍."""
    out = []
    for m in msgs:
        if m["role"] == "tool" and m.get("name") == "spellcheck":
            try:
                out += [(e["origin"], e["revised"]) for e in json.loads(m["content"]).get("errors") or []]
            except (ValueError, KeyError, TypeError):
                pass
    return out


def seen_text(state):
    return (evaljson.essay_text(state["eval_json"]) if state.get("eval_json") else "") + " ".join(
        m["content"] for m in state["messages"] if m["role"] == "user")


def foreign(text, seen):
    return [w for w in re.findall(r"[A-Za-z]{2,}", text) if w not in seen]


SENT_SPLIT = re.compile(r"(?<=[.?!])\s+")
QUOTE_CH = re.compile(r"['‘’\"“”「」]")


def repeated_sentences(text, msgs):
    """이 세션에서 앞서 한 말에 이미 있던 문장(15자 넘고, 따옴표·상투어 아닌 것). Q1: 바로 앞 말이 아니라 세션 전체를 본다."""
    before = [m.get("content") or "" for m in msgs if m["role"] == "assistant"] + [said(m) for m in msgs if m["role"] == "assistant"]
    out = []
    for s in SENT_SPLIT.split((text or "").strip()):
        s = s.strip()
        if len(s) >= 15 and not QUOTE_CH.search(s) and not is_stock(s) and any(s in b for b in before):
            out.append(s)
    return out


def flaw(text, state):
    """다시 뽑아야 할 말이면 까닭을, 아니면 None."""
    msgs = state["messages"]
    if repeats(text, msgs):
        return "반복"
    if repeated_sentences(text, msgs):
        return "반복문장"
    seen = seen_text(state)
    if foreign(text, seen):   # 학생 글·말에 없는 영어(작은 모델이 섞어 냄)
        return "영어"
    if any(f"'{o}'" in text and r not in text for o, r in spell_pairs(msgs) if o != r):   # 틀린 꼴을 바른 말인 양 알려 줌
        return "틀린꼴"
    return None


def chat_fresh(llm, messages, tools, state, persona):
    """모델 말이 앞선 말의 되풀이거나, 영어가 섞였거나, 틀린 꼴을 정답처럼 알려 주면 같은 입력으로 두 번까지 다시 뽑는다
    (씨앗만 바꿈, 학습 때 없던 안내는 넣지 않는다)."""
    out, k = llm.chat(messages, tools, persona=persona, history=state["messages"]), 0
    why = flaw((out.get("content") or "").strip(), state)
    # 골든 B 12/15: '반복문장'(세션 안 같은 문장)은 다시 뽑아도 거의 늘 같은 말이 나와 지연만 늘었다(7건에 다시뽑기 10번).
    # 이때는 다시 뽑지 않고 아래에서 그 문장만 뺀다.
    while k < 2 and why and why != "반복문장":
        k += 1
        out = llm.chat(messages, tools, persona=persona, history=state["messages"],
                       gen={"seed": llm.seed + k, "temperature": max(llm.temperature, 0.7)})
        why = flaw((out.get("content") or "").strip(), state)
    if why == "영어":   # 끝내 섞이면 그 낱말만 지운다(학생에게 영어를 보이지 않는다)
        bad = foreign(out["content"], seen_text(state))
        out = dict(out, content=re.sub(r" {2,}", " ", re.sub("|".join(map(re.escape, bad)), "", out["content"])))
    if why == "반복문장":   # 끝내 같은 문장을 되풀이하면 그 문장만 뺀다(남는 말이 있을 때)
        rep = {x for x in repeated_sentences(out["content"], state["messages"]) if not x.rstrip().endswith("?")}   # 물음은 남긴다
        rest = " ".join(s for s in SENT_SPLIT.split(out["content"].strip()) if s.strip() not in rep)
        if rest.strip():
            out = dict(out, content=rest)
    return dict(out, resampled=k, flaw=why)


# ---------- 서버가 지키는 수업 규칙 (2026-12-14 앱 시험 B1·B4·B5·Q3·Q4·Q6·Q7·Q8) ----------
LESSON_START_TOOLS = ("teach_content", "call_expression_teacher", "make_diagram_answer_key", "call_structure_teacher",
                      "call_manuscript_teacher")
FALSE_PRAISE = re.compile(r"[^.?!]*(잘 해냈|끝까지 붙들었|해냈구먼)[^.?!]*[.?!]?\s*")


def turn_tool(msgs):
    """이번 턴(마지막 학생 말 뒤)의 가장 최근 도구 결과 (이름, 결과 dict) | (None, None)."""
    for m in reversed(msgs):
        if m["role"] == "user":
            return None, None
        if m["role"] == "tool":
            try:
                r = json.loads(m.get("content") or "{}")
            except ValueError:
                r = {}
            return m.get("name"), r if isinstance(r, dict) else {}
    return None, None


def student_said(state):
    return [m["content"] for m in state.get("messages") or [] if m["role"] == "user" and not m["content"].startswith("[")]


def hunjang_teaches(state, l):
    """이 수업을 훈장님이 직접 말로 가르치는가(대신 맡은 구성·원고지 수업 포함)."""
    return l and (l["teacher"] == "hunjang" or (l["teacher"] == "structure" and state.get("answer_key_failed"))
                  or (l["teacher"] == "manuscript" and state.get("manuscript_unavailable")))


def clarify_reply(state, speak_as):
    """B5: 학생이 '어떤 문장이요?'처럼 되물으면 딴소리로 돌리지 않고, 모델 없이 짚은 문장을 다시 보여 준다. 해당 없으면 None."""
    msgs = state.get("messages") or []
    if not msgs or msgs[-1]["role"] != "user" or msgs[-1]["content"].startswith("[") or not T.is_clarify(msgs[-1]["content"]):
        return None
    lid = state.get("active_lesson")
    l = T._lesson(state, lid) if lid else None
    if not l:
        return None
    if speak_as == "expression":
        sent = T._expr_sentence(state, lid)
        return (f"이 문장이오: \"{sent}\" 위에 보인 고친 말을 넣어 바르게 다시 써 보시구려." if sent else None)
    if not hunjang_teaches(state, l):
        return None
    if l["items"] == [T.VOLUME]:
        b = evaljson.item_brief(state["eval_json"], T.VOLUME)
        return f"자네 글은 {b.get('글자수')}자이고 제시한 분량은 {b.get('제시분량')}자일세. {T.volume_question(b.get('글자수'), b.get('제시분량'))}"
    return T.reask("되물음", msgs[-1]["content"], l["items"][0], state)


def volume_reply(state, speak_as):
    """Q6: 분량 수업에서 학생이 답하면 서버가 받는다(셈이 맞으면 짚어 주고 complete_lesson, 아니면 셈을 도와 다시 묻기).
    모델은 분량 문답을 배운 적이 없어 맞는 답에도 '막연하구먼' 하며 내용 수업처럼 되묻는다(12/14 실제 모델). 해당 없으면 None."""
    msgs = state.get("messages") or []
    lid = state.get("active_lesson")
    l = T._lesson(state, lid) if lid else None
    if (speak_as != "hunjang" or not l or l["items"] != [T.VOLUME] or l["teacher"] != "hunjang" or not msgs
            or msgs[-1]["role"] != "user" or msgs[-1]["content"].startswith("[")):
        return None
    b = evaljson.item_brief(state["eval_json"], T.VOLUME)
    text, memo = T.volume_turn(b.get("글자수"), b.get("제시분량"), T.lesson_answers(state, lid))
    calls = [{"id": _call_id(), "name": "complete_lesson", "arguments": {"lesson_id": lid, "summary": memo}}] if memo else []
    return text, calls


RIGHT_FORM = re.compile(r"[^.?!\n]*(바른 꼴|→)[^.?!\n]*[.?!]?\s*")


def expr_giveup(text, state):
    """12/15 B1: 고쳐 쓴 문장 없이 끝나는 표현 수업의 마무리 말. 반환 (말, 기록)."""
    note = {}
    if FALSE_PRAISE.search(text):
        text = FALSE_PRAISE.sub("", text).strip()
        note["false_praise_fixed"] = True
    sp = state.get("spell_last") or {}
    errs = [e for e in (sp.get("essay_errors") or sp.get("all_errors") or []) if e.get("origin") and e.get("revised")]
    if errs:
        masked = re.sub(r"「[^」]*」", lambda m: m.group(0).replace(".", "\0"), text)   # 「생각한다.」 안의 마침표에서 끊지 않게
        text = RIGHT_FORM.sub("", masked).replace("\0", ".").strip()   # 모델이 하나만 적은 바른 꼴은 빼고 모두 다시 적는다
        pairs = ", ".join(f"「{e['origin']}」→「{e['revised']}」" for e in errs)
        text = f"{text} 바른 꼴은 {pairs}이오.".strip()
        note["right_form_added"] = len(errs)
    if "고쳐 쓰지 못했" not in text:
        parts = SENT_SPLIT.split(text) if text else []
        lead = "이번에는 고쳐 쓰지 못했구려."
        text = " ".join(parts[:1] + [lead] + parts[1:]) if parts and len(parts[0]) <= 6 else f"{lead} {text}".strip()
    return text, note


PRAISE_RE = re.compile(r"옳네|맞네|좋은 생각|바로 그것|옳거니|충분하네|생각일세|생각이구먼|생각이네|또렷해졌|잘 보았|요점일세|잘 짚었|제대로 짚었")
OFF_RE = re.compile(r"거리가 있네|잠시 접어 두세|지금 공부로 돌아오세")
JUDGE_WEAK = ("논제와 어긋남", "논제를 안 짚음", "어순만 바꿈", "잘못 인정")


def judge_answer(state, text, calls):
    """12/15 Q4·N2: 훈장님 직접 수업에서 학생 답을 모델이 거꾸로 판정하면(약한 답에 칭찬, 맞는 답에 딴소리) 서버 판정으로 바꾼다.
    반환 (말, 기록 dict | None)."""
    msgs = state.get("messages") or []
    lid = state.get("active_lesson")
    l = T._lesson(state, lid) if lid else None
    if not l or l["teacher"] != "hunjang" or l["items"] == [T.VOLUME] or not msgs or msgs[-1]["role"] != "user":
        return text, None
    ans = msgs[-1]["content"]
    answers = T.lesson_answers(state, lid)
    if ans.startswith("[") or not answers or len(answers) >= 3 or any(c["name"] == "complete_lesson" for c in calls):
        return text, None
    item = l["items"][0]
    why = T.weak_answer(ans, item, state)
    nth = sum(1 for m in msgs[T.lesson_begin(state, lid):] if m["role"] == "assistant" and (m.get("complete_refused") or m.get("judged")))
    if why in JUDGE_WEAK and (PRAISE_RE.search(text) or (why == "어순만 바꿈" and OFF_RE.search(text))):
        return T.reask(why, ans, item, state, nth), {"judged": why, "model_said": text}
    if why is None and OFF_RE.search(text):
        ev = state["eval_json"]
        ack = f"'{T._snip(ans)}'라, 그것이 자네가 말하려던 것이구먼."
        nxt = (f"다만 논제는 '{T.topic_brief(ev)}' 하고 물었네. 이 물음에 답하도록 그 생각을 한 문장으로 고쳐 본다면 어떻게 쓰겠나?"
               if T.off_topic(ev) else "그것을 자네 글에 넣는다면 어떤 문장이 되겠나? 한 문장으로 말해 보게.")
        return f"{ack} {nxt}", {"judged": "맞는 답", "model_said": text}
    return text, None


NE_RE = [(re.compile(r"(?<![가-힣])네가(?=\s)"), "자네가"), (re.compile(r"(?<![가-힣])너의(?=\s)"), "자네의"),
         (re.compile(r"(?<![가-힣])너는(?=\s)"), "자네는"), (re.compile(r"(?<![가-힣])네 (글|생각|말)"), r"자네 \1")]


def jane(text):
    """12/15 N3: 훈장님은 학생을 늘 '자네'라 부른다('네가 어려워했던' → '자네가')."""
    for pat, to in NE_RE:
        text = pat.sub(to, text)
    return text


def structure_note(state):
    """12/15 N5: 도식 수업 뒤 훈장님 말에 평가의 구조 보정 까닭(문단 수·문장 수)을 넣는다. 보정이 없었으면 빈 말."""
    cond = ((state.get("eval_json") or {}).get("측정조건") or {}).get("구조보정") or {}
    if not cond.get("적용"):
        return ""
    p, n = cond.get("문단수"), cond.get("문장수")
    return (f"평가에서는 자네 글이 문단 {p}개에 문장 {n}개라, 짜임을 한눈에 알아보기 어렵다고 보아 구조 점수를 낮추었네. "
            "다음 글에서는 생각이 바뀌는 곳마다 문단을 나누어 보게.")


HOLD_ON = re.compile(r"[ \t]*[^.?!\n \t][^.?!\n]*끝까지 붙들었[^.?!\n]*[.?!]?")
MEMO_LEADS = ["앞의 '{x}' 공부를 마쳤네. ", "'{x}' 공부는 여기서 매듭지었네. ", "'{x}'까지 함께 살펴보았구먼. "]


def memo_lead(items, n):
    """훈장님이 앞 수업을 돌아보는 말(사실만, 칭찬 없이). n: 이미 마친 수업 수(차례마다 꼴을 바꾼다)."""
    return MEMO_LEADS[n % len(MEMO_LEADS)].format(x="', '".join(items))


def no_hold_on(state, speak_as, text):
    """골든 B 12/15 G19·G11: B1에서 막은 '끝까지 붙들었구먼' 칭찬이 수업을 돌아보는 말로 남아 되풀이됐다(표현 스승도 '구먼'으로 따라 함).
    사실만 말하는 꼴로 바꾼다. 반환 (말, 바꿨나)."""
    if "끝까지 붙들었" not in text:
        return text, False
    done = state.get("done_lessons") or []
    if speak_as == "expression":
        new = "앞 수업 이야기는 훈장님께 들었소. "
    else:
        new = memo_lead(done[-1]["items"], len(done) - 1) if done else ""
    return re.sub(r"[ \t]{2,}", " ", HOLD_ON.sub(" " + new.strip() + " ", text, count=1)).strip(), True


ODD_ERR = re.compile(r"'([^']+)'에서 오류가구려\.?")


def odd_error_phrase(text):
    """골든 B 12/15 G11: "이번에도 '발생시킬수도'에서 오류가구려." → "이번에도 '발생시킬수도'가 그대로 남았구려." """
    return ODD_ERR.sub(lambda m: f"'{m.group(1)}'{T._josa(m.group(1), '이', '가')} 그대로 남았구려.", text)


VOL_REVEAL = re.compile(r"더 써야|줄여야|모자라|넘치|모자란|넘친")


def volume_first(text, n, goal):
    """12/15 N10: 분량 수업 첫마디. 실제 모델이 '800자에 맞추려면 약 2800자(8000-5200)를 더 써야 하네. … 이 항목은 이만하면 되었네.
    그럼 … 몇 자쯤 더 써야 하겠나?'처럼 답을 먼저 말하고(숫자도 10배) 맺음말 뒤에 같은 것을 물었다.
    글자 수·제시 분량만 든 사실 문장은 남기고, 질문은 서버 질문 하나로 맞춘다."""
    if not isinstance(n, int) or not isinstance(goal, int):
        return text
    keep = []
    for s_ in SENT_SPLIT.split((text or "").strip()):
        s_ = s_.strip()
        nums = {int(x.replace(",", "")) for x in re.findall(r"\d[\d,]*", s_)}
        if (not s_ or "?" in s_ or s_ in STOCK_FORMS or is_stock(s_) or VOL_REVEAL.search(s_)
                or not nums <= {n, goal}):
            continue
        keep.append(s_)
    if not keep:
        keep = [f"자네 글은 {n}자로, 제시한 {goal}자보다 너무 {'짧구먼' if n < goal else '길구먼'}."]
    return " ".join(keep + [T.volume_question(n, goal)])


def apply_rules(state, speak_as, text, calls):
    """모델 말·도구 호출을 서버 규칙으로 고친다. 반환 (말, 도구 호출, 기록 dict)."""
    note = {}
    msgs = state.get("messages") or []
    ev = state.get("eval_json") or {}
    active = state.get("active_lesson")
    # B1·Q4·Q6: 끝내면 안 되는 수업을 끝내려 하면 호출을 빼고 서버가 다시 묻는다(이번 차례는 학생 답을 기다리며 끝남)
    for c in list(calls):
        if c["name"] != "complete_lesson":
            continue
        lid = (c.get("arguments") or {}).get("lesson_id")
        lid = T._lesson_id_from_item(state, lid) or lid
        if not active or lid != active:
            continue
        b = T.completion_block(state, lid)
        if b:
            calls = [x for x in calls if x is not c]
            note["complete_refused"] = b["reason"]
            note["model_said"] = text
            if b["mode"] == "replace" or not text.strip():
                text = b["say"]
            elif "?" not in text:   # 이미 물었으면 덧붙이지 않는다
                text = f"{text.rstrip()} {b['say']}"
    if speak_as == "expression" and active and any(c["name"] == "complete_lesson" for c in calls):
        # B1: 고쳐 쓰지 못한 채 끝나면 칭찬 없이 그 사실을 말하고, 이 수업에서 짚은 바른 꼴을 모두 보여 주고 끝낸다
        sp = state.get("spell_last") or {}
        had = sp.get("essay_errors") or sp.get("all_errors")   # 고칠 곳이 없어 끝나는 수업은 '못 고쳤다'가 아니다(골든 G16)
        if had and not T.lesson_facts(state, active).get("rewrote", True):
            text, added = expr_giveup(text, state)
            note.update(added)
    text, held = no_hold_on(state, speak_as, text)
    if held:
        note["hold_on_fixed"] = True
    if speak_as == "expression":
        text = odd_error_phrase(text)
    if speak_as != "hunjang":
        return text, calls, note
    text, judged = judge_answer(state, text, calls)
    if judged:
        note.update(judged)
    text = jane(text)
    # N5: 구성 스승 수업에서 돌아온 첫마디에 구조 보정 까닭을 짚는다
    if msgs and msgs[-1]["role"] == "user" and msgs[-1]["content"].startswith("[알림] 구성 스승") and "문단" not in text:
        add = structure_note(state)
        if add:
            parts = SENT_SPLIT.split(text.strip()) if text.strip() else []
            text = " ".join(parts[:1] + [add] + parts[1:]) if parts else add
            note["structure_note"] = True
    tname, tres = turn_tool(msgs)
    # B4: 도식 정답지를 못 만들었으면 '패스하고 다음 같은 항목' 같은 말 대신 훈장님이 직접 본다고 말한다
    if tname == "make_diagram_answer_key" and tres.get("ok") is False:
        l = next((x for x in T._plan_lessons(state) if x["teacher"] == "structure" and x.get("status") != "done"), None)
        if l:
            items = "', '".join(l["items"])
            text = f"자네 글을 도식으로 옮기기가 쉽지 않구먼. 그럼 '{items}'{T._josa(items, '은', '는')} 내가 직접 보겠네."
            if not any(x["name"] == "teach_content" for x in calls):
                calls = [x for x in calls if x["name"] not in LESSON_START_TOOLS] + [
                    {"id": _call_id(), "name": "teach_content", "arguments": {"lesson_id": l["lesson_id"]}}]
            note["key_fail_said"] = True
    # Q4: 논제와 어긋난 글이면 첫 수업을 열 때 그 사실부터 말한다
    # N13: 논제에 답은 했지만 독해력이 낮은 글(평가기 관련 판정 '해당 아님')에는 "다른 이야기"라 하지 않는다
    if (any(x["name"] in LESSON_START_TOOLS for x in calls) and not state.get("done_lessons") and T.low_reading(ev)
            and not any(m.get("offtopic_noted") for m in msgs)):
        topic = T.topic_brief(ev)
        if T.off_topic(ev):
            head = f"먼저 하나 짚고 가세. 논제는 '{topic}' 하고 물었는데, 자네 글은 그 물음에 답하지 않고 다른 이야기를 했네. "
        else:
            head = f"먼저 하나 짚고 가세. 논제는 '{topic}' 하고 물었는데, 자네 글은 논제가 묻는 것을 덜 짚었네. "
        text = (head + "오늘 공부 내내 이 점을 함께 떠올려 보세. " + text).strip()
        note["offtopic_noted"] = "off" if T.off_topic(ev) else "low"
    # Q7: 수업이 많아 미룬 항목은 계획을 알릴 때 다음 서당으로 미룬다고 덧붙인다
    plan = state.get("plan") or {}
    if any(x["name"] == "announce_plan" for x in calls) and plan.get("deferred"):
        rest = "', '".join(plan["deferred"])
        later = f"한꺼번에 많이 하면 힘드니, 나머지 '{rest}'{T._josa(rest, '은', '는')} 다음 서당에서 이어 보세."
        parts = SENT_SPLIT.split(text.strip()) if text.strip() else []
        if parts and parts[-1].endswith("?"):   # '준비되었는가?' 같은 물음은 맨 끝에 둔다
            text = " ".join(parts[:-1] + [later, parts[-1]])
        else:
            text = f"{text.rstrip()} {later}".strip()
        note["deferred_said"] = plan["deferred"]
    # Q8: 아무 수업도 안 했는데 '배운 것을 살려'라고 하지 않는다
    if not state.get("done_lessons") and "배운 것을 살려" in text:
        text = re.sub(r"배운 것을 살려\s*", "평가에서 짚은 곳을 살펴 ", text)
    # B1·Q6: 학생이 한마디도 하지 않은 수업을 '잘 해냈다'고 칭찬하지 않는다
    if tname == "complete_lesson" and "error" not in tres and state.get("done_lessons"):
        d = state["done_lessons"][-1]
        no_rewrite = d.get("teacher") == "expression" and d.get("rewrote") is False and d.get("student_turns", 0) > 0
        items = "', '".join(d["items"])
        if ((d.get("student_turns", 0) == 0 and d.get("teacher") in ("hunjang", "expression")) or no_rewrite) and FALSE_PRAISE.search(text):
            said = (f"앞의 '{items}' 공부는 고쳐 쓰기까지 가지 못했구먼. 표현 스승이 보여 준 바른 꼴을 꼭 다시 보게. " if no_rewrite
                    else f"앞의 '{items}' 공부를 마쳤네. ")
            text = FALSE_PRAISE.sub(said, text, count=1).strip()
            note["false_praise_fixed"] = True
        elif no_rewrite and "가지 못했" not in text:   # 칭찬이 없어도 고쳐 쓰지 못한 사실은 말한다(돌아보는 말이 있으면 그 자리에)
            said = f"앞의 '{items}' 공부는 고쳐 쓰기까지 가지 못했구먼. 표현 스승이 보여 준 바른 꼴을 꼭 다시 보게. "
            lead = next((f.format(x=items) for f in MEMO_LEADS if f.format(x=items) in text), None)
            text = (text.replace(lead, said, 1) if lead else said + text).strip()
            note["no_rewrite_said"] = True
    # Q6·N10: 분량 수업 첫마디는 사실(글자 수·제시 분량)과 질문 하나만. 답(모자란 자 수)·맺음말·서버가 모르는 숫자는 뺀다
    if tname == "teach_content" and "error" not in tres and tres.get("items") == [T.VOLUME]:
        new = volume_first(text, tres.get("글자수"), tres.get("제시분량"))
        if new != text:
            note["volume_first"] = True
            text = new
    # N10 ③: 아직 끝내지 않는 차례(물음으로 끝남)에는 수업 맺음말을 넣지 않는다
    if state.get("active_lesson") and "?" in text and not any(c["name"] == "complete_lesson" for c in calls):
        parts = SENT_SPLIT.split(text.strip())
        kept = [s_ for s_ in parts if s_.strip() not in CLOSING_FORMS and not re.search(r"이 공부는 여기까지 하세\.", s_)]
        if len(kept) < len(parts) and kept:
            text = " ".join(kept)
            note["closing_dropped"] = True
    # Q3: 내용 수업 첫 질문에 짚을 학생 문장이 없으면 넣는다
    if tname == "teach_content" and "error" not in tres and tres.get("items") and tres["items"] != [T.VOLUME]:
        clause = T.target_clause(state, tres["items"][0])
        text, put = fill_target(text, clause, evaljson.sentences(ev))
        if put:
            note["target_filled"] = clause
    # 5차(066): 문장 표현 수업에서 '같은 꼴로 시작하는 문장을 더 써 보라'는 거꾸로 된 질문을 바꿔 쓰라는 질문으로
    if speak_as == "hunjang" and state.get("active_lesson") and \
            "문장 표현의 적절성" in ((T._lesson(state, state["active_lesson"]) or {}).get("items") or []):
        text, fixed = fix_same_start_question(text)
        if fixed:
            note["same_start_fixed"] = True
    return text, calls, note


def build_graph(rt, checkpointer=None):
    params = rt.params
    max_steps = params["모델"].get("최대_도구_걸음", 12)

    def agent(state: State):
        persona = state.get("persona", "hunjang")
        speak_as = persona if persona in ("hunjang", "expression") else "hunjang"
        st = dict(state, persona=speak_as)
        n = len(state["messages"])
        snap = {"phase": state.get("phase"), "active_lesson": state.get("active_lesson"), "plan": state.get("plan"),
                "done_lessons": state.get("done_lessons")}
        srv, why, srv_calls = clarify_reply(state, speak_as), "되물음", []
        if not srv:
            vr = volume_reply(state, speak_as)
            if vr:
                (srv, srv_calls), why = vr, "분량답"
        if srv:   # B5 되묻기·Q6 분량 답에는 모델을 부르지 않고 서버가 말한다
            shown, _ = fix_josa(srv)
            msg = {"id": f"m_{n + 1:04d}", "role": "assistant", "speaker": speak_as, "content": shown, "tool_calls": srv_calls,
                   "ts": now(), "_snap": snap, "server_said": why}
            return {"messages": [msg], "steps": state.get("steps", 0) + 1, "persona": speak_as,
                    "trace": [{"kind": "server", "persona": speak_as, "why": why, "tool_calls": [c["name"] for c in srv_calls]}]}
        tools = tool_specs(speak_as)
        out = chat_fresh(rt.llm, model_messages(st, params), tools, state, speak_as)
        text = (out.get("content") or "").strip()
        if any(m["role"] == "assistant" and said(m) == text for m in state["messages"]):
            text = ""   # 앞서 한 말을 되풀이하면(작은 모델에서 잦음) 말풍선을 다시 내보내지 않는다
        text, calls, rule = apply_rules(state, speak_as, text, list(out.get("tool_calls") or []))
        shown, dropped = fill(text, state.get("spell_last")) if speak_as == "expression" else (text, [])
        vol_fixed = []
        if speak_as == "hunjang":
            shown, vol_fixed = fill_volume(shown, turn_volume(state["messages"]))
        shown, quote_fixed = fill_quotes(shown, evaljson.sentences(state.get("eval_json") or {}), student_said(state))
        shown, josa_fixed = fix_josa(shown)
        lesson = T._lesson(state, state.get("active_lesson")) if state.get("active_lesson") else None
        shown, varied = vary(shown, [m.get("content") or "" for m in state["messages"] if m["role"] == "assistant"],
                             seed=zlib.crc32(evaljson.essay_text(state.get("eval_json") or {}).encode()),   # 글마다 다르게, 다시 돌려도 같게
                             topic_lesson=bool(lesson and lesson["items"] == ["프롬프트 독해력"]))
        shown, inner = drop_inner_dupes(shown)
        msg = {"id": f"m_{n + 1:04d}", "role": "assistant", "speaker": speak_as, "content": shown,
               "tool_calls": calls, "ts": now(), "_snap": snap}
        msg.update(rule)
        if inner:
            msg["inner_dupes"] = inner
        if josa_fixed:
            msg["josa_fixed"] = josa_fixed
        if varied:
            msg["varied"] = varied
        if shown != text:
            msg["raw"] = text           # 모델에는 자기가 쓴 자리표시 꼴을 돌려준다(학습 데이터도 이 꼴)
        if dropped:
            msg["fill_dropped"] = dropped
        if vol_fixed:
            msg["volume_fixed"] = vol_fixed   # 분량 숫자를 서버가 바로잡은 기록
        if quote_fixed:
            msg["quote_filled"] = quote_fixed   # 줄여 따온 학생 문장을 서버가 문장 전체로 채운 기록
        tr = {"kind": "llm", "persona": speak_as, "latency_ms": rt.llm.last_latency_ms,
              "tool_calls": [c["name"] for c in msg["tool_calls"]], "fill_dropped": len(dropped), "volume_fixed": len(vol_fixed),
              "resampled": out["resampled"], "flaw": out["flaw"], "rule": sorted(k for k in rule if k != "model_said")}
        return {"messages": [msg], "steps": state.get("steps", 0) + 1, "persona": speak_as, "trace": [tr]}

    def tools(state: State):
        last = state["messages"][-1]
        cur = dict(state)
        new_msgs, traces, yielded = [], [], False
        n = len(state["messages"])
        updates = {}
        for c in last.get("tool_calls") or []:
            res, upd, y = run_tool(c["name"], c.get("arguments") or {}, cur, rt)
            cur.update(upd)
            updates.update(upd)
            yielded = yielded or y
            if isinstance(res, dict) and name_ok(c["name"]):
                res = dict(res, next=next_hint(cur))
            n += 1
            new_msgs.append({"id": f"m_{n:04d}", "role": "tool", "name": c["name"], "tool_call_id": c["id"],
                             "content": json.dumps(res, ensure_ascii=False, default=str), "ts": now()})
            traces.append({"kind": "tool", "name": c["name"], "args": c.get("arguments"), "persona": state.get("persona"),
                           "error": res.get("error") if isinstance(res, dict) else None})
            if y:
                break
        return dict(updates, messages=new_msgs, trace=traces, yielded=yielded)

    def name_ok(name):
        return name not in ("spellcheck", "dict_lookup")   # 검사 도구 결과에는 '다음 할 일'을 붙이지 않는다

    def after_agent(state: State):
        last = state["messages"][-1]
        if not last.get("tool_calls") or state.get("steps", 0) >= max_steps:
            return END
        # 같은 도구를 같은 인자로 이번 턴에 3번째 부르면(모델이 맴돔) 턴을 끝낸다
        turn = []
        for m in reversed(state["messages"]):
            if m["role"] == "user":
                break
            if m["role"] == "assistant":
                turn += [json.dumps([c["name"], c.get("arguments")], ensure_ascii=False, sort_keys=True) for c in m.get("tool_calls") or []]
        if any(turn.count(x) >= 3 for x in set(turn)):
            return END
        return "tools"

    def after_tools(state: State):
        if state.get("yielded"):
            return END
        return "agent"

    g = StateGraph(State)
    g.add_node("agent", agent)
    g.add_node("tools", tools)
    g.add_edge(START, "agent")
    g.add_conditional_edges("agent", after_agent, ["tools", END])
    g.add_conditional_edges("tools", after_tools, ["agent", END])
    return g.compile(checkpointer=checkpointer or InMemorySaver())
