"""훈장님 에이전트의 도구. 모델이 스스로 골라 부른다(LangGraph tools 노드에서 실행).

handler(args, state, rt) -> (결과 dict, 상태 갱신 dict, 앱으로 넘길지 bool)
  결과는 모델에게 tool 메시지(JSON)로 돌아간다. error 가 있으면 모델이 읽고 다시 고른다.
  상태 갱신은 그래프 상태(persona, phase, plan, ui …)에 덮어쓴다.
  '앱으로 넘김'이 참이면 이번 턴을 끝내고 앱 화면(구성 스승 도식 수업)으로 넘어간다.
"""
import json
import logging
import re
from difflib import SequenceMatcher

from . import diagram_key, evaljson, korean_tools, rubric
from . import diagram_templates as dt
from . import structure_teacher as st_teacher

log = logging.getLogger("hunjang")

# 스승(페르소나)별로 쓸 수 있는 도구
PERSONA_TOOLS = {
    "hunjang": ["diagnose", "announce_plan", "ask_student_choice", "call_expression_teacher", "make_diagram_answer_key",
                "call_structure_teacher", "call_manuscript_teacher", "teach_content", "complete_lesson",
                "recommend_revision", "report_reevaluation", "end_class"],
    "expression": ["spellcheck", "dict_lookup", "complete_lesson"],
}

SPECS = {
    "diagnose": ("평가 JSON을 읽어 수업 계획을 받는다. mode: required(1점 이하 항목 수업) | choice(학생이 고를 항목 candidates) | perfect(모두 최상). "
                 "학생이 항목을 고른 뒤에는 selected_items 를 넣어 다시 부른다.",
                 {"selected_items": {"type": "array", "items": {"type": "string"}, "description": "학생이 고른 항목 이름들(고른 뒤에만)"}}, []),
    "announce_plan": ("diagnose 의 mode가 required일 때, 부족한 항목과 수업 순서를 학생에게 말한 뒤 부른다. 학생 화면에 [네] 버튼이 뜨고, 학생이 답해야 첫 수업을 시작할 수 있다.", {}, []),
    "ask_student_choice": ("diagnose 의 mode가 choice일 때, 학생 화면에 고를 항목(candidates)을 칩으로 띄운다.", {}, []),
    "call_expression_teacher": ("표현 스승에게 수업을 맡긴다(teacher=expression 인 수업). 이 뒤로는 표현 스승이 말한다.",
                                {"lesson_id": {"type": "string"}}, ["lesson_id"]),
    "make_diagram_answer_key": ("학생 글을 6유형(요약·설명/비교·대조/원인·영향/비판·반박/문제 해결/주장·논증) 중 하나로 판정하고, "
                                "그 유형 템플릿의 칸에 글을 배치한 도식 정답지를 만든다(Claude). call_structure_teacher 전에 부른다.", {}, []),
    "call_structure_teacher": ("구성 스승(이이 선생)에게 도식 수업을 맡긴다(teacher=structure 인 수업). 도식 정답지가 먼저 있어야 한다. 수업은 앱 화면에서 진행된다.",
                               {"lesson_id": {"type": "string"}}, ["lesson_id"]),
    "call_manuscript_teacher": ("원고지 스승에게 수업을 맡긴다(teacher=manuscript 인 수업).", {"lesson_id": {"type": "string"}}, ["lesson_id"]),
    "teach_content": ("훈장님이 직접 가르칠 수업(teacher=hunjang)의 재료(평가 근거, 루브릭 기준)를 받는다. 받은 뒤 학생에게 설명하고 질문한다.",
                      {"lesson_id": {"type": "string"}}, ["lesson_id"]),
    "complete_lesson": ("지금 수업을 끝낸다. 표현 스승이 부르면 훈장님께 돌아간다.",
                        {"lesson_id": {"type": "string"}, "summary": {"type": "string", "description": "학생이 어려워한 점과 해낸 것 한 줄. 다음 스승이 본다"}}, ["lesson_id"]),
    "recommend_revision": ("모든 수업이 끝난 뒤 학생에게 글 고치기를 권하는 화면(글 고치기 / 서당 나가기)을 띄운다.", {}, []),
    "report_reevaluation": ("학생이 고친 글의 재평가 결과를 처음 평가와 견주어 받는다. 이것으로 서당 수업이 끝난다.", {}, []),
    "end_class": ("서당 수업을 마친다(학생이 나가겠다고 할 때, 또는 모든 항목이 최상일 때).",
                  {"reason": {"type": "string"}}, []),
    "spellcheck": ("학생 글의 맞춤법·띄어쓰기·문법을 검사한다(바른 AI). 글은 서버가 원문 그대로 넣으니 옮겨 적지 않는다. "
                   "target: essay(서당에 낸 글 전체) | answer(학생이 방금 고쳐 쓴 문장). errors[{번호, origin, revised, 이유, 규정}]. "
                   "학생에게 보일 때는 [오류번호]로 쓴다.",
                   {"target": {"type": "string", "enum": ["essay", "answer"]}}, ["target"]),
    "dict_lookup": ("국어사전(국립국어원 한국어기초사전)에서 낱말의 뜻풀이를 찾는다.",
                    {"word": {"type": "string"}}, ["word"]),
}


def tool_specs(persona):
    out = []
    for name in PERSONA_TOOLS.get(persona, []):
        desc, props, req = SPECS[name]
        out.append({"type": "function", "function": {"name": name, "description": desc,
                                                      "parameters": {"type": "object", "properties": props, "required": req}}})
    return out


VOLUME = "분량의 적절성"


# ---------------- 도우미 ----------------
def _plan_lessons(state):
    plan = state.get("plan") or {}
    return plan.get("lessons") or []


def _lesson(state, lesson_id):
    for l in _plan_lessons(state):
        if l["lesson_id"] == lesson_id:
            return l
    return None


def _set_status(state, lesson_id, status):
    plan = json.loads(json.dumps(state.get("plan") or {}))
    for l in plan.get("lessons", []):
        if l["lesson_id"] == lesson_id:
            l["status"] = status
    return plan


def _err(msg, **kw):
    return {"error": msg, **kw}, {}, False


def _remaining(plan):
    return [l["lesson_id"] for l in (plan or {}).get("lessons", []) if l.get("status") != "done"]


def _check_lesson(state, lesson_id, teacher, fallback_ok=False):
    plan = state.get("plan") or {}
    if plan.get("mode") == "required" and not plan.get("announced"):
        return None, "수업 계획을 먼저 학생에게 알리고 announce_plan 을 부른다."
    if state.get("phase") == "ready":
        return None, "학생이 아직 수업 시작에 답하지 않았다. 학생의 대답을 기다린다."
    l = _lesson(state, lesson_id)
    if l is None:
        ids = [x["lesson_id"] for x in _plan_lessons(state)]
        return None, f"수업 {lesson_id!r} 이(가) 없다. 수업 계획의 lesson_id: {ids}. 계획이 없으면 diagnose 를 먼저 부른다."
    if l.get("status") == "done":
        return None, f"수업 {lesson_id} 은(는) 이미 끝났다. 남은 수업: {_remaining(state.get('plan'))}"
    if state.get("active_lesson") and state["active_lesson"] != lesson_id:
        return None, f"수업 {state['active_lesson']} 이(가) 아직 진행 중이다. complete_lesson 으로 먼저 끝낸다."
    if l["teacher"] != teacher and not fallback_ok:
        return None, f"수업 {lesson_id}({', '.join(l['items'])}) 은(는) {rubric.TEACHER_NAME[l['teacher']]} 몫이다."
    return l, None


# ---------------- 도구 ----------------
def t_diagnose(args, state, rt):
    ev = state["eval_json"]
    sel = args.get("selected_items")
    plan_now = state.get("plan")
    filled = False
    if sel is None and plan_now and plan_now.get("needs_choice"):
        picked = _picked(state)
        if picked is not None:   # 모델이 학생이 고른 항목을 옮겨 적지 않았다 → 서버가 [선택] 그대로 넣는다
            sel, filled = picked, True
    if plan_now and not plan_now.get("needs_choice") and sel is None:
        return {"plan": _public_plan(plan_now), "note": "이미 받은 계획이다"}, {}, False
    try:
        d = rubric.diagnose(ev, rt.params, selected_items=sel)
    except ValueError as e:
        return _err(str(e))
    for l in d["lessons"]:
        l["status"] = "pending"
    upd = {"plan": d}
    if sel is not None:
        upd["phase"] = "lesson"
        upd["ui"] = {"mode": "chat"}
    res = {"plan": _public_plan(d), "한줄평": evaljson.one_liners(ev)}
    if filled:
        res["selected_items_filled"] = sel   # 서버가 채웠다는 표시(골든·학습 데이터 확인용)
    return res, upd, False


def _public_plan(d):
    keep = ("item", "area", "score", "label")
    return {"mode": d["mode"], "needs_choice": d.get("needs_choice", False),
            "targets": [{k: t[k] for k in keep} for t in d.get("targets", [])],
            "candidates": [{k: t[k] for k in keep} for t in d.get("candidates", [])],
            "lessons": [{"lesson_id": l["lesson_id"], "teacher": l["teacher"], "items": l["items"], "status": l.get("status", "pending")}
                        for l in d.get("lessons", [])]}


def t_announce_plan(args, state, rt):
    plan = state.get("plan")
    if not plan or plan.get("mode") != "required":
        return _err("announce_plan 은 diagnose 의 mode가 required일 때만 부른다.")
    if plan.get("announced"):
        return _err("이미 알렸다.")
    plan = dict(plan, announced=True)
    lessons = [{"lesson_id": l["lesson_id"], "teacher_name": rubric.TEACHER_NAME[l["teacher"]], "items": l["items"]} for l in plan["lessons"]]
    return ({"shown": True, "note": "학생이 답하면 첫 수업을 시작한다."},
            {"plan": plan, "phase": "ready", "ui": {"mode": "confirm_start", "confirm_label": "네, 배우겠습니다", "lessons": lessons}}, True)


def t_ask_student_choice(args, state, rt):
    plan = state.get("plan")
    if not plan or plan.get("mode") != "choice" or not plan.get("needs_choice"):
        return _err("지금은 학생이 항목을 고를 때가 아니다(diagnose 의 mode가 choice이고 아직 고르지 않았을 때만).")
    if _picked(state) is not None:
        return _err("학생이 이미 [선택]으로 골랐다. 다시 묻지 말고 diagnose 를 불러 수업 계획을 세운다.")
    cands = [{k: c[k] for k in ("item", "area", "score", "label")} for c in plan["candidates"]]
    return ({"shown": [c["item"] for c in cands], "note": "학생이 고르면 [선택] 메시지가 온다"},
            {"phase": "choosing", "ui": {"mode": "choose_items", "candidates": cands}}, True)


def t_call_expression_teacher(args, state, rt):
    l, e = _check_lesson(state, args.get("lesson_id"), "expression")
    if e:
        return _err(e)
    ev = state["eval_json"]
    return ({"lesson_id": l["lesson_id"], "items": l["items"], "teacher": "표현 스승",
             "material": [evaljson.item_brief(ev, it) for it in l["items"]],
             "essay": evaljson.essay_text(ev),
             "note": "이제부터 표현 스승이 학생에게 직접 말한다."},
            {"persona": "expression", "active_lesson": l["lesson_id"], "plan": _set_status(state, l["lesson_id"], "active")}, False)


def t_make_diagram_answer_key(args, state, rt):
    if state.get("answer_key"):
        return {"ok": True, "note": "이미 만든 정답지가 있다", "type_label": state["answer_key"]["type_label"]}, {}, False
    ev = state["eval_json"]
    topic, sents = evaljson.topic_text(ev), evaljson.sentences(ev)
    fail = {"answer_key": None, "answer_key_failed": True}
    who = f"{state.get('session_id')} {state.get('submission_id')}"
    # 12/15 N9: 실패 까닭이 세션 상태(메모리)에만 있어 서버 로그로는 볼 수 없었다. 까닭을 로그에 남긴다
    try:
        key, meta = rt.make_answer_key(topic, sents)
    except diagram_key.DiagramKeyGenError as e:
        log.warning("도식 정답지 실패(규칙 위반) %s: %s; 문제=%s; 시도=%s", who, e, e.problems[:5], (e.meta or {}).get("tries"))
        return ({"ok": False, "error": f"도식 정답지를 만들지 못했다: {e}", "problems": e.problems[:5]},
                dict(fail, answer_key_meta=_key_meta(e.meta)), False)
    except Exception as e:  # noqa: BLE001 (네트워크 등)
        log.warning("도식 정답지 실패(호출 오류) %s: %s: %s", who, type(e).__name__, e)
        return {"ok": False, "error": f"도식 정답지 생성 실패: {type(e).__name__}: {e}"}, fail, False
    if key["type"] == dt.UNDECIDABLE:
        log.warning("도식 정답지 실패(판정 불가) %s: %s; 시도=%s", who, key.get("type_reason"), meta.get("tries"))
        return ({"ok": False, "error": "글의 짜임을 6유형 어디에도 놓을 수 없다(판정 불가)", "reason": key["type_reason"]},
                dict(fail, answer_key_meta=_key_meta(meta)), False)
    roles = {}
    for n in key["nodes"]:
        roles[n["role_label"]] = roles.get(n["role_label"], 0) + 1
    return ({"ok": True, "type": key["type"], "type_label": key["type_label"], "type_reason": key["type_reason"],
             "slots": roles, "missing": [n["role_label"] for n in key["nodes"] if n["missing"]], "tries": meta.get("tries")},
            {"answer_key": key, "answer_key_meta": _key_meta(meta)}, False)


def _key_meta(meta):
    return {k: meta.get(k) for k in ("backend", "model", "prompt_version", "tries", "notes", "latency_ms", "calls") if k in (meta or {})}


def t_call_structure_teacher(args, state, rt):
    l, e = _check_lesson(state, args.get("lesson_id"), "structure")
    if e:
        return _err(e)
    key = state.get("answer_key")
    if not key:
        return _err("도식 정답지가 없다. make_diagram_answer_key 를 먼저 부른다.")
    try:
        sess = st_teacher.start_lesson(key, seed=rt.params["모델"]["생성"].get("seed"))
    except dt.AnswerKeyError as ex:
        return {"ok": False, "error": f"구성 스승이 정답지를 받지 않았다: {ex}"}, {"answer_key": None, "answer_key_failed": True}, False
    gid = f"g_{len(rt.lessons) + 1:08d}"   # 차례 번호(학습 데이터를 다시 만들어도 같게)
    rt.lessons[gid] = {"session": sess, "session_id": state["session_id"], "lesson_id": l["lesson_id"], "ended": False}
    return ({"started": True, "structure_lesson_id": gid, "type_label": key["type_label"],
             "note": "학생이 앱에서 도식 수업을 한다. 끝나면 [알림]이 온다."},
            {"persona": "structure", "phase": "structure_lesson", "active_lesson": l["lesson_id"],
             "plan": _set_status(state, l["lesson_id"], "active"), "structure_result": None,
             "ui": {"mode": "structure_lesson", "lesson_id": gid, "view": sess.view()}}, True)


def t_call_manuscript_teacher(args, state, rt):
    l, e = _check_lesson(state, args.get("lesson_id"), "manuscript")
    if e:
        return _err(e)
    # 원고지 스승은 팀원이 구현 중이다. 연결되면 여기서 수업을 시작하고 call_structure_teacher 처럼 앱으로 넘긴다.
    return {"available": False, "message": "원고지 스승은 아직 준비 중이다. teach_content 로 훈장님이 직접 가르친다."}, {"manuscript_unavailable": True}, False


def t_teach_content(args, state, rt):
    lid = args.get("lesson_id")
    l0 = _lesson(state, lid)
    fallback = bool(l0 and ((l0["teacher"] == "structure" and state.get("answer_key_failed"))
                            or (l0["teacher"] == "manuscript" and state.get("manuscript_unavailable"))))
    l, e = _check_lesson(state, lid, "hunjang", fallback_ok=fallback)
    if e:
        return _err(e)
    ev = state["eval_json"]
    mats = []
    for it in l["items"]:
        b = evaljson.item_brief(ev, it)
        b["기준"] = rubric.RUBRIC_TEXT.get(it)
        b["한줄평"] = evaljson.one_liners(ev).get(rubric.AREA_OF.get(it, ""), "")
        mats.append(b)
    if l["items"] == [VOLUME]:   # 분량은 수업하지 않고 짧게 훈수만 한다
        m = mats[0]
        n, goal = m.get("글자수"), m.get("제시분량")
        how = "짧았다" if n and goal and n < goal else "길었다" if n and goal else "맞지 않았다"
        return ({"lesson_id": l["lesson_id"], "items": l["items"], "글자수": n, "제시분량": goal, "판단": f"제시 분량보다 {how}",
                 "질문": volume_question(n, goal)},
                {"active_lesson": l["lesson_id"], "plan": _set_status(state, l["lesson_id"], "active")}, False)
    res = {"lesson_id": l["lesson_id"], "items": l["items"], "material": mats, "fallback": fallback,
           "sentences": [{"i": i, "text": t} for i, t in evaljson.sentences(ev)][:40]}
    tgt = lesson_target(ev, l["items"][0])
    if tgt:   # 질문할 때 꼭 인용할 학생 문장(Q3). 모델이 빠뜨리면 서버가 넣는다(graph.py)
        res["짚을_문장"] = {"i": tgt["i"], "text": tgt["text"]}
    return res, {"active_lesson": l["lesson_id"], "plan": _set_status(state, l["lesson_id"], "active")}, False


def t_complete_lesson(args, state, rt):
    lid = args.get("lesson_id")
    if not state.get("active_lesson"):
        return _err(f"진행 중인 수업이 없다. 남은 수업: {_remaining(state.get('plan'))}")
    if lid != state["active_lesson"]:
        return _err(f"지금 진행 중인 수업은 {state['active_lesson']} 이다.")
    l = _lesson(state, lid)
    if l["teacher"] == "structure" and not state.get("answer_key_failed") and not state.get("structure_result"):
        return _err("구성 스승 수업이 아직 끝나지 않았다.")
    block = completion_block(state, lid)
    if block:   # 학생이 아직 고쳐 쓰지 않았거나(B1) 답하지 않았거나(Q6) 답이 엉뚱함(Q4): 끝내지 않고 다시 묻는다
        return _err(f"아직 수업을 끝낼 수 없다({block['reason']}). 끝내지 말고 학생에게 다시 묻는다: {block['say']}")
    plan = _set_status(state, lid, "done")
    done = list(state.get("done_lessons") or []) + [dict(lesson_facts(state, lid), lesson_id=lid, items=l["items"],
                                                         teacher=l["teacher"], summary=args.get("summary", ""))]
    rem = _remaining(plan)
    return ({"completed": lid, "remaining": rem, "all_done": not rem},
            {"plan": plan, "done_lessons": done, "active_lesson": None, "persona": "hunjang"}, False)


def lesson_begin(state, lid):
    """수업 lid 를 시작한 도구 결과의 위치(없으면 대화 끝)."""
    msgs = state.get("messages") or []
    starts = {"call_expression_teacher", "teach_content", "call_structure_teacher"}
    calls = {c["id"]: c for m in msgs if m["role"] == "assistant" for c in m.get("tool_calls") or []}
    return max((i for i, m in enumerate(msgs) if m["role"] == "tool" and m.get("name") in starts
                and (calls.get(m["tool_call_id"]) or {}).get("arguments", {}).get("lesson_id") == lid), default=len(msgs))


def lesson_answers(state, lid):
    """수업 lid 에서 학생이 직접 한 말(앱 알림·[선택] 빼고)."""
    msgs = state.get("messages") or []
    return [m["content"] for m in msgs[lesson_begin(state, lid):] if m["role"] == "user" and not m["content"].startswith("[")]


def lesson_facts(state, lid):
    """수업 메모에 서버가 덧붙이는 사실(모델이 틀릴 일 없게 서버가 센다): 학생이 답한 횟수, 표현 수업이면 남은 오류 수."""
    answers = lesson_answers(state, lid)
    facts = {"student_turns": len(answers)}
    l = _lesson(state, lid)
    if l and l["teacher"] == "expression":   # 고쳐 쓴 문장을 한 번이라도 냈나(B1: 못 했으면 '끝까지 붙들었다'고 하지 않는다)
        facts["rewrote"] = any(rewritten(a, state) and not is_unsure(a) and not is_clarify(a) for a in answers)
    last = state.get("spell_last")
    if last and last.get("lesson") == lid and last.get("target") == "answer":
        facts["left_errors"] = len(last.get("errors") or [])
    return facts


def memo_lines(state):
    """시스템 프롬프트의 [앞 수업 메모]: 다음 스승·훈장님이 앞 수업에서 알게 된 점을 이어 쓴다."""
    out = []
    for d in state.get("done_lessons") or []:
        who = {"expression": "표현 스승", "structure": "구성 스승", "manuscript": "원고지 스승"}.get(d.get("teacher"), "훈장님")
        fact = f"학생 답 {d.get('student_turns', 0)}번" + (f", 남은 오류 {d['left_errors']}개" if "left_errors" in d else "")
        out.append(f"- {d['lesson_id']} {who} '{'/'.join(d['items'])}': {d.get('summary') or '(메모 없음)'} ({fact})")
    return out


def t_recommend_revision(args, state, rt):
    plan = state.get("plan")
    if not plan:
        return _err("수업 계획이 없다. diagnose 를 먼저 부른다.")
    if plan.get("needs_choice"):
        return _err("학생이 아직 항목을 고르지 않았다. ask_student_choice 로 보여 주고, 고르면 diagnose(selected_items=...)를 부른다.")
    if state.get("active_lesson"):
        return _err(f"수업 {state['active_lesson']} 이(가) 진행 중이다.")
    rem = _remaining(plan)
    if rem:
        return _err(f"아직 남은 수업이 있다: {rem}")
    return ({"shown": True, "note": "학생 화면에 [글 고치기] [서당 나가기] 버튼이 떴다"},
            {"phase": "revision_offered", "ui": {"mode": "revision_offer", "essay_text": evaljson.essay_text(state["eval_json"])}}, True)


def t_report_reevaluation(args, state, rt):
    new = state.get("reeval_json")
    if not new:
        return _err("재평가 결과가 없다(학생이 고친 글을 내지 않았다).")
    before = {s["item"]: s for s in rubric.item_scores(state["eval_json"])}
    after = {s["item"]: s for s in rubric.item_scores(new)}
    rows = []
    for name in rubric.ITEM_NAMES:
        b, a = before.get(name, {}), after.get(name, {})
        rows.append({"item": name, "before": b.get("label"), "after": a.get("label"),
                     "change": (a.get("score") or 0) - (b.get("score") or 0) if b.get("measured") and a.get("measured") else None})
    taught = {it for d in state.get("done_lessons") or [] for it in d["items"]}
    return ({"items": rows, "taught_items": sorted(taught),
             "improved": [r["item"] for r in rows if (r["change"] or 0) > 0],
             "dropped": [r["item"] for r in rows if (r["change"] or 0) < 0],
             "note": "결과만 알려 주고 마친다. 수업을 다시 열지 않는다."},
            {"phase": "ended", "ui": {"mode": "reevaluated", "before": rubric.item_scores(state["eval_json"]),
                                      "after": rubric.item_scores(new), "new_submission_id": state.get("reeval_submission_id")}}, False)


def t_end_class(args, state, rt):
    if state.get("phase") == "ended":
        return _err("서당은 이미 끝났다.")
    return {"ended": True}, {"phase": "ended", "ui": {"mode": "ended"}, "persona": "hunjang"}, True


def rewritten(answer, state):
    """학생 말이 글 한 문장을 고쳐 쓴 것인가. '글쿤요'·'네' 같은 짧은 맞장구는 아니다(12자 넘는 말은 학습 때처럼 그대로 검사).
    짧아도 글의 어느 문장과 절반 넘게 겹치거나 고친 말을 품으면 고쳐 쓴 것으로 본다."""
    if len(answer.strip()) >= 12:
        return True
    essay = evaljson.essay_text(state["eval_json"])
    fixes = [e.get("revised", "") for e in (state.get("spell_last") or {}).get("errors") or []]
    return any(f and f in answer for f in fixes) or any(
        SequenceMatcher(None, answer, s).ratio() >= 0.5 for s in re.split(r"(?<=[.?!])\s+", essay))


def t_spellcheck(args, state, rt):
    # 모델이 글을 옮겨 적으면 OCR 원문이 바뀌므로(예: '본적이'→'본이') 저장된 원문을 서버가 직접 넣는다
    if args.get("target") == "answer":
        text = next((m["content"] for m in reversed(state.get("messages") or [])
                     if m["role"] == "user" and not m["content"].startswith("[")), "")
    else:
        text = evaljson.essay_text(state["eval_json"])
    if not text.strip() or (args.get("target") == "answer" and not rewritten(text, state)):
        return _err("검사할 글이 없다(학생이 아직 고쳐 쓰지 않았다)")
    r = korean_tools.spellcheck(text, rt.params["도구"].get("맞춤법", "auto"))
    found = merge_overlaps([x for x in (fix_api_error(e) for e in r.get("errors", [])) if x], text)   # C1: 바른 API가 자주 틀리는 꼴을 바로잡는다
    prev = state.get("spell_last") or {}
    essay_errs = (prev.get("all_errors") if prev.get("target") == "essay" else prev.get("essay_errors")) or []
    if args.get("target") == "answer":
        found += still_there(text, essay_errs, found)   # C2: 처음 짚은 오류가 고쳐 쓴 문장에 그대로 남았나
    every = [dict(e, 번호=i, 이유=noun_end(e.get("이유") or "")) for i, e in enumerate(found, 1)]
    errs = every[:12]   # 표현 스승은 [오류N]으로 번호만 쓴다(fill.py). 모델에는 12개까지만 보인다
    r = dict(r, errors=errs)
    if len(every) > 12:   # 골든 B 12/15 G11: 학생에게는 모두 보이니(fill.add_rest) 나머지 쌍도 결과에 남긴다(검사·기록용)
        r["나머지_오류"] = [{"origin": e["origin"], "revised": e["revised"]} for e in every[12:]]
    # all_errors: 스승이 몇 개만 짚어도 학생에게는 오류를 모두 보여 준다(fill.py add_rest)
    # essay_errors: 글 전체 검사 결과(고쳐 쓴 문장을 검사할 때 처음 짚은 오류가 남았는지 본다)
    return r, {"spell_last": {"text": text, "errors": errs, "all_errors": every, "target": args.get("target"),
                              "lesson": state.get("active_lesson"),
                              "essay_errors": every if args.get("target") != "answer" else essay_errs}}, False


# ---------- 바른 API 결과 바로잡기(C1)·고쳐 쓴 문장 재검사(C2) (2026-12-14 앱 시험) ----------
# 바른 API가 자주 틀리게 고치는 꼴. 틀린 말(origin)의 앞머리 → 바른 앞머리. '않된다고'를 '안된다고'로 고치지만
# 부정의 '안'은 띄어 써야 한다('안 된다고').
NEG_DOE = re.compile(r"^(?:않|안)\s*(되|돼|된|될|됩|됐|됬)")
NEG_DOE_WHY = "부정하는 말 '안'('아니'의 준말)은 뒤의 '되다'와 띄어 씀. '않'은 '아니하-'의 준말이라 이 자리에 쓰지 않음."


def merge_overlaps(errs, text):
    """12/15 3차: 「모른척」→「모른 척」과 「척 하는」→「척하는」처럼 같은 자리를 두 번 짚는 오류를 하나로 합친다
    (「모른척 하는」→「모른 척하는」). 겹친 부분이 앞 오류의 끝이자 뒤 오류의 시작이고, 합친 말이 글에 있을 때만."""
    out = []
    for e in errs:
        p = out[-1] if out else None
        if p and p.get("origin") and e.get("origin") and p.get("sentence") == e.get("sentence"):
            o1, o2, r1, r2 = p["origin"], e["origin"], p.get("revised") or "", e.get("revised") or ""
            ov = next((k for k in range(min(len(o1), len(o2)) - 1, 0, -1) if o1.endswith(o2[:k])), 0)
            if ov and o1 + o2[ov:] in text and r1.endswith(o1[-ov:]) and r2.startswith(o2[:ov].replace(" ", "")[:1]):
                out[-1] = dict(p, origin=o1 + o2[ov:], revised=r1[:-ov] + r2,
                               이유=f"{p.get('이유', '').rstrip()} {e.get('이유', '')}".strip(), 합침=[o1, o2])
                continue
        out.append(e)
    return out


END_HAPSYO = re.compile(r"([가-힣])니다(?=[.!]?(?:[\s(]|$))")


def noun_end(text):
    """골든 B 12/15 말투 섞임: 바른 API 까닭 풀이의 '띄어 씁니다/적습니다'(합쇼체)가 하오체 표현 스승 말에 그대로 섞여 보였다.
    문장 끝을 '띄어 씀/적음'처럼 명사형으로 바꾼다(앱 시험에서 API가 내던 다른 꼴과 같다)."""
    def put(m):
        ch = m.group(1)
        if ch == "습":   # 적습니다 → 적음 (앞 글자는 그대로, '습'만 '음')
            return "음"
        code = ord(ch) - 0xAC00
        if 0 <= code and code % 28 == 17:   # 씁·합·됩·입 → 씀·함·됨·임 (받침 ㅂ → ㅁ)
            return chr(0xAC00 + code - 1)
        return m.group(0)
    return END_HAPSYO.sub(put, text)


def fix_api_error(e):
    """바른 API 오류 하나. 예외 목록에 걸리면 고친 말(revised)과 까닭을 바로잡는다. 바로잡으니 원래 말과 같으면(오류가 아님) None."""
    o, rv = e.get("origin") or "", e.get("revised") or ""
    if NEG_DOE.search(o) and NEG_DOE.search(rv) and not rv.startswith("안 "):
        new = NEG_DOE.sub(lambda m: "안 " + m.group(1), rv)   # 바른 API가 함께 고친 곳('됬'→'됐')은 살린다
        if new == o:
            return None
        return dict(e, revised=new, 이유=NEG_DOE_WHY, api_revised=rv)
    return e


def _bare(s):
    return (s or "").strip().rstrip(".?!,")


def still_there(answer, essay_errs, found):
    """처음 글 검사에서 짚은 오류(틀린 말)가 고쳐 쓴 문장에 그대로 남았으면 그 오류를 다시 낸다(바른 API가 놓친 것만)."""
    have = {_bare(e.get("origin")) for e in found}
    out = []
    for e in essay_errs:
        o, rv = _bare(e.get("origin")), _bare(e.get("revised"))
        if len(o) < 2 or o in have or o not in answer:
            continue
        if rv and o in rv and rv in answer:   # 틀린 말이 고친 말 안에 든 꼴(고쳐 쓴 것)
            continue
        have.add(o)
        out.append(dict({k: v for k, v in e.items() if k != "번호"}, 재검사="처음 짚은 곳이 그대로 남음"))
    return out


# ---------- 수업을 끝내도 되는가 (2026-12-14 앱 시험 B1·Q3·Q4·Q6) ----------
UNSURE_RE = re.compile(r"모르|몰라|모름|글쎄|어렵|어려워|힌트|못 하겠|못하겠")
# 12/15 5차 N12: '…공부에 집중하기 어렵다.', '모르는 사람', '어려운 이웃'처럼 내용으로 쓴 말까지 '모름'으로 잡았다.
# 모름 꼴 말(모르겠·몰라요·잘 모르·어려워요 …)이 있거나, 모름 낱말이 든 짧은 답(평서문 '~다'가 아닌)일 때만 모름으로 본다.
UNSURE_FORM = re.compile(r"모르겠|몰라요|몰라\s*[.!?]?\s*$|모릅니다|모름|글쎄|잘 모르|힌트|못 하겠|못하겠|헷갈|어려워요|어려워서 ?(?:못|모르)|어렵네요|"
                         r"어려운데요?|어렵겠어요|^(?:너무|정말|좀|조금|많이)?\s*(?:어렵습니다|어려워|어렵다)\s*[.!?]?\s*$")


def is_unsure(answer):
    a = (answer or "").strip()
    if UNSURE_FORM.search(a):
        return True
    return bool(UNSURE_RE.search(a)) and len(a) <= 15 and not re.search(r"다[.!]?$", a)
CONNECTIVES = ("그래서", "그러나", "하지만", "그런데", "그리고", "또한", "따라서", "그러므로", "왜냐하면", "예를 들어", "예컨대",
               "게다가", "한편", "즉", "결국", "그러면", "그래야", "덕분에", "반면", "이처럼", "먼저", "다음으로", "마지막으로",
               "그 결과", "그렇지만", "더구나", "뿐만 아니라", "그 덕분에", "그 때문에", "이 때문에")
WEAK_VERDICTS = ("무관", "구체적 아님", "언급 없음", "약함")
TOPIC_STOP = {"처럼", "해도", "되는", "하는", "해야", "있는", "없는", "것을", "것이", "무엇", "어떻", "대한", "위해", "인가", "한가",
              "에서", "으로", "에게", "그리", "또한", "여러", "생각", "작성", "서술", "써라", "쓰시"}
CLARIFY_Q = re.compile(r"어떤|어느|무슨|무엇|뭐|뭘|몇\s*번")
CLARIFY_N = re.compile(r"문장|부분|곳|거|것|뜻|말|낱말|단어|이음말|글|예")
QUESTION = {
    "문장 표현의 적절성": "이 문장을 다른 짜임으로 바꿔 써 보겠나?",
    "구조의 일관성": "이 문장과 그 앞 문장 사이에 어떤 이음말을 넣으면 자연스럽겠나?",
    "설명의 구체성": "이 문장에 구체적인 예나 까닭을 하나 붙인다면 무엇을 들겠나?",
    "주제의 명료성": "자네 글의 주제를 한 문장으로 말해 보겠나?",
    "사고의 창의성": "이 문제를 남들과 다르게 본다면 어떻게 말해 보겠나?",
    "프롬프트 독해력": "논제가 물은 것에 자네 글은 답했는가? 빠뜨린 것은 무엇이라 보나?",
    "글 구조의 완결성": "글의 시작에서 논제에 대한 자네 입장을 한 문장으로 밝힌다면 어떻게 쓰겠나?",
    "문단 내 구조의 적절성": "이 문장이 문단의 중심 생각과 어떻게 이어지는지 말해 보겠나?",
}


def lesson_target(ev, item):
    """수업에서 짚을 학생 문장 {i, text, 이유}: 평가 근거 가운데 문장 번호가 있는 것(약함 판정 먼저). 없으면 None."""
    it = evaljson.item(ev, item) or {}
    sents = dict(evaljson.sentences(ev))
    gs = [g for g in it.get("근거") or [] if isinstance(g, dict) and isinstance(g.get("문장"), int) and g["문장"] in sents]
    weak = [g for g in gs if g.get("판정") in WEAK_VERDICTS or "약함" in str(g.get("판정", ""))]
    g = (weak or gs or [None])[0]
    if g is None:
        return None
    return {"i": g["문장"], "text": sents[g["문장"]].strip(), "이유": g.get("이유", ""), "near": {x["문장"] for x in gs}}


def topic_brief(ev, n=70):
    """논제에서 따올 한 문장: 물음 문장(여럿이면 마지막), 없으면 마지막 문장. 길면 낱말 경계에서 줄인다. 안쪽 따옴표는 뺀다."""
    t = re.sub(r"\s+", " ", re.sub(r"['‘’\"“”]", "", evaljson.topic_text(ev))).strip()
    sents = [x.strip() for x in re.split(r"(?<=[.?!])\s+", t) if x.strip()]
    pick = ([x for x in sents if x.endswith("?")] or sents or [""])[-1]
    if len(pick) > n:
        cut = pick.rfind(" ", 0, n)
        pick = pick[:cut if cut > 10 else n] + "…"
    return pick


def low_reading(ev):
    """프롬프트 독해력이 1점 이하인가(논제와 어긋났거나, 논제가 묻는 것을 덜 짚었거나)."""
    s = {x["item"]: x for x in rubric.item_scores(ev)}.get("프롬프트 독해력")
    return bool(s and s["measured"] and s["score"] <= 1)


def topic_verdict(ev):
    """평가기의 논제 관련 판정(측정조건.논제관련보정, eval 96a954e). 판정을 했으면 '해당'(논제와 어긋남) bool, 안 했으면 None."""
    info = ((ev or {}).get("측정조건") or {}).get("논제관련보정") or {}
    if info.get("판정") == "함" and isinstance(info.get("해당"), bool):
        return info["해당"]
    return None


def off_topic(ev):
    """논제와 어긋난 글인가. 12/15 6차 N13: 067은 논제에 답한 글(관련 '예' 확률 1.0, 해당 아님)인데 독해력 1점이라
    "다른 이야기를 했네"라 했다. 평가기가 관련 판정을 했으면 그 '해당'을 따르고, 판정이 없을 때만 독해력 1점 이하로 본다."""
    v = topic_verdict(ev)
    return v if v is not None else low_reading(ev)


def topic_keys(topic):
    return {w[:2] for w in re.findall(r"[가-힣]{2,}", topic or "")} - TOPIC_STOP


def on_topic(answer, topic):
    return bool(topic_keys(topic) & {w[:2] for w in re.findall(r"[가-힣]{2,}", answer)})


def is_clarify(text):
    """'어떤 문장이요?' 같은 되묻기(딴소리가 아니다)."""
    t = re.sub(r"[ㅋㅎㅠㅜ~\s]+$", "", (text or "").strip())
    if not t.endswith("?") or len(t) > 30:
        return False
    return bool(CLARIFY_Q.search(t) and CLARIFY_N.search(t)) or bool(re.fullmatch(r"(네|예|어디|어디요|어디에요|어디예요)\?+", t))


def volume_question(n, goal):
    if not isinstance(n, int) or not isinstance(goal, int):
        return "다음 글에서는 분량을 어떻게 맞추면 좋겠나?"
    return f"그럼 {goal}자에 맞추려면 몇 자쯤 더 써야 하겠나?" if n < goal else f"그럼 {goal}자에 맞추려면 몇 자쯤 줄여야 하겠나?"


def volume_turn(n, goal, answers):
    """분량 수업에서 학생 답을 받는 말(서버가 정한다, 목업도 같은 말). 반환 (말, 끝낼 때 메모 | None).
    맞게 셈하면 짚어 주고 끝내고, 아니면 셈을 도와 다시 묻는다. 세 번째 답에도 못 하면 정리해 주고 끝낸다."""
    ans = answers[-1]
    short = isinstance(n, int) and isinstance(goal, int) and n < goal
    gap = abs(goal - n) if isinstance(n, int) and isinstance(goal, int) else None
    if volume_answer_ok(ans, n, goal):
        memo = (f"분량이 {'모자란' if short else '넘친'} 만큼({gap}자)을 스스로 셈함" if len(answers) == 1
                else f"분량 셈을 어려워해 {len(answers)}번째 답에서 맞힘")
        return f"그렇지, '{_snip(ans)}'라 했으니 셈이 맞네. 다음 글에서는 {goal}자 안팎에 맞추어 쓰게나.", memo
    if len(answers) < 3:
        more = "모자라는가" if short else "넘치는가"
        return (f"음, 다시 셈해 보게. 자네 글은 {n}자이고 제시한 분량은 {goal}자일세. 몇 자가 {more}?" if len(answers) == 1 else
                f"{goal}자와 {n}자의 차이가 얼마인지 셈해 보게. 그만큼이 자네가 {'더 쓸' if short else '줄일'} 분량일세."), None
    return (f"괜찮네, 내가 셈해 주지. {gap}자쯤 {'더 써야' if short else '줄여야'} {goal}자에 맞네. 다음 글에서는 분량을 먼저 헤아리고 쓰게나.",
            "분량 셈을 어려워해 모자란 글자 수를 정리해 줌")


def _nums(text):
    return [int(x.replace(",", "")) for x in re.findall(r"\d{1,3}(?:,\d{3})+|\d+", text)]


def volume_answer_ok(answer, n, goal):
    """분량 질문에 답이 맞는 쪽인가: 모자란(넘친) 글자 수나 제시 분량에 가까운 수, 수가 없으면 '더 쓰다·줄이다' 같은 말."""
    if is_unsure(answer):
        return False
    if not isinstance(n, int) or not isinstance(goal, int):
        return True
    gap = abs(goal - n)
    nums = _nums(answer)
    if nums:
        return any(abs(x - gap) <= max(30, gap * 0.35) or abs(x - goal) <= goal * 0.1 for x in nums)
    return bool(re.search(r"더 (써|쓰|늘|채)|늘리|늘려|채우|채워|줄이|줄여|덜 ", answer))


def quoted_sentence_ids(answer, ev):
    """학생 답이 따옴표로 짚은 글 문장 번호들."""
    out = set()
    for q in re.findall(r"[\"'“‘「]([^\"'”’」]{2,})[\"'”’」]", answer):
        q = q.strip()
        out |= {i for i, t in evaljson.sentences(ev) if q in t}
    return out


def weak_answer(answer, item, state):
    """훈장님 직접 수업에서 학생 답이 수업을 끝낼 만큼 되지 않았으면 까닭, 아니면 None(Q4)."""
    ev = state["eval_json"]
    a = answer.strip()
    if is_clarify(a):
        return "되물음"
    if is_unsure(a) or len(a) < 5 or (len(a) < 8 and not re.search(r"다[.!]?$", a)):
        return "모름"   # 12/15 N2: '과학이 좋다'처럼 짧아도 평서문이면 답이다
    topic = evaljson.topic_text(ev)
    if shuffled_only(a, ev, item) or (item == "문장 표현의 적절성" and inverted(a)):
        return "어순만 바꿈"   # 12/15 2차 N8: 다른 항목에서도 짚은 문장을 뒤섞기만 한 답은 딴소리가 아니라 어순 문제
    if ADMIT_RE.search(a) and not any(ADMIT_RE.search(x) for x in lesson_answers_before(state)):
        return "잘못 인정"   # 12/15 Q4: 자기 글의 잘못을 말한 답은 칭찬 대신 받아 주고 고칠 방향을 묻는다(한 번만)
    if item == "주제의 명료성" and off_topic(ev) and not on_topic(a, topic):
        return "논제와 어긋남"
    if item == "프롬프트 독해력" and not (on_topic(a, topic) or "논제" in a or "물음" in a or "문제" in a):
        return "논제를 안 짚음"
    if item not in ("주제의 명료성", "프롬프트 독해력") and off_topic(ev) and "논제" in asked_before(state) and not on_topic(a, topic):
        return "논제와 어긋남"   # 12/15 N2: 논제를 물었는데 글에서 다룬 이야기만 되풀이
    if item == "구조의 일관성":
        if not any(c in a for c in CONNECTIVES):
            return "이음말 없음"
        tgt = lesson_target(ev, item)
        ids = quoted_sentence_ids(a, ev)
        if tgt and ids and not any(abs(i - j) <= 1 for i in ids for j in tgt["near"]):
            return "다른 문장"
    return None


ADMIT_RE = re.compile(r"(안|못)\s*(썼|적었|했|넣었|다뤘|밝혔)|빠뜨렸|빠졌|빼먹었|놓쳤|잘못\s*(썼|했|읽)")
WORDS = re.compile(r"[가-힣A-Za-z0-9]+")


END_PRED = re.compile(r"(다|요|까|네|지|죠|음|함|니|군|구나|라)[.!?]?$")


def inverted(answer):
    """12/15 2차 Q4: 풀이말을 맨 앞에 두고 풀이말로 끝나지 않는 도치문('신기했다 로봇이 식판을 나르는 모습이')."""
    w = WORDS.findall(answer)
    return len(w) >= 3 and w[0].endswith("다") and len(w[0]) >= 2 and not END_PRED.search(answer.strip())


def shuffled_only(answer, ev, item):
    """12/15 Q4: 짚은 문장의 낱말을 거의 그대로 두고 차례만 바꿨고, 풀이말로 끝나지도 않는 답('동물원은 지킨다 멸종 위기 동물을')."""
    tgt = lesson_target(ev, item)
    if not tgt:
        return False
    a, t = WORDS.findall(answer), WORDS.findall(tgt["text"])
    if not a or not t or a == t:
        return False
    same = sum(min(a.count(w), t.count(w)) for w in set(t)) / len(t)
    return same >= 0.8 and len(a) <= len(t) + 1 and not re.search(r"다[.!]?$", answer.strip())


def lesson_answers_before(state):
    """이 수업에서 마지막 답 앞의 학생 답들."""
    lid = state.get("active_lesson")
    return lesson_answers(state, lid)[:-1] if lid else []


def asked_before(state):
    """마지막 학생 말 바로 앞에 훈장님(스승)이 한 말."""
    msgs = state.get("messages") or []
    last_user = max((i for i, m in enumerate(msgs) if m["role"] == "user"), default=None)
    if last_user is None:
        return ""
    return next((m.get("content") or "" for m in reversed(msgs[:last_user]) if m["role"] == "assistant" and (m.get("content") or "").strip()), "")


def _josa(word, with_final, without_final):
    """word 끝 글자 받침에 맞는 조사."""
    ch = next((c for c in reversed(word) if "가" <= c <= "힣"), "")
    if not ch:
        return without_final
    return with_final if (ord(ch) - 0xAC00) % 28 else without_final


def target_clause(state, item):
    """'자네 글의 N번째 문장 '…'을(를) 보게.' (짚을 문장이 없으면 논제나 빈 말)"""
    ev = state["eval_json"]
    tgt = lesson_target(ev, item)
    if tgt:
        t = tgt["text"].rstrip(".!?")
        return f"자네 글의 {tgt['i']}번째 문장 '{t}'{_josa(t, '을', '를')} 다시 보게."
    if item in ("프롬프트 독해력", "주제의 명료성", "사고의 창의성"):
        topic = topic_brief(ev)
        return f"논제는 '{topic}' 하고 물었네." if topic else ""
    return ""


def _snip(text, n=20):
    t = re.sub(r"\s+", " ", re.sub(r"[\"'“”‘’「」ㅋㅎㅠㅜ]+", "", text)).strip(" .!?~")
    if len(t) <= n:
        return t
    cut = t.rfind(" ", 0, n)
    return t[:cut if cut > 6 else n] + "…"


def _expr_sentence(state, lid):
    """표현 스승이 이 수업에서 고쳐 쓰라고 보인 문장(가장 최근)."""
    msgs = state.get("messages") or []
    for m in reversed(msgs[lesson_begin(state, lid):]):
        if m["role"] == "assistant" and m.get("speaker") == "expression":
            q = re.findall(r'"([^"]{4,})"', m.get("content") or "")
            if q:
                return q[-1]
    sp = state.get("spell_last") or {}
    errs = sp.get("essay_errors") or sp.get("all_errors") or []
    if errs:
        from .fill import sentence_around   # 순환 import 피함
        return sentence_around(evaljson.essay_text(state["eval_json"]), errs[0].get("origin", "")) or ""
    return ""


def completion_block(state, lid):
    """수업 lid 를 지금 끝내면 안 되면 {"reason", "say", "mode"}(say: 서버가 대신 할 말, mode: replace|append), 아니면 None.
    - 표현 수업: 학생이 고쳐 쓴 문장을 한 번도 내지 않았으면 끝내지 않는다(B1). 고칠 곳이 없었거나 세 번 넘게 답했으면 끝낼 수 있다.
    - 훈장님 분량 수업: 학생이 '몇 자 더'에 답하기 전에는 끝내지 않는다(Q6).
    - 훈장님 내용 수업: 답이 없거나, 모름·엉뚱한 답이면 한 번 더 좁혀 묻는다(Q4). 세 번 답한 뒤에는 끝낼 수 있다."""
    l = _lesson(state, lid)
    if not l:
        return None
    answers = lesson_answers(state, lid)
    ev = state["eval_json"]
    msgs = state.get("messages") or []
    # graph.py의 칭찬 막기(judged)와 같이 센다: 한쪽만 세면 두 길을 오가며 같은 말이 되풀이된다(12/15 골든 G08)
    nth = sum(1 for m in msgs[lesson_begin(state, lid):] if m["role"] == "assistant" and (m.get("complete_refused") or m.get("judged")))
    if l["teacher"] == "expression":
        sp = state.get("spell_last") or {}
        if sp.get("lesson") == lid and sp.get("target") == "essay" and not sp.get("all_errors"):
            return None   # 검사해 보니 고칠 곳이 없었다
        if len(answers) >= 3 or any(rewritten(a, state) and not is_unsure(a) and not is_clarify(a) for a in answers):
            return None
        sent = _expr_sentence(state, lid)
        say = expr_reask(sent, state, nth)
        return {"reason": "학생이 아직 고쳐 쓴 문장을 내지 않음", "say": say, "mode": "replace"}
    if l["teacher"] == "structure" and not state.get("answer_key_failed"):
        return None
    if l["teacher"] == "manuscript" and not state.get("manuscript_unavailable"):
        return None
    item = l["items"][0]
    if l["items"] == [VOLUME]:
        b = evaljson.item_brief(ev, VOLUME)
        n, goal = b.get("글자수"), b.get("제시분량")
        if not answers:
            return {"reason": "분량 질문에 학생이 아직 답하지 않음", "say": volume_question(n, goal), "mode": "append"}
        if len(answers) < 3 and not volume_answer_ok(answers[-1], n, goal):
            more = "모자라는가" if isinstance(n, int) and isinstance(goal, int) and n < goal else "넘치는가"
            say = (f"음, 다시 셈해 보게. 자네 글은 {n}자이고 제시한 분량은 {goal}자일세. 몇 자가 {more}?" if not nth else
                   f"{goal}자와 {n}자의 차이가 얼마인지 셈해 보게. 그만큼이 자네가 {'더 쓸' if more == '모자라는가' else '줄일'} 분량일세.")
            return {"reason": "분량 답이 맞지 않음", "say": say, "mode": "replace"}
        return None
    if not answers:
        clause = target_clause(state, item)
        return {"reason": "학생이 아직 답하지 않음", "say": " ".join(x for x in (clause, QUESTION.get(item, "자네 생각을 말해 보겠나?")) if x),
                "mode": "replace"}
    if len(answers) >= 3:
        return None
    why = weak_answer(answers[-1], item, state)
    if not why:
        return None
    return {"reason": f"학생 답이 약함({why})", "say": reask(why, answers[-1], item, state, nth), "mode": "replace"}


def expr_reask(sent, state, nth=0):
    """표현 스승이 고쳐 쓴 문장을 다시 달라고 하는 말. 두 번째부터는 말을 바꾼다(12/15 B1: 2·3번째가 글자까지 같았다)."""
    sp = state.get("spell_last") or {}
    errs = [e for e in (sp.get("essay_errors") or sp.get("all_errors") or []) if e.get("origin") and e.get("revised")]
    e = next((x for x in errs if sent and x["origin"] in sent), errs[0] if errs else None)
    tail = f": \"{sent}\"" if sent else "."
    if nth % 3 == 1 and e:
        return f"어렵게 생각할 것 없소. 「{e['origin']}」을 「{e['revised']}」로 바꾸기만 하면 되오. 문장을 통째로 옮겨 적으며 그 자리만 고쳐 보시구려{tail}"
    if nth % 3 == 2:
        return f"한 번만 더 해 보시오. 아래 문장을 그대로 따라 적되, 위에서 짚은 곳만 바르게 바꾸면 되오{tail}"
    return "아직 고쳐 쓴 문장을 받지 못했구려. 위에 보인 고친 말을 그대로 옮겨 넣어 이 문장을 직접 다시 써 보시구려" + tail


REASK_LEAD = ["", "그럼 다르게 물어보겠네. ", "하나만 더 좁혀 보세. "]


def reask(why, answer, item, state, nth=0):
    """약한 답에 한 번 더 좁혀 묻는 말(하게체). nth: 이 수업에서 몇 번째로 다시 묻는가(같은 말을 되풀이하지 않게)."""
    ev = state["eval_json"]
    s = _snip(answer)
    clause = target_clause(state, item)
    topic = topic_brief(ev)
    lead = REASK_LEAD[nth % len(REASK_LEAD)]
    if why == "논제와 어긋남":
        return (f"'{s}'라, 그건 자네 글이 실제로 다룬 이야기일세. 그런데 논제는 '{topic}' 하고 물었네. "
                "이 물음에 대한 자네 생각을 주제로 삼는다면 한 문장으로 어떻게 말하겠나?") if nth == 0 else (
                f"{lead}논제 '{topic}'에 자네는 찬성인가, 반대인가? 그 입장이 곧 글의 주제가 되네.")
    if why == "논제를 안 짚음":
        return (f"음, 논제부터 다시 읽어 보게. 논제는 '{topic}' 하고 물었네. 자네 글은 이 물음에 답했는가?") if nth == 0 else (
                f"{lead}논제가 물은 것과 자네 글이 실제로 다룬 것을 한 줄씩 견주어 말해 보겠나?")
    if why == "이음말 없음":
        return (f"'{s}'라, 한데 이음말이 빠졌구먼. {clause + ' ' if clause else ''}이 문장 앞에 '그래서', '하지만', '예를 들어' 가운데 무엇을 넣으면 어울리겠나?"
                if nth == 0 else f"{lead}앞 문장과 이 문장이 원인과 결과인가, 서로 반대인가? 그에 맞는 이음말 하나만 골라 보게.")
    if why == "다른 문장":
        return " ".join(x for x in (f"'{s}'라, 이음말을 넣어 본 것은 좋네. 다만 내가 짚은 곳은 다른 문장일세.", clause,
                                    QUESTION["구조의 일관성"]) if x)
    if why == "어순만 바꿈":
        head = f"'{s}'라, 낱말 차례만 바꾸면 우리말 문장이 어색해진다네. 우리말은 풀이말('~했다' 같은 말)을 끝에 두지."
        if item != "문장 표현의 적절성":   # 2차 N8: 다른 수업에서는 물은 것에 자기 말로 답하게 한다
            return f"{head} 이번에는 문장을 옮기지 말고, 내가 물은 것에 자네 말로 답해 보게. {QUESTION.get(item, '자네 생각을 말해 보겠나?')}" if nth == 0 else (
                   f"{lead}글의 문장을 그대로 쓰지 말고, 자네 생각을 '나는 ~라고 생각한다' 꼴로 한 문장 말해 보게.")
        return (f"{head} {clause + ' ' if clause else ''}이번에는 까닭('~해서')을 붙이거나 두 문장을 이어('~하고') 짜임을 바꿔 보겠나?") if nth == 0 else (
                f"{lead}풀이말은 끝에 두고, 문장 앞에 '그래서'나 '~기 때문에' 같은 말을 붙여 다시 써 보게.")
    if why == "잘못 인정":
        ask = f"논제 '{topic}'에 대한 자네 생각을 한 문장으로 쓴다면 어떻게 쓰겠나?" if topic else "그 부분을 고친다면 어떤 문장을 넣겠나?"
        return f"'{s}'라, 옳게 짚었네. 자네 글에서 무엇이 모자랐는지 스스로 알아챘구먼. 그럼 고쳐 보세. {ask}" if nth == 0 else (
               f"{lead}빠진 것을 채운다면 글 첫머리에 어떤 문장을 넣겠나?")
    if why == "되물음":
        return " ".join(x for x in (f"내가 짚은 것은 이것일세. {clause}" if clause else "", QUESTION.get(item, "자네 생각을 말해 보겠나?")) if x)
    return " ".join(x for x in (("서두를 것 없네. 하나만 보세." if nth == 0 else lead.strip()), clause,
                                QUESTION.get(item, "자네 생각을 말해 보겠나?")) if x)


def t_dict_lookup(args, state, rt):
    return korean_tools.dict_lookup(args.get("word", ""), 5, rt.params["도구"].get("사전", "auto")), {}, False


HANDLERS = {name[2:]: fn for name, fn in globals().items() if name.startswith("t_")}
assert set(HANDLERS) == set(SPECS), set(HANDLERS) ^ set(SPECS)


def _picked(state):
    """가장 최근 학생 말이 [선택] 이면 고른 항목 목록, 아니면 None."""
    for m in reversed(state.get("messages") or []):
        if m.get("role") == "user":
            c = (m.get("content") or "").strip()
            if not c.startswith("[선택]"):
                return None
            rest = c[len("[선택]"):].strip()
            return [] if rest in ("", "(없음)") else [x.strip() for x in rest.split(",") if x.strip()]
    return None


def next_hint(state):
    """도구 결과 끝에 붙이는 '다음 할 일' 한 줄. 작은 모델이 다음 도구를 고르기 쉽게 돕는 안내일 뿐, 실제 선택은 모델이 한다."""
    phase, plan, active = state.get("phase"), state.get("plan"), state.get("active_lesson")
    if phase == "ended":
        return "서당이 끝났다. 짧게 작별 인사만 한다."
    if phase == "structure_lesson":
        return "학생이 구성 스승과 도식 수업을 한다. 짧게 안내만 하고 기다린다."
    if phase == "revision_offered":
        return "학생이 글을 고치거나 서당을 나가기를 기다린다. 나가겠다고 하면 end_class."
    if not plan:
        return "diagnose 를 부른다."
    if plan["mode"] == "perfect":
        return "모두 최상이다. 한두 문장으로 칭찬하고 end_class 를 부른다."
    if plan["mode"] == "required" and not plan.get("announced"):
        return "부족한 항목과 수업 순서를 학생에게 두세 문장으로 알리고 announce_plan 을 부른다. 그 뒤 학생의 대답을 기다린다."
    if phase == "ready":
        return "학생의 대답을 기다린다."
    if plan.get("needs_choice"):
        picked = _picked(state)
        if picked is not None:   # 학생이 이미 골랐다: 계획부터 다시 세워야 수업 id(L1…)가 생긴다
            who = f"학생이 {', '.join(picked)}을(를) 골랐다" if picked else "학생이 아무 항목도 고르지 않았다"
            return (f"{who}. 수업을 열기 전에 먼저 "
                    f"diagnose(selected_items={json.dumps(picked, ensure_ascii=False)}) 를 불러 수업 계획을 세운다.")
        return "ask_student_choice 로 고를 항목을 보여 준다(이미 보여 줬으면 학생의 [선택]을 기다린다)."
    if active:
        l = _lesson(state, active)
        if state.get("persona") == "expression":
            return (f"표현 스승으로서 {l['items'][0]}을(를) 가르친다. 학생이 고쳐 쓰면 spellcheck(target='answer')로 확인하고 "
                    f"complete_lesson(lesson_id='{active}').")
        if l["teacher"] == "structure" and state.get("structure_result"):
            return f"구성 스승 수업 결과를 한두 문장으로 짚고 complete_lesson(lesson_id='{active}')."
        if l["items"] == [VOLUME]:
            return (f"글자 수와 제시 분량을 견주어 너무 짧았다(길었다)고 한 문장 말하고, 몇 자를 더 쓰면(줄이면) 좋겠는지 하나만 묻는다. "
                    f"학생이 답한 뒤에만 짚어 주고 complete_lesson(lesson_id='{active}').")
        return (f"{active} 수업 중이다. 짚을_문장을 따옴표로 인용해 근거를 설명하고 질문 하나를 한 뒤, "
                f"학생 답이 근거에 맞으면 complete_lesson(lesson_id='{active}'). 엉뚱하거나 약하면 한 번 더 좁혀 묻는다.")
    rem = [l for l in plan["lessons"] if l.get("status") != "done"]
    if not rem:
        return "모든 수업이 끝났다. recommend_revision 을 부른다."
    l = rem[0]
    if l["teacher"] == "structure" and not state.get("answer_key") and not state.get("answer_key_failed"):
        return f"다음 수업 {l['lesson_id']}(구성): make_diagram_answer_key 를 부른다."
    tool = {"expression": "call_expression_teacher", "structure": "call_structure_teacher",
            "manuscript": "call_manuscript_teacher", "hunjang": "teach_content"}[l["teacher"]]
    if (l["teacher"] == "structure" and state.get("answer_key_failed")) or (l["teacher"] == "manuscript" and state.get("manuscript_unavailable")):
        tool = "teach_content"
    return f"다음 수업 {l['lesson_id']}({', '.join(l['items'])}): {tool}(lesson_id='{l['lesson_id']}')."


def _lesson_id_from_item(state, lesson_id):
    """lesson_id 가 수업 번호가 아니고 계획 속 한 수업의 항목 이름과 같으면 그 수업 번호, 아니면 None."""
    if not isinstance(lesson_id, str) or not lesson_id or _lesson(state, lesson_id):
        return None
    hits = [l["lesson_id"] for l in _plan_lessons(state) if lesson_id.strip() in l["items"]]
    return hits[0] if len(hits) == 1 else None


LESSON_TOOLS = ("teach_content", "call_expression_teacher", "make_diagram_answer_key", "call_structure_teacher",
                "call_manuscript_teacher", "complete_lesson")


def run_tool(name, args, state, rt):
    persona = state.get("persona", "hunjang")
    if name not in HANDLERS:
        return _err(f"없는 도구: {name}")
    if name not in PERSONA_TOOLS.get(persona, []):
        return _err(f"{rubric.TEACHER_NAME.get(persona, persona)}은(는) {name} 도구를 쓸 수 없다.")
    if not isinstance(args, dict):
        return _err("arguments 가 객체가 아니다")
    pre, plan = {}, state.get("plan") or {}
    if name in LESSON_TOOLS and plan.get("mode") == "required" and not plan.get("announced"):
        # 계획 알리기(announce_plan)를 건너뛰고 수업 도구를 불렀다 → 서버가 계획을 화면에 보여 주고 학생 대답을 기다린다
        res, upd, y = t_announce_plan({}, state, rt)
        return dict(res, announce_filled=name), upd, y
    if name in LESSON_TOOLS and plan.get("needs_choice") and _picked(state) is not None:
        # 학생이 고른 뒤 계획(diagnose)을 건너뛰고 수업 도구를 불렀다 → 서버가 고른 항목으로 계획을 세운 뒤 이어 간다
        r0, pre, _ = t_diagnose({}, state, rt)
        if "error" in r0:
            return r0, {}, False
        state = dict(state, **pre)
    mapped = _lesson_id_from_item(state, args.get("lesson_id"))
    if mapped:   # 모델이 수업 번호(L1…) 대신 항목 이름을 적었다 → 그 항목을 맡은 수업이 하나뿐이면 서버가 번호로 바꾼다
        args = dict(args, lesson_id=mapped)
    try:
        res, upd, y = HANDLERS[name](args, state, rt)
        if mapped and isinstance(res, dict):
            res = dict(res, lesson_id_filled=mapped)   # 서버가 바꿨다는 표시(골든·학습 데이터 확인용)
        if pre and isinstance(res, dict):
            res, upd = dict(res, plan_filled=[l["lesson_id"] for l in pre["plan"]["lessons"]]), {**pre, **upd}
        return res, upd, y
    except Exception as e:  # noqa: BLE001
        return _err(f"도구 실행 오류: {type(e).__name__}: {e}")
