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
from .fill import fill, fill_quotes, fill_target, fill_volume, fix_josa, is_stock, vary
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
    while k < 2 and why:
        k += 1
        out = llm.chat(messages, tools, persona=persona, history=state["messages"],
                       gen={"seed": llm.seed + k, "temperature": max(llm.temperature, 0.7)})
        why = flaw((out.get("content") or "").strip(), state)
    if why == "영어":   # 끝내 섞이면 그 낱말만 지운다(학생에게 영어를 보이지 않는다)
        bad = foreign(out["content"], seen_text(state))
        out = dict(out, content=re.sub(r" {2,}", " ", re.sub("|".join(map(re.escape, bad)), "", out["content"])))
    if why == "반복문장":   # 끝내 같은 문장을 되풀이하면 그 문장만 뺀다(남는 말이 있을 때)
        rep = set(repeated_sentences(out["content"], state["messages"]))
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
        # B1: 고쳐 쓰지 못한 채 끝나면 바른 꼴을 꼭 보여 주고 끝낸다
        sp = state.get("spell_last") or {}
        errs = sp.get("essay_errors") or sp.get("all_errors") or []
        if errs and not T.lesson_facts(state, active).get("rewrote", True) and "→" not in text:
            e = errs[0]
            if e.get("revised") and e["revised"] not in text:
                text = f"{text.rstrip()} 바른 꼴은 「{e['origin']}」→「{e['revised']}」이오.".strip()
                note["right_form_added"] = True
    if speak_as != "hunjang":
        return text, calls, note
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
    if (any(x["name"] in LESSON_START_TOOLS for x in calls) and not state.get("done_lessons") and T.off_topic(ev)
            and not any(m.get("offtopic_noted") for m in msgs)):
        topic = T.topic_brief(ev)
        text = (f"먼저 하나 짚고 가세. 논제는 '{topic}' 하고 물었는데, 자네 글은 그 물음에 답하지 않고 다른 이야기를 했네. "
                f"오늘 공부 내내 이 점을 함께 떠올려 보세. " + text).strip()
        note["offtopic_noted"] = True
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
        if ((d.get("student_turns", 0) == 0 and d.get("teacher") in ("hunjang", "expression")) or no_rewrite) and FALSE_PRAISE.search(text):
            items = "', '".join(d["items"])
            said = (f"앞의 '{items}' 공부는 고쳐 쓰기까지 가지 못했구먼. 표현 스승이 보여 준 바른 꼴을 꼭 다시 보게. " if no_rewrite
                    else f"앞의 '{items}' 공부를 마쳤네. ")
            text = FALSE_PRAISE.sub(said, text, count=1).strip()
            note["false_praise_fixed"] = True
    # Q6: 분량 훈수 첫마디에 질문이 없으면 붙인다(학생 답을 듣고 끝낸다)
    if tname == "teach_content" and "error" not in tres and tres.get("items") == [T.VOLUME] and "?" not in text:
        text = f"{text.rstrip()} {T.volume_question(tres.get('글자수'), tres.get('제시분량'))}".strip()
        note["volume_question_added"] = True
    # Q3: 내용 수업 첫 질문에 짚을 학생 문장이 없으면 넣는다
    if tname == "teach_content" and "error" not in tres and tres.get("items") and tres["items"] != [T.VOLUME]:
        clause = T.target_clause(state, tres["items"][0])
        text, put = fill_target(text, clause, evaljson.sentences(ev))
        if put:
            note["target_filled"] = clause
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
        msg = {"id": f"m_{n + 1:04d}", "role": "assistant", "speaker": speak_as, "content": shown,
               "tool_calls": calls, "ts": now(), "_snap": snap}
        msg.update(rule)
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
