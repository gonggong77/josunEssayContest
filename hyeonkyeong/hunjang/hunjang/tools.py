"""훈장님 에이전트의 도구. 모델이 스스로 골라 부른다(LangGraph tools 노드에서 실행).

handler(args, state, rt) -> (결과 dict, 상태 갱신 dict, 앱으로 넘길지 bool)
  결과는 모델에게 tool 메시지(JSON)로 돌아간다. error 가 있으면 모델이 읽고 다시 고른다.
  상태 갱신은 그래프 상태(persona, phase, plan, ui …)에 덮어쓴다.
  '앱으로 넘김'이 참이면 이번 턴을 끝내고 앱 화면(구성 스승 도식 수업)으로 넘어간다.
"""
import json
import re
from difflib import SequenceMatcher

from . import diagram_key, evaljson, korean_tools, rubric
from . import diagram_templates as dt
from . import structure_teacher as st_teacher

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
    try:
        key, meta = rt.make_answer_key(topic, sents)
    except diagram_key.DiagramKeyGenError as e:
        return ({"ok": False, "error": f"도식 정답지를 만들지 못했다: {e}", "problems": e.problems[:5]},
                dict(fail, answer_key_meta=_key_meta(e.meta)), False)
    except Exception as e:  # noqa: BLE001 (네트워크 등)
        return {"ok": False, "error": f"도식 정답지 생성 실패: {type(e).__name__}: {e}"}, fail, False
    if key["type"] == dt.UNDECIDABLE:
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
        return ({"lesson_id": l["lesson_id"], "items": l["items"], "글자수": n, "제시분량": goal, "판단": f"제시 분량보다 {how}"},
                {"active_lesson": l["lesson_id"], "plan": _set_status(state, l["lesson_id"], "active")}, False)
    return ({"lesson_id": l["lesson_id"], "items": l["items"], "material": mats, "fallback": fallback,
             "sentences": [{"i": i, "text": t} for i, t in evaljson.sentences(ev)][:40]},
            {"active_lesson": l["lesson_id"], "plan": _set_status(state, l["lesson_id"], "active")}, False)


def t_complete_lesson(args, state, rt):
    lid = args.get("lesson_id")
    if not state.get("active_lesson"):
        return _err(f"진행 중인 수업이 없다. 남은 수업: {_remaining(state.get('plan'))}")
    if lid != state["active_lesson"]:
        return _err(f"지금 진행 중인 수업은 {state['active_lesson']} 이다.")
    l = _lesson(state, lid)
    if l["teacher"] == "structure" and not state.get("answer_key_failed") and not state.get("structure_result"):
        return _err("구성 스승 수업이 아직 끝나지 않았다.")
    plan = _set_status(state, lid, "done")
    done = list(state.get("done_lessons") or []) + [dict(lesson_facts(state, lid), lesson_id=lid, items=l["items"],
                                                         teacher=l["teacher"], summary=args.get("summary", ""))]
    rem = _remaining(plan)
    return ({"completed": lid, "remaining": rem, "all_done": not rem},
            {"plan": plan, "done_lessons": done, "active_lesson": None, "persona": "hunjang"}, False)


def lesson_facts(state, lid):
    """수업 메모에 서버가 덧붙이는 사실(모델이 틀릴 일 없게 서버가 센다): 학생이 답한 횟수, 표현 수업이면 남은 오류 수."""
    msgs = state.get("messages") or []
    starts = {"call_expression_teacher", "teach_content", "call_structure_teacher"}
    calls = {c["id"]: c for m in msgs if m["role"] == "assistant" for c in m.get("tool_calls") or []}
    begin = max((i for i, m in enumerate(msgs) if m["role"] == "tool" and m.get("name") in starts
                 and (calls.get(m["tool_call_id"]) or {}).get("arguments", {}).get("lesson_id") == lid), default=len(msgs))
    facts = {"student_turns": sum(1 for m in msgs[begin:] if m["role"] == "user" and not m["content"].startswith("["))}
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
    every = [dict(e, 번호=i) for i, e in enumerate(r.get("errors", []), 1)]
    errs = every[:12]   # 표현 스승은 [오류N]으로 번호만 쓴다(fill.py). 모델에는 12개까지만 보인다
    r = dict(r, errors=errs)
    # all_errors: 스승이 몇 개만 짚어도 학생에게는 오류를 모두 보여 준다(fill.py add_rest)
    return r, {"spell_last": {"text": text, "errors": errs, "all_errors": every, "target": args.get("target"),
                              "lesson": state.get("active_lesson")}}, False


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
            return (f"분량은 질문하지 않는다. 글자 수와 제시 분량을 견주어 너무 짧았다(길었다)고 한 문장, 다음부터 분량을 지켜 쓰라고 "
                    f"한 문장 말하고 바로 complete_lesson(lesson_id='{active}').")
        return f"{active} 수업 중이다. 근거를 짚어 설명하고 질문 하나를 한 뒤, 학생이 답하면 complete_lesson(lesson_id='{active}')."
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
