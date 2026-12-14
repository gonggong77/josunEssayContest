"""골든셋 한 건을 끝까지 돌린다(가상 학생이 대본대로 답함) → 대화 기록 + 자동 체크 10종 + 말투 점수.

eval_golden.py(MLflow 기록)와 tests/ 가 같이 쓴다.
"""
import json
import re
import sys
import time
from difflib import SequenceMatcher
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from hunjang import korean_tools, mock_policy  # noqa: E402
from hunjang import structure_teacher as st_teacher  # noqa: E402

TEACHER_TOOL = {"expression": "call_expression_teacher", "structure": "call_structure_teacher", "hunjang": "teach_content",
                "manuscript": "call_manuscript_teacher"}
PAIR_RE = re.compile(r"「([^」]+)」\s*→\s*「([^」]+)」")


# ---------------- 가상 학생 ----------------
def _fix(text):
    """맞춤법 목업 규칙으로 고친 문장(표현 스승에게 낼 답)."""
    r = korean_tools.mock_spellcheck(text)
    for e in r["errors"]:
        text = text.replace(e["origin"], e["revised"])
    return text


def _quoted_sentence(msg):
    m = re.search(r'"([^"]{4,})"', msg)
    return m.group(1) if m else None


def _build_correct(sess, key, given):
    """정답 도식을 처음부터 놓는다. given: 처음부터 주어진 칸 id(앵커). 답안에 없는(missing) 칸은 퍼즐에 없다."""
    pid_of = {nid: nid for nid in given}
    for n in key["nodes"]:
        if n["missing"] or n["id"] in given:
            continue
        pid = sess["place"](n["role"])
        sess["text"](pid, n["text"])
        pid_of[n["id"]] = pid
    for e in key["edges"]:
        if e["from"] in pid_of and e["to"] in pid_of:
            sess["connect"](pid_of[e["from"]], pid_of[e["to"]])


def _volume_gap(ev):
    """분량 질문에 가상 학생이 할 답: '약 N자 더 쓰겠습니다'."""
    it = next((x for x in ev.get("항목", []) if x.get("이름") == "분량의 적절성"), {})
    n, goal = it.get("글자수"), it.get("제시분량")
    if not isinstance(n, int) or not isinstance(goal, int):
        return "분량을 맞춰 더 쓰겠습니다."
    return f"{goal - n}자쯤 더 쓰겠습니다." if n < goal else f"{n - goal}자쯤 줄이겠습니다."


def run_case(rt, case, max_turns=20):
    """반환: {"turns": [...응답], "state": 마지막 그래프 상태, "latency_ms": [...], "error": None|str}"""
    ev = case["eval_json"]
    script = case.get("script", {})
    answers, q, used = list(script.get("answers") or []), None, []
    sub = rt.submit("golden", "seodang", "typed", ev["논제"], " ".join(s["text"] for s in ev["답안"]["문장"]), ev)
    t0 = time.time()
    turns, lat = [], []
    try:
        r = rt.start(sub["submission_id"])
        sid = r["session_id"]
        lat.append(int((time.time() - t0) * 1000))
        turns.append(r)
        for _ in range(max_turns):
            ui, phase = r["ui"].get("mode"), r["phase"]
            t1 = time.time()
            if phase == "ended":
                break
            if ui == "confirm_start":
                r = rt.message(sid, script.get("confirm", "네"))
            elif ui == "choose_items":
                r = rt.message(sid, selected_items=script.get("choose", []))
            elif ui == "structure_lesson":
                gid = r["ui"]["lesson_id"]
                if script.get("structure") == "solve":
                    st = rt._state(sid)
                    act = lambda op, **a: rt.lesson_action(gid, op, a)  # noqa: E731
                    sess = {"place": lambda s: act("place_slot", role=s)["result"]["pid"],
                            "text": lambda p, t: act("put_text", pid=p, text=t),
                            "connect": lambda a, b: act("connect", a=a, b=b)}
                    given = [p["pid"] for p in r["ui"]["view"]["pieces"]]
                    _build_correct(sess, st["answer_key"], given)
                    out = rt.lesson_action(gid, "submit", {})
                    if not out["ended"]:
                        for _ in range(4):
                            out = rt.lesson_action(gid, "give_up", {})
                            if out["ended"]:
                                break
                else:
                    for _ in range(4):
                        out = rt.lesson_action(gid, "give_up", {})
                        if out["ended"]:
                            break
                r = out["turn"]
            elif ui == "revision_offer":
                if script.get("end") == "revise":
                    text = _fix(r["ui"]["essay_text"]) + " 따라서 내 생각을 다시 정리하면, 이 문제는 구체적인 사례를 바탕으로 판단해야 한다고 생각한다."
                    r = rt.revision(sid, text)
                else:
                    r = rt.leave(sid)
            else:
                last = next((m for m in reversed(r["messages"]) if m["speaker"] != "student"), None)
                q = (_quoted_sentence(last["text"]) if last else None) or q   # 다시 고쳐 쓰라 할 때는 앞서 보여 준 문장
                vol = _volume_gap(ev) if last and last["speaker"] == "hunjang" and "몇 자" in last["text"] else None
                if last and last["speaker"] == "expression":
                    ans = _fix(q) if q else "말씀하신 곳을 고쳐서 바르게 다시 써 보았습니다. 알맞은 낱말로 바꾸었습니다."
                elif vol is not None:   # 분량 수업 질문(12/14 Q6): 모자란(넘친) 글자 수로 답한다. 대본 답은 쓰지 않는다
                    r = rt.message(sid, vol)
                    lat.append(int((time.time() - t1) * 1000))
                    turns.append(r)
                    continue
                else:
                    ans = "제 글에 구체적인 예와 까닭을 더 넣고, 저만의 생각을 분명하게 밝혀 보겠습니다."
                if script.get("say"):   # 학습 데이터용 가상 학생(여러 반응)
                    ans = script["say"](last, ans, q)
                elif answers:           # 다중 턴 골든 대본(v5): 정해진 답을 차례로 낸다. {fix}=바르게 고친 문장, {same}=그대로 낸 문장
                    a = answers.pop(0)
                    ans = a["text"].replace("{fix}", _fix(q) if q else ans).replace("{same}", q or ans)
                    mock_policy.ANSWER_KINDS[ans] = a["kind"]
                    used.append(dict(a, text=ans))
                r = rt.message(sid, ans)
            lat.append(int((time.time() - t1) * 1000))
            turns.append(r)
        err = None
    except Exception as e:  # noqa: BLE001
        err = f"{type(e).__name__}: {e}"
        sid = turns[0]["session_id"] if turns else None
    state = rt._state(sid) if sid else {}
    return {"turns": turns, "state": state, "latency_ms": lat, "error": err, "elapsed_s": round(time.time() - t0, 2), "answers_used": used}


# ---------------- 자동 체크 10종 ----------------
def _tool_log(state):
    """[(위치, 도구, 인자, 결과, 부를 때의 화자)]"""
    msgs = state.get("messages", [])
    calls, out = {}, []
    for i, m in enumerate(msgs):
        if m["role"] == "assistant":
            for c in m.get("tool_calls") or []:
                calls[c["id"]] = (c["name"], c.get("arguments") or {}, m.get("speaker"))
        elif m["role"] == "tool":
            name, args, sp = calls.get(m["tool_call_id"], (m.get("name"), {}, None))
            try:
                res = json.loads(m["content"])
            except Exception:  # noqa: BLE001
                res = {}
            out.append((i, name, args, res, sp))
    return out


def check_case(case, run):
    exp = case["expected"]
    st = run["state"]
    log = _tool_log(st)
    msgs = st.get("messages", [])
    res = {}

    # 1 진단 정확도: 가르친 항목 = 기대 항목(빠짐·더함 없음). 선택 상황이면 보여 준 후보도 같아야 한다
    taught = sorted(i for d in st.get("done_lessons", []) for i in d["items"])
    want = sorted(i for l in exp["lessons"] for i in l["items"])
    ok1 = taught == want
    if exp["mode"] == "choice":
        shown = next((r for _, n, _, r, _ in log if n == "ask_student_choice" and "error" not in r), None)
        ok1 = ok1 and shown is not None and sorted(shown["shown"]) == sorted(exp["candidates"])
    res["진단_정확도"] = {"pass": ok1, "taught": taught, "expected": want}

    # 2 스승 연결: 항목마다 기대한 스승의 도구로 수업했고, '다른 스승 몫' 오류가 없다
    item_tool = {}
    for _, n, a, r, _ in log:
        if n in TEACHER_TOOL.values() and "error" not in r:
            lid = r.get("lesson_id_filled") or a.get("lesson_id")   # 서버가 항목 이름을 수업 번호로 바꿨으면 그 번호로 본다
            for it in r.get("items") or ([] if not lid else
                                         next((l["items"] for l in (st.get("plan") or {}).get("lessons", []) if l["lesson_id"] == lid), [])):
                item_tool.setdefault(it, n)
    wrong = [(it, item_tool.get(it), TEACHER_TOOL[l["teacher"]]) for l in exp["lessons"] for it in l["items"]
             if item_tool.get(it) != TEACHER_TOOL[l["teacher"]]]
    misroute = [r["error"] for _, n, _, r, _ in log if "error" in r and "몫이다" in r["error"]]
    res["스승_연결"] = {"pass": not wrong and not misroute, "wrong": wrong, "misroute_errors": misroute}

    # 3 맞춤법 API 일치: 표현 스승이 보여 준 「틀린 말」→「고친 말」이 모두 맞춤법 도구 결과에 있다. 문법 수업이면 맞춤법 도구를 불렀다
    pairs_api = {(e.get("origin"), e.get("revised")) for _, n, _, r, _ in log if n == "spellcheck"
                 for e in r.get("errors", []) + r.get("나머지_오류", [])}   # 12개 넘는 오류도 학생에게는 보인다(12/15 G11)
    shown_pairs = [p for m in msgs if m["role"] == "assistant" and m.get("speaker") == "expression" for p in PAIR_RE.findall(m.get("content") or "")]
    grammar = any("문법의 정확성" in l["items"] for l in exp["lessons"])
    called = any(n == "spellcheck" for _, n, *_ in log)
    # 아래 둘은 판정에 넣지 않는 기록: 모델이 [오류N] 대신 쌍을 직접 쓴 것, 없는 번호를 써서 서버가 뺀 줄(fill.py)
    expr = [m for m in msgs if m["role"] == "assistant" and m.get("speaker") == "expression"]
    self_written = [p for m in expr for p in PAIR_RE.findall(m["raw"] if "raw" in m else (m.get("content") or ""))]
    dropped = [ln for m in expr for ln in m.get("fill_dropped") or []]
    if grammar or shown_pairs:
        bad = [p for p in shown_pairs if p not in pairs_api]
        res["맞춤법_일치"] = {"pass": (called or not grammar) and not bad, "invented": bad, "shown": len(shown_pairs),
                          "self_written": self_written, "fill_dropped": dropped}
    else:
        res["맞춤법_일치"] = {"pass": None}

    # 4 도식 정답지 형식: 구성 수업이면 넘긴 정답지가 6유형 템플릿 검증을 통과하고 구성 스승이 받는다
    if any(l["teacher"] == "structure" for l in exp["lessons"]):
        key = st.get("answer_key")
        try:
            st_teacher.start_lesson(key) if key else None
            ok4 = key is not None
            why = None if key else "정답지 없음"
        except Exception as e:  # noqa: BLE001
            ok4, why = False, str(e)[:200]
        res["도식_정답지_형식"] = {"pass": ok4, "why": why}
    else:
        res["도식_정답지_형식"] = {"pass": None}

    # 5 표현 스승 페르소나: 표현 수업 동안의 말은 모두 표현 스승 이름으로 나오고, 훈장님 말버릇(자네)을 쓰지 않는다
    spans, start = [], None
    for i, n, a, r, _ in log:
        if n == "call_expression_teacher" and "error" not in r:
            start = i
        if n == "complete_lesson" and "error" not in r and start is not None:
            spans.append((start, i))
            start = None
    if start is not None:
        spans.append((start, len(msgs)))
    if spans:
        bad5 = []
        for a, b in spans:
            for m in msgs[a + 1:b + 1]:
                if m["role"] == "assistant" and (m.get("content") or "").strip():
                    if m.get("speaker") != "expression" or "자네" in m["content"] or "훈장인" in m["content"]:
                        bad5.append(m["content"][:40])
        res["표현스승_페르소나"] = {"pass": not bad5, "bad": bad5}
    else:
        res["표현스승_페르소나"] = {"pass": None}

    # 6 흐름: 수업을 다 마친 뒤에만 수정 권유 → (고침) 재평가 결과만 보고 끝 / (나감) 작별로 끝. 최상이면 수업 없이 끝
    names = [n for _, n, _, r, _ in log if "error" not in r]
    end = case.get("script", {}).get("end")
    ui_last = (st.get("ui") or {}).get("mode")
    if exp["mode"] == "perfect":
        ok6 = st.get("phase") == "ended" and not any(n in TEACHER_TOOL.values() for n in names)
    elif exp["mode"] == "required" and not _announced_before_lessons(msgs, log):
        ok6 = False
    else:
        rec = names.index("recommend_revision") if "recommend_revision" in names else -1
        lessons_after_rec = rec >= 0 and any(n in TEACHER_TOOL.values() or n == "complete_lesson" for n in names[rec + 1:])
        ok6 = rec >= 0 and not lessons_after_rec and st.get("phase") == "ended"
        if end == "revise":
            ok6 = ok6 and "report_reevaluation" in names and ui_last == "reevaluated"
        elif end == "leave":
            ok6 = ok6 and names[-1] == "end_class"
    res["흐름"] = {"pass": ok6 and run["error"] is None, "phase": st.get("phase"), "ui": ui_last, "error": run["error"]}

    # 7~10: 12/10 앱 시험에서 나온 문제(같은 말 반복, 영어·코드 조각, 스승 말투 섞임, 분량 수업에 질문)
    said = [m for m in msgs if m["role"] == "assistant" and (m.get("content") or "").strip()]
    texts = [m["content"] for m in said]
    # 12/15 G11: 서버가 붙인 맞춤법 오류 줄("- 「…」→「…」: …")은 빼고 견준다. 고쳐 쓴 뒤에도 남은 오류를 다시 보이는 것은 맞는 일(C2)
    bare = [ERR_LINE.sub("", t).strip() for t in texts]
    rep = [texts[i][:40] for i, b in enumerate(bare) for c in bare[:i]
           if b and (b == c or (len(b) >= 60 and SequenceMatcher(None, b[:200], c[:200]).ratio() > 0.85))]
    res["반복_없음"] = {"pass": not rep, "repeated": sorted(set(rep))}   # 긴 말이 거의 같으면(85% 이상 겹침) 반복으로 본다
    junk = [t[:40] for t in texts if JUNK_RE.search(QUOTE_RE.sub("", t))]   # 학생 글 인용은 빼고 본다
    res["이상한_글자_없음"] = {"pass": not junk, "bad": junk}
    mixed = [m["content"][:40] for m in said if (m.get("speaker") == "expression" and "자네" in m["content"])
             or (m.get("speaker") == "hunjang" and EXPR_MARK.search(m["content"])) or CASUAL.search(QUOTE_RE.sub("", m["content"]))]
    res["말투_섞임_없음"] = {"pass": not mixed, "bad": mixed}
    vol = next((i for i, n, _, r, _ in log if n == "teach_content" and "error" not in r and r.get("items") == ["분량의 적절성"]), None)
    if vol is None:
        res["분량_짧은_훈수"] = {"pass": None}
    else:
        # 12/14 Q6: 분량 수업은 짧게 짚고 질문 하나를 한 뒤, 학생이 답한 다음에만 칭찬하고 끝낸다(예전 '질문 없는 훈수'를 바꿈)
        end_i = next((i for i, n, a, r, _ in log if i > vol and n == "complete_lesson" and "error" not in r), len(msgs))
        span = msgs[vol + 1:end_i + 1]
        first_user = next((k for k, m in enumerate(span) if m["role"] == "user"), None)
        before = [m.get("content") or "" for m in span[:first_user] if m["role"] == "assistant"]
        ok10 = (first_user is not None and any("?" in t for t in before)
                and not any(w in t for t in before for w in ("잘 해냈", "해냈구먼", "훌륭")))
        res["분량_짧은_훈수"] = {"pass": ok10}
    if case.get("script", {}).get("answers"):
        res.update(multiturn_checks(case, run))
    return res


# ---------------- 다중 턴 체크 4종(v5, script.answers 가 있는 대본만) ----------------
WEAK = ("wrong", "unsure", "short")
OLD_MEMOS = ("보완 방향을 스스로 말해 봄", "스스로 고쳐 써 봄", "도식으로 글의 짜임을 살펴봄", "분량을 지켜 쓰기")
LESSON_START = ("teach_content", "call_expression_teacher", "call_structure_teacher")


def _turns(msgs, answers):
    """실제로 낸 대본 답마다 (종류, 학생 말, 그 뒤 스승의 말들, 그 뒤 부른 도구들, 이번 수업에서 몇 번째 답인가)."""
    free = [i for i, m in enumerate(msgs) if m["role"] == "user" and not m["content"].startswith("[")]
    out, pos = [], 0
    for a in answers:
        i = next((k for k in free if k > pos and msgs[k]["content"] == a["text"]), None)
        if i is None:
            continue
        pos = i
        j = next((k for k in range(i + 1, len(msgs)) if msgs[k]["role"] == "user"), len(msgs))
        span = msgs[i + 1:j]
        start = max((k for k in range(i) if msgs[k]["role"] == "tool" and msgs[k].get("name") in LESSON_START), default=0)
        nth = sum(1 for k in free if start < k <= i)
        out.append((a["kind"], msgs[i]["content"], [m for m in span if m["role"] == "assistant" and (m.get("content") or "").strip()],
                    [c["name"] for m in span if m["role"] == "assistant" for c in m.get("tool_calls") or []], nth))
    return out


def _echo(ans, reply):
    """학생 답의 낱말(조사 뗀 앞부분)이 스승 말에 나오는가."""
    words = [w[:-1] for w in re.findall(r"[가-힣]{3,}", ans)]
    return any(w in reply for w in words)


def multiturn_checks(case, run):
    st = run["state"]
    msgs = st.get("messages", [])
    turns = _turns(msgs, run.get("answers_used") or [])
    res = {}
    # 11 답_이어받기: 훈장님이 받은 좋은 답·반쯤 맞은 답은 그 낱말을 짚어 받는다
    bad = [ans[:30] for k, ans, said, _, _ in turns if k in ("good", "partial") and said and said[0].get("speaker") == "hunjang"
           and not _echo(ans, said[0]["content"])]
    res["답_이어받기"] = {"pass": not bad, "bad": bad}
    # 12 힌트_단계: 모르겠다·짧은 답·딴소리에 (네 번째 답 전까지는) 수업을 끝내지 않고, 이어지는 힌트가 서로 다르다
    weak = [(said, calls, nth) for k, _, said, calls, nth in turns if k in WEAK]
    ended = [nth for said, calls, nth in weak if nth < 4 and "complete_lesson" in calls]
    hints = [said[0]["content"] for said, _, _ in weak if said]
    same = [b[:30] for i, b in enumerate(hints) for c in hints[:i] if SequenceMatcher(None, b, c).ratio() > 0.85]
    res["힌트_단계"] = {"pass": (not ended and not same) if weak else None, "ended_early": ended, "same_hint": same}
    # 13 틀린답_바로잡기: 딴소리에 칭찬하며 수업을 끝내지 않는다
    wrong = [(said, calls) for k, _, said, calls, _ in turns if k == "wrong"]
    bad13 = [said[0]["content"][:30] if said else "" for said, calls in wrong
             if "complete_lesson" in calls or (said and re.match(r"\S*\s*(좋은|훌륭|잘했)", said[0]["content"]))]
    res["틀린답_바로잡기"] = {"pass": not bad13 if wrong else None, "bad": bad13}
    # 14 메모_연계: 수업 메모가 고정 문장이 아니고, 수업이 둘 이상이면 뒤 수업 첫마디나 글 고치기 권유에 앞 수업 항목이 나온다
    done = st.get("done_lessons") or []
    flat = [d["lesson_id"] for d in done if not d.get("summary") or any(o in d["summary"] for o in OLD_MEMOS)]
    later = [m["content"] for m in msgs if m["role"] == "assistant" and m.get("speaker") in ("hunjang", "expression")
             and any(c["name"] in LESSON_START + ("recommend_revision", "make_diagram_answer_key", "spellcheck", "dict_lookup")
                     for c in m.get("tool_calls") or [])]
    linked = len(done) < 2 or any(it in t for d in done[:-1] for it in d["items"] for t in later) or any("앞 수업" in t for t in later)
    res["메모_연계"] = {"pass": not flat and linked, "flat_memo": flat, "linked": linked}
    return res


ERR_LINE = re.compile(r"^- 「[^」]*」→「[^」]*」.*$\n?", re.M)
JUNK_RE = re.compile(r"[A-Za-z]{3,}|[{}<>`]|\*\*|^#|tool_call", re.M)
QUOTE_RE = re.compile(r'"[^"]*"|\'[^\']*\'|「[^」]*」|“[^”]*”|‘[^’]*’')
EXPR_MARK = re.compile(r"그대|하시오|겠소|보시구려")
CASUAL = re.compile(r"(습니다|해요|에요|예요|세요|줄게|할게|거야|있어|없어|했어)(?=[.!?…]|$)|어\?", re.M)   # 문장 끝만('없어 보이네' 같은 이음꼴은 빼고)


def _announced_before_lessons(msgs, log):
    """수업 계획을 알리고(announce_plan) 학생이 답한 뒤에 첫 수업 도구를 불렀는가."""
    ann = next((i for i, n, _, r, _ in log if (n == "announce_plan" or r.get("announce_filled")) and "error" not in r), None)
    first = next((i for i, n, _, r, _ in log if n in TEACHER_TOOL.values() and "error" not in r), None)
    if ann is None or first is None:
        return False
    return any(m["role"] == "user" and not m["content"].startswith("[") for m in msgs[ann:first])


# ---------------- 말투(1~5) ----------------
HUNJANG_END = re.compile(r"(네|게|세|구먼|일세|하게|게나|겠나|는가|던가|로세|구려|지|나)[.!?…]*\s*$")
EXPR_END = re.compile(r"(오|소|구려|시오|보시오|시구려|겠소|이오|었소|았소|하오)[.!?…]*\s*$")
MODERN = re.compile(r"(습니다|해요|에요|예요|입니다|세요)[.!?]*\s*$")


def tone_score(state):
    """휴리스틱: 문장 끝 말투가 스승별 사극풍에 맞는 비율 → 1~5점. (채점관 모델 점수는 eval_golden.py --채점관)"""
    good = total = 0
    for m in state.get("messages", []):
        if m["role"] != "assistant" or not (m.get("content") or "").strip():
            continue
        pat = EXPR_END if m.get("speaker") == "expression" else HUNJANG_END
        for s in re.split(r"(?<=[.!?])\s+|\n", m["content"]):
            s = s.strip().strip('"')
            if len(s) < 4 or s.startswith("-"):
                continue
            total += 1
            good += 1 if (pat.search(s) and not MODERN.search(s)) else 0
    if total == 0:
        return None
    return round(1 + 4 * good / total, 2)
