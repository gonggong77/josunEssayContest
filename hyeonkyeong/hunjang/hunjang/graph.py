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

from . import config, evaljson, rubric
from .fill import fill, fill_quotes, fill_volume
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


def flaw(text, state):
    """다시 뽑아야 할 말이면 까닭을, 아니면 None."""
    msgs = state["messages"]
    if repeats(text, msgs):
        return "반복"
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
    return dict(out, resampled=k, flaw=why)


def build_graph(rt, checkpointer=None):
    params = rt.params
    max_steps = params["모델"].get("최대_도구_걸음", 12)

    def agent(state: State):
        persona = state.get("persona", "hunjang")
        speak_as = persona if persona in ("hunjang", "expression") else "hunjang"
        st = dict(state, persona=speak_as)
        tools = tool_specs(speak_as)
        out = chat_fresh(rt.llm, model_messages(st, params), tools, state, speak_as)
        n = len(state["messages"])
        text = (out.get("content") or "").strip()
        if any(m["role"] == "assistant" and said(m) == text for m in state["messages"]):
            text = ""   # 앞서 한 말을 되풀이하면(작은 모델에서 잦음) 말풍선을 다시 내보내지 않는다
        shown, dropped = fill(text, state.get("spell_last")) if speak_as == "expression" else (text, [])
        vol_fixed = []
        if speak_as == "hunjang":
            shown, vol_fixed = fill_volume(shown, turn_volume(state["messages"]))
        shown, quote_fixed = fill_quotes(shown, evaljson.sentences(state.get("eval_json") or {}))
        msg = {"id": f"m_{n + 1:04d}", "role": "assistant", "speaker": speak_as, "content": shown,
               "tool_calls": out.get("tool_calls") or [], "ts": now(),
               "_snap": {"phase": state.get("phase"), "active_lesson": state.get("active_lesson"), "plan": state.get("plan"),
                         "done_lessons": state.get("done_lessons")}}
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
              "resampled": out["resampled"], "flaw": out["flaw"]}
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
