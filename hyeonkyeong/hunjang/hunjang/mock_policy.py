"""목업 모델: 대화 기록만 보고 다음 행동(말 + 도구 호출)을 정한다.

실제 모델(A.X 4.0 Light)과 같은 자리(LLM 호출부)에 들어가므로, 그래프·도구·API·골든셋 검사를 GPU 없이 끝까지 시험할 수 있다.
또 '잘 행동하는 훈장님'의 본보기라서, 이 목업이 만든 대화는 도구 호출 학습 데이터(mlops/make_sft_data.py)의 씨앗이 된다.
"""
import json
import re

# ---------------- 기록 읽기 ----------------


def _tool_events(history):
    """[(위치, 도구 이름, 인자, 결과 dict)]"""
    calls = {}
    out = []
    for i, m in enumerate(history):
        if m["role"] == "assistant":
            for c in m.get("tool_calls") or []:
                calls[c["id"]] = (c["name"], c.get("arguments") or {})
        elif m["role"] == "tool":
            name, args = calls.get(m.get("tool_call_id"), (m.get("name"), {}))
            try:
                res = json.loads(m["content"])
            except Exception:  # noqa: BLE001
                res = {}
            out.append((i, name, args, res))
    return out


def _last(events, name, after=-1, ok=None):
    for e in reversed(events):
        if e[1] == name and e[0] > after:
            if ok is None or (("error" not in e[3]) == ok):
                return e
    return None


def _users(history):
    return [(i, m["content"]) for i, m in enumerate(history) if m["role"] == "user"]


def _assistant_texts(history, after=-1, speaker=None):
    return [(i, m) for i, m in enumerate(history)
            if m["role"] == "assistant" and i > after and (m.get("content") or "").strip()
            and (speaker is None or m.get("speaker") == speaker)]


def _call(name, **args):
    return {"name": name, "arguments": args}


def _say(text, *calls):
    return {"content": text, "tool_calls": list(calls)}


def _essay_from(events):
    e = _last(events, "call_expression_teacher", ok=True)
    return e[3].get("essay", "") if e else ""


# ---------------- 훈장님 ----------------
TERMINAL = {"announce_plan", "end_class", "recommend_revision", "ask_student_choice", "call_structure_teacher"}
LEAVE_WORDS = ("나갈", "나가", "그만", "끝낼", "안 고칠", "안고칠")


def _hunjang(history):
    ev = _tool_events(history)
    users = _users(history)
    last_user_i, last_user = users[-1] if users else (-1, "")
    last_msg = history[-1] if history else None

    # 바로 앞이 '끝맺는 도구'의 결과면 더 말하지 않는다(말은 도구를 부를 때 이미 했다)
    if last_msg and last_msg["role"] == "tool":
        e = ev[-1]
        if e[1] in TERMINAL and "error" not in e[3]:
            return _say("")
        if e[1] == "report_reevaluation" and "error" not in e[3]:
            r = e[3]
            up = ", ".join(r.get("improved") or []) or "없고"
            dn = ", ".join(r.get("dropped") or [])
            txt = (f"고친 글의 평가가 나왔네. 나아진 항목은 {up}" + (" " if r.get("improved") else ", ") +
                   ("이로구먼. " if r.get("improved") else "아직 점수로는 드러나지 않았구먼. ") +
                   (f"다만 {dn}은(는) 조금 내려갔으니 다음에 살펴보게. " if dn else "") +
                   "오늘 배운 것을 잊지 말고 다음 글에서도 써 보게나. 수고 많았네.")
            return _say(txt)

    # 재평가 알림
    if last_user.startswith("[알림] 재평가"):
        if not _last(ev, "report_reevaluation", after=last_user_i):
            return _say("", _call("report_reevaluation"))
        return _say("")

    # 나가기
    if last_user.startswith("[알림] 서당 나가기") or (not last_user.startswith("[") and any(w in last_user for w in LEAVE_WORDS)
                                                    and _last(ev, "recommend_revision", ok=True)):
        if not _last(ev, "end_class", after=last_user_i):
            return _say("그래, 오늘은 여기까지 하세. 자네 글은 '답안 제출 이력'에 잘 남겨 두었으니 언제든 다시 들고 오게나.",
                        _call("end_class", reason="학생이 서당을 나감"))
        return _say("")

    diag = _last(ev, "diagnose", ok=True)
    if diag is None:
        return _say("어서 오게. 자네 글을 찬찬히 읽어 보았네. 평가 결과를 펼쳐 놓고 오늘 무엇을 공부할지 정해 보세.",
                    _call("diagnose"))
    plan = diag[3]["plan"]

    if plan["mode"] == "perfect":
        if not _last(ev, "end_class", ok=True):
            return _say("허허, 모든 항목이 '최상'이로구먼! 표현도 구성도 내용도 흠잡을 데가 없네. 오늘은 따로 가르칠 것이 없으니 "
                        "이 솜씨를 잘 지켜 가게나.", _call("end_class", reason="모든 항목 최상"))
        return _say("")

    if plan["mode"] == "choice" and plan.get("needs_choice"):
        if last_user.startswith("[선택]"):
            body = last_user[len("[선택]"):].strip()
            items = [] if body in ("", "(없음)") else [x.strip() for x in body.split(",") if x.strip()]
            return _say("", _call("diagnose", selected_items=items))
        if not _last(ev, "ask_student_choice", ok=True):
            names = ", ".join(f"'{c['item']}'({c['label']})" for c in plan["candidates"])
            return _say(f"자네 글에는 '중' 아래로 떨어진 항목이 없구먼. 잘 썼네. 다만 {names}은(는) 더 다듬을 여지가 있네. "
                        "이 가운데 배우고 싶은 것을 골라 보게나.", _call("ask_student_choice"))
        return _say("아래에서 배우고 싶은 항목을 골라 주게. 고르지 않고 넘어가도 괜찮네.")

    if plan["mode"] == "required" and not _last(ev, "announce_plan", ok=True):
        items = ", ".join(f"{t['item']}({t['label']})" for t in plan["targets"])
        names = {"expression": "표현 스승의", "structure": "구성 스승의", "hunjang": "내가 직접 하는", "manuscript": "원고지 스승의"}
        order = " → ".join(f"{names[l['teacher']]} '{', '.join(l['items'])}'" for l in plan["lessons"])
        return _say(f"자네 글에서 {items}이(가) 아직 부족하구먼. 그래서 오늘은 {order} 수업을 차례로 하려 하네. 준비되었는가?",
                    _call("announce_plan"))

    lessons = plan["lessons"]
    done = {e[2].get("lesson_id") for e in ev if e[1] == "complete_lesson" and "error" not in e[3]}
    started = [(e[0], e[1], e[2].get("lesson_id"), e[3]) for e in ev
               if e[1] in ("call_expression_teacher", "call_structure_teacher", "teach_content") and "error" not in e[3]]
    active = next(((i, n, lid, r) for i, n, lid, r in reversed(started) if lid not in done), None)

    if active:
        i, name, lid, res = active
        if name == "call_structure_teacher":
            note = next(((j, u) for j, u in users if j > i and u.startswith("[알림] 구성 스승")), None)
            if note:
                perfect = "perfect" in note[1]
                txt = ("이이 선생께 잘 배우고 왔는가? " + ("힌트 없이 단번에 짜임을 맞혔다니 대단하구먼. " if perfect
                                                     else "도식으로 보니 글의 뼈대가 한눈에 들어오지? ") +
                       "주장과 근거, 마무리가 어떻게 이어지는지 다음 글에서도 떠올려 보게.")
                memo = "힌트 없이 단번에 도식으로 글의 짜임을 맞힘" if perfect else "도식 짜기를 어려워해 힌트를 받으며 글의 짜임을 살펴봄"
                return _say(txt, _call("complete_lesson", lesson_id=lid, summary=memo))
            return _say("구성 스승과의 공부를 마저 마치고 오게나.")
        if name == "teach_content":
            taught = _assistant_texts(history, after=i, speaker="hunjang")
            if not taught:
                if res.get("items") == ["분량의 적절성"]:   # 12/14 Q6: 짧게 짚고 질문 하나. 학생이 답한 뒤에만 짚어 주고 끝낸다
                    n, goal = res.get("글자수"), res.get("제시분량")
                    how = "짧구먼" if n and goal and n < goal else "길구먼"
                    q = res.get("질문") or "다음 글에서는 분량을 어떻게 맞추면 좋겠나?"
                    return _say(f"자네 글은 {n}자로, 제시한 {goal}자보다 너무 {how}. {q}")
                return _say(_content_lesson_text(res))
            student = [u for j, u in users if j > taught[0][0] and not u.startswith("[")]
            if student and res.get("items") == ["분량의 적절성"]:
                return _volume_reply(res, lid, student)
            if student:
                return _content_reply(res, lid, student)
            return _say("천천히 생각해 보고 답해 주게나.")

    nxt = next((l for l in lessons if l["lesson_id"] not in done), None)
    after_expr = _last(ev, "complete_lesson", ok=True)
    lead = ""
    if after_expr and history and history[-1]["role"] == "tool" and ev[-1][1] == "complete_lesson":
        lead = _memo_lead(after_expr, lessons)

    if nxt is None:
        if not _last(ev, "recommend_revision", ok=True):
            n = len(lessons)
            msg = (f"{lead}오늘 수업은 모두 마쳤네. {n}가지를 공부했구먼. " if n else f"{lead}그래, 알겠네. ")
            hard = [_items_of(e[2].get("lesson_id"), lessons) for e in ev if e[1] == "complete_lesson" and "error" not in e[3]
                    and _struggled(e[2].get("summary", ""))]
            msg += (f"특히 '{hard[0]}'에서 애를 먹었으니, 그 부분부터 살려 자네 글을 한번 고쳐 보면 어떻겠나? " if hard
                    else "배운 것을 살려 자네 글을 한번 고쳐 보면 어떻겠나? " if n
                    else "평가에서 짚은 곳을 살펴 자네 글을 한번 고쳐 보면 어떻겠나? ")   # 12/14 Q8: 배운 것이 없으면 '배운 것을 살려'라 하지 않는다
            msg += "억지로 할 것은 없으니, 고치지 않고 서당을 나가도 괜찮네."
            return _say(msg, _call("recommend_revision"))
        return _say("글을 고쳐 보겠거든 '글 고치기'를, 오늘은 여기까지라면 '서당 나가기'를 누르게나.")

    t, lid, items = nxt["teacher"], nxt["lesson_id"], "', '".join(nxt["items"])
    if t == "expression":
        return _say(f"{lead}먼저 '{items}'부터 보세. 이건 표현 스승께서 잘 가르치시니 그분을 모셔 오겠네.",
                    _call("call_expression_teacher", lesson_id=lid))
    if t == "structure":
        if _last(ev, "make_diagram_answer_key", ok=True) and _last(ev, "make_diagram_answer_key")[3].get("ok"):
            return _say("자네 글을 도식으로 옮겨 두었네. 이제 구성 스승 이이 선생께서 글의 짜임을 함께 짚어 주실 걸세.",
                        _call("call_structure_teacher", lesson_id=lid))
        mk = _last(ev, "make_diagram_answer_key")
        if mk and not mk[3].get("ok"):
            return _say(f"자네 글을 도식으로 옮기기가 쉽지 않구먼. 그럼 '{items}'은(는) 내가 직접 보겠네.", _call("teach_content", lesson_id=lid))
        return _say(f"{lead}다음은 '{items}'일세. 구성 스승께 보여 드리려면 자네 글을 도식으로 옮겨야 하니 잠시 기다리게.",
                    _call("make_diagram_answer_key"))
    if t == "manuscript":
        mk = _last(ev, "call_manuscript_teacher")
        if mk:
            return _say("원고지 스승은 아직 자리를 비우셨구먼. 이번엔 내가 직접 짚어 주겠네.", _call("teach_content", lesson_id=lid))
        return _say(f"{lead}'{items}'은(는) 원고지 스승 몫일세.", _call("call_manuscript_teacher", lesson_id=lid))
    return _say(f"{lead}이번 '{items}'은(는) 내가 직접 가르치겠네.", _call("teach_content", lesson_id=lid))


# ---------------- 학생 답 받기(v5) ----------------
# 학습 데이터·골든 대본이 지은 답의 종류. 목업만 본다(실제 모델은 답을 읽고 스스로 판단한다). 없으면 겉모양으로 어림한다.
ANSWER_KINDS = {}
UNSURE_WORDS = ("모르", "힌트", "어렵", "어려워", "글쎄", "잘 몰")
WEAK = ("wrong", "unsure", "short")


def answer_kind(text):
    t = text.strip()
    if t in ANSWER_KINDS:
        return ANSWER_KINDS[t]
    if any(w in t for w in UNSURE_WORDS):
        return "unsure"
    if len(t) < 8:
        return "short"
    return "good" if len(t) >= 20 else "partial"


def _snip(text, n=22):
    t = re.sub(r"\s+", " ", text.strip())
    t = re.sub(r"^((음|어|아|흠|그|저)+(\.+|…|~|,)\s*|(음|흠)\s+)+", "", t)   # 앞의 군말('음..')은 떼고 따온다(낱말 첫 글자는 남김)
    t = re.sub(r"[ㅠㅜㅎㅋ'\"「」‘’“”]+", "", t).strip(" .!?~")   # 따옴표를 떼야 인용 안에 인용이 겹치지 않는다
    t = re.sub(r"^(그럼|그러면|그냥|일단|아마|주제는)\s+", "", t)   # 앞머리 말은 떼고 알맹이만 받는다
    if len(t) <= n:
        return t
    cut = t.rfind(" ", 0, n)
    return t[:cut if cut > 6 else n] + "…"


def _struggled(summary):
    return "힌트 없이" not in summary and any(w in summary for w in ("어려워", "2단계 뒤", "3단계", "힌트를 받", "남아", "정리해 줌"))


def _pick_form(ans, forms):
    """같은 꼴만 되풀이하지 않게 답마다 받는 말의 꼴을 고른다(답이 같으면 같은 꼴)."""
    return forms[sum(map(ord, ans)) % len(forms)]


def _items_of(lid, lessons):
    return "', '".join(next((l["items"] for l in lessons if l["lesson_id"] == lid), []))


def _memo_lead(done_event, lessons):
    _, _, args, _ = done_event
    items = _items_of(args.get("lesson_id"), lessons)
    if not items:
        return "수고했네. "
    if "오류가 없어" in args.get("summary", ""):
        return f"'{items}'은 깔끔했다니 다행이구먼. "
    return (f"앞의 '{items}' 공부는 어려워했어도 끝까지 붙들었구먼. " if _struggled(args.get("summary", ""))
            else f"앞의 '{items}' 공부는 잘 해냈구먼. ")


def _pick(res):
    mat = (res.get("material") or [{}])[0]
    ev = [g for g in mat.get("근거", []) if g.get("인용") and g.get("인용") not in ("후보 없음",)]
    weak = [g for g in mat.get("근거", []) if g.get("판정") in ("무관", "구체적 아님", "언급 없음", "약함") or "약함" in str(g.get("판정", ""))]
    return mat, (weak or ev or [{}])[0]


HINT1 = {
    "사고의 창의성": "남들이 흔히 하는 말 말고, 자네가 직접 겪은 일에서 떠오르는 생각 하나만 말해 보겠나?",
    "설명의 구체성": "긴 설명은 접어 두고, 자네 주변에서 실제로 본 일 하나만 떠올려 보게. 누가 무엇을 했던가?",
    "주제의 명료성": "'나는 ~라고 생각한다' 꼴로 자네 생각만 한 문장 말해 보겠나?",
    "프롬프트 독해력": "논제의 물음을 다시 보게. 무엇을 하라고 했는지 낱말 하나로 말해 보겠나?",
    "구조의 일관성": "두 문장 사이가 '그래서'로 이어지는지 '하지만'으로 이어지는지만 골라 보겠나?",
    "문장 표현의 적절성": "그 문장의 첫 낱말만 바꾼다면 무엇으로 시작하겠나?",
}
HINT3 = {
    "사고의 창의성": "예컨대 '숙제를 줄여야 한다'는 글이라면, '숙제 대신 집안일 하나를 맡자'처럼 남들이 잘 하지 않는 생각을 보탤 수 있네.",
    "설명의 구체성": "예컨대 '운동은 몸에 좋다'로 끝내지 않고, '줄넘기를 한 달 했더니 계단을 오를 때 덜 숨이 찼다'처럼 겪은 일을 붙이는 것일세.",
    "주제의 명료성": "예컨대 '나는 교복을 입어야 한다고 생각한다. 옷값 걱정을 덜기 때문이다'처럼 첫머리에 생각을 못 박는 것일세.",
    "프롬프트 독해력": "예컨대 논제가 '좋은 점과 나쁜 점을 함께 쓰라'면, 좋은 점만 쓰고 멈추면 물음에 다 답하지 못한 것일세.",
    "구조의 일관성": "예컨대 '비가 왔다. 소풍이 미뤄졌다' 사이에는 '그래서'를 넣어야 자연스럽게 이어지지.",
    "문장 표현의 적절성": "예컨대 '나는 ~했다. 나는 ~했다'를 '아침에는 ~했고, 그 뒤에는 ~했다'로 바꾸면 한결 매끄럽지.",
}


def _hint(level, res, kind):
    mat, pick = _pick(res)
    item = mat.get("item", "")
    head = {"wrong": "음, 그건 이 항목과는 조금 거리가 있네. ", "short": "조금만 더 말해 주겠나? "}.get(kind, "괜찮네, 처음엔 다 어렵지. ")
    if level == 1:
        return head + "질문을 좁혀 보세. " + HINT1.get(item, "가장 쉬운 것 하나만 골라 말해 보게.")
    if level == 2:
        sents = res.get("sentences") or [{}]
        s0 = sents[min(1, len(sents) - 1)]   # 근거가 비었으면 둘째 문장을 짚는다
        where = f"{pick.get('문장') or s0.get('i', 1)}번째 문장"
        quote = pick["인용"] if pick.get("인용") and pick.get("인용") != "후보 없음" else _snip(s0.get("text", ""), 30)
        quote = f" '{quote}'" if quote else ""
        return head + f"그럼 자네 글의 {where}{quote}을 다시 보게. 여기에 무엇을 보태거나 바꾸면 좋겠나?"
    return head + "본보기를 하나 보여 주지. " + HINT3.get(item, "이 항목은 하나만 분명히 하면 되네.") + " 이렇게 자네 글로 한번 해 보겠나?"


def _content_reply(res, lid, answers):
    """훈장님 직접 수업에서 학생 답에 따라 다르게 이끈다: 좋은 답 칭찬, 반쯤 맞은 답 되묻기, 딴소리·모름은 힌트 1→2→3단계."""
    mat, pick = _pick(res)
    item = mat.get("item", "")
    kinds = [answer_kind(a) for a in answers]
    k, ans = kinds[-1], answers[-1]
    level = sum(x in WEAK for x in kinds[:-1])
    asked_more = "partial" in kinds[:-1]
    end = lambda txt, memo: _say(txt, _call("complete_lesson", lesson_id=lid, summary=memo))  # noqa: E731
    if k == "good" or (k == "partial" and (asked_more or len(answers) >= 4)):
        how = ("처음엔 막연했으나 되묻자 구체적으로 답함" if asked_more else
               f"힌트 {level}단계 뒤에 스스로 답함" if level else "바로 스스로 답함")
        s_ = _snip(ans)
        head = _pick_form(ans, [f"이번엔 '{s_}'까지 짚었구먼. 아까보다 한결 또렷해졌네. ", f"'{s_}'라, 아까보다 한결 또렷해졌네. "] if asked_more else
                          [f"'{s_}'라, 좋은 생각일세! ", f"자네가 말한 '{s_}', 바로 그것일세! ", f"옳거니, '{s_}'면 충분하네. "])
        return end(head + "바로 그렇게 글에 보태면 훨씬 단단해지네. 이 공부는 여기까지 하세.", f"{how}('{_snip(ans, 30)}')")
    if k == "partial":
        where = f"자네 글 {pick['문장']}번째 문장 뒤에" if pick.get("문장") else "자네 글에"
        head = _pick_form(ans, [f"'{_snip(ans)}'라, 방향은 옳네.", f"자네 말대로 '{_snip(ans)}', 방향은 맞네.", f"그래, '{_snip(ans)}' 쪽으로 방향은 잘 잡았네."])
        return _say(f"{head} 다만 아직 조금 막연하구먼. 그것을 {where} 넣는다면 어떤 문장이 되겠나? 한 문장으로 말해 보게.")
    if level < 3 and len(answers) < 4:
        return _say(_hint(level + 1, res, k))
    crit = (mat.get("기준") or "").rstrip(".")
    return end(f"괜찮네, 오늘은 내가 정리해 주지. 이 항목의 요점은 '{crit}'일세. 다음 글을 쓸 때 이것 하나만 떠올려 보게.",
               "힌트 3단계에도 어려워해 요점을 정리해 줌")


def _volume_reply(res, lid, answers):
    """분량 수업(12/14 Q6): 모자란(넘친) 글자 수를 맞게 셈하면 짚어 주고 끝내고, 아니면 셈을 도와 다시 묻는다(세 번째 답에는 정리해 주고 끝냄)."""
    from .tools import volume_answer_ok
    n, goal = res.get("글자수"), res.get("제시분량")
    ans = answers[-1]
    short = isinstance(n, int) and isinstance(goal, int) and n < goal
    gap = abs(goal - n) if isinstance(n, int) and isinstance(goal, int) else None
    if volume_answer_ok(ans, n, goal):
        return _say(f"그렇지, '{_snip(ans)}'라 했으니 셈이 맞네. 다음 글에서는 {goal}자 안팎에 맞추어 쓰게나.",
                    _call("complete_lesson", lesson_id=lid,
                          summary=f"분량이 {'모자란' if short else '넘친'} 만큼({gap}자)을 스스로 셈함" if len(answers) == 1
                          else f"분량 셈을 어려워해 {len(answers)}번째 답에서 맞힘"))
    if len(answers) < 3:
        more = "모자라는가" if short else "넘치는가"
        return _say(f"음, 다시 셈해 보게. 자네 글은 {n}자이고 제시한 분량은 {goal}자일세. 몇 자가 {more}?" if len(answers) == 1 else
                    f"{goal}자와 {n}자의 차이가 얼마인지 셈해 보게. 그만큼이 자네가 {'더 쓸' if short else '줄일'} 분량일세.")
    return _say(f"괜찮네, 내가 셈해 주지. {gap}자쯤 {'더 써야' if short else '줄여야'} {goal}자에 맞네. 다음 글에서는 분량을 먼저 헤아리고 쓰게나.",
                _call("complete_lesson", lesson_id=lid, summary="분량 셈을 어려워해 모자란 글자 수를 정리해 줌"))


def _content_lesson_text(res):
    mat = (res.get("material") or [{}])[0]
    item = mat.get("item", "")
    label = {0: "하", 1: "중", 2: "상", 3: "최상"}.get(mat.get("score"), "")
    ev = [g for g in mat.get("근거", []) if g.get("인용") and g.get("인용") not in ("후보 없음",)]
    weak = [g for g in mat.get("근거", []) if g.get("판정") in ("무관", "구체적 아님", "언급 없음", "약함") or "약함" in str(g.get("판정", ""))]
    pick = (weak or ev or [{}])[0]
    crit = (mat.get("기준") or "").rstrip(".")
    txt = f"'{item}' 점수는 '{label}'일세. 이 항목은 '{crit}'를 본다네. "
    if pick.get("인용") or pick.get("이유"):
        where = f"{pick.get('문장')}번째 문장 " if pick.get("문장") else ""
        quote = f"'{pick['인용']}'" if pick.get("인용") and pick.get("인용") != "후보 없음" else ""
        why = (pick.get("이유") or "").strip().rstrip(".")
        why = f"평가에서는 {why}고 보았네. " if why.endswith("다") else (f"{why}. " if why else "")   # 평가 근거는 '~다'체라 하게체로 감싼다
        txt += (f"자네 글의 {where}{quote}을 보게. " if where or quote else "") + why
    q = {
        "사고의 창의성": "자네만이 할 수 있는 새로운 생각이 있다면 무엇이겠나? 남들과 다르게 이 문제를 바라본다면 어떻게 말해 보겠나?",
        "설명의 구체성": "그 부분에 구체적인 예나 까닭을 하나 붙인다면 무엇을 들겠나?",
        "주제의 명료성": "자네 글의 주제를 한 문장으로 말해 보겠나? 그리고 그 주제와 먼 문장은 어느 것이라 보나?",
        "프롬프트 독해력": "논제가 요구한 것 가운데 자네가 빠뜨린 것은 무엇이라 보나?",
        "구조의 일관성": "끊긴 두 문장 사이에 어떤 이음말을 넣으면 자연스럽겠나?",
        "문장 표현의 적절성": "같은 꼴로 시작하는 문장 하나를 다른 짜임으로 바꿔 써 보겠나?",
    }.get(item, "이 부분을 어떻게 고치면 좋을지 자네 생각을 말해 보게나.")
    return txt + q


# ---------------- 표현 스승 ----------------


def _sentence_with(essay, piece):
    for s in re.findall(r"[^.?!]+[.?!]?", essay):
        if piece in s:
            return s.strip()
    return ""


def _expression(history):
    ev = _tool_events(history)
    users = _users(history)
    start = _last(ev, "call_expression_teacher", ok=True)
    if start is None:
        return _say("훈장님께 돌아가시오.")
    si, _, _, res = start
    lid, item = res["lesson_id"], res["items"][0]
    essay = res.get("essay", "")
    look = [e for e in ev if e[0] > si and e[1] in ("spellcheck", "dict_lookup")]
    prev = [e for e in ev if e[1] == "complete_lesson" and "error" not in e[3] and e[0] < si]
    hi = "반갑소, 나는 표현 스승이오. "
    if prev:
        hi += ("훈장님께 들으니 앞 수업에서 애를 먹었다 하던데, 여기서는 천천히 함께 보겠소. " if _struggled(prev[-1][2].get("summary", ""))
               else "앞 수업을 잘 해냈다고 훈장님께 들었소. ")
    if not look:
        if item == "문법의 정확성":
            return _say(hi + "훈장님의 부탁으로 그대 글의 맞춤법과 문법을 살피러 왔소. 먼저 글을 꼼꼼히 검사해 보겠소.",
                        _call("spellcheck", target="essay"))
        return _say(hi + "오늘은 낱말을 알맞게 쓰는 법을 함께 보겠소. 먼저 사전부터 펼쳐 보겠소.",
                    _call("dict_lookup", word=_word_target(res, essay)["word"]))
    first = look[0]
    explain = _assistant_texts(history, after=first[0], speaker="expression")
    if not explain:
        if first[1] == "spellcheck" and not first[3].get("errors"):   # 고칠 것이 없는데 고쳐 쓰라 하면 같은 문장에 칭찬하게 된다
            return _say("검사해 보니 그대 글에서는 맞춤법이나 띄어쓰기 오류가 잡히지 않았소. 앞으로도 글을 다 쓰면 소리 내어 읽으며 "
                        "조사와 띄어쓰기를 한 번 더 살피는 버릇을 들이시구려. 이제 훈장님께 돌아가시오.",
                        _call("complete_lesson", lesson_id=lid, summary="검사에서 오류가 없어 살피는 버릇만 짚고 마침"))
        return _say(_explain(item, first, res, essay))
    ei = explain[0][0]
    student = [(j, u) for j, u in users if j > ei and not u.startswith("[")]
    if not student:
        return _say("고쳐 쓴 문장을 적어 보시구려.")
    sj, ans = student[-1]
    # 앞선 답마다: 모르겠다(검사 없이 힌트) 또는 고쳐 씀(검사 결과 오류가 남았나)
    misses = 0
    grammar = first[1] == "spellcheck"
    for (a, u), nxt in zip(student, student[1:] + [(len(history), "")]):
        if answer_kind(u) in ("unsure", "short") or (not grammar and answer_kind(u) in ("wrong", "partial")):
            misses += a != sj
        else:
            chk = [e for e in ev if a < e[0] < nxt[0] and e[1] == "spellcheck"]
            misses += bool(chk and chk[-1][3].get("errors")) and a != sj
    end = lambda txt, memo: _say(txt, _call("complete_lesson", lesson_id=lid, summary=memo))  # noqa: E731
    if not grammar and answer_kind(ans) in ("wrong", "partial"):   # 낱말을 바꾸지 않았거나 풀이를 베낌: 맞춤법 검사로는 못 가린다
        word = first[2].get("word", "")
        if misses == 0 and len(student) < 4:
            return _say(f"아직 '{word}'을(를) 알맞은 말로 바꾸지 못했구려. 그 자리에 들어갈 다른 낱말을 하나 골라 문장 전체를 다시 써 보시구려.")
        return end("괜찮소. 낱말을 고를 때는 사전 풀이와 문장의 뜻이 맞는지 견주어 보면 되오. 이 점만 기억하고 훈장님께 돌아가시오.",
                   "알맞은 낱말 고르기를 어려워해 고르는 법을 짚어 주고 마침")
    if answer_kind(ans) in ("unsure", "short"):
        if misses < 2 and len(student) < 4:
            if misses == 0:
                return _say("어렵지 않소. 위에서 보여 준 고친 말을 그대 문장에 그대로 옮겨 넣으면 되오. 천천히 다시 써 보시구려." if grammar else
                            "어렵지 않소. 사전 풀이와 그대 문장의 뜻이 맞는지만 견주어 보시오. 더 어울리는 쉬운 낱말 하나면 되오. 다시 써 보시구려.")
            errs = (_last(ev, "spellcheck")[3].get("errors") or []) if grammar else []   # [오류N]은 가장 최근 검사 결과의 번호
            return _say(f"그럼 이 한 곳만 보시오.\n- [오류{errs[0].get('번호', 1)}]: {errs[0].get('이유', '')}\n이것 하나만 바꾸어 다시 써 보시구려." if errs else
                        f"그럼 한 가지만 보시오. 문장에서 '{first[2].get('word', '')}' 자리에 비슷한 뜻의 다른 말을 넣어 소리 내어 읽어 보시오. "
                        "더 자연스러운 쪽으로 바꾸어 다시 써 보시구려.")
        return end("괜찮소. 바른 꼴은 위에 보여 준 그대로이니, 다음에 같은 곳을 만나면 꼭 떠올려 보시구려. 이제 훈장님께 돌아가시오." if grammar else
                   "괜찮소. 낱말을 고를 때는 사전 풀이와 문장의 뜻이 맞는지 견주어 보면 되오. 이제 훈장님께 돌아가시오.",
                   "고쳐 쓰기를 어려워해 바른 꼴을 짚어 주고 마침")
    chk = [e for e in ev if e[0] > sj and e[1] == "spellcheck"]
    if not chk:
        return _say("", _call("spellcheck", target="answer"))
    errs = chk[-1][3].get("errors") or []
    if not errs:
        memo = "한 번에 바르게 고쳐 씀" if misses == 0 else f"처음엔 어려워했으나 {len(student)}번째 답에서 바르게 고쳐 씀"
        return end("훌륭하오! 고친 문장에는 더 고칠 곳이 없소. 이렇게 하나씩 바로잡으면 글이 한결 깔끔해지오. 이제 훈장님께 돌아가시오.", memo)
    e = errs[0]
    if misses == 0 and len(student) < 4:
        return _say(f"아깝소. 아직 한 곳이 남았구려.\n- [오류{e.get('번호', 1)}]: {e.get('이유', '')}\n이 곳만 고쳐 한 번 더 써 보시구려.")
    return end(f"이번에도 한 곳이 남았구려.\n- [오류{e.get('번호', 1)}]: {e.get('이유', '')}\n바른 꼴은 이러하니, 다음엔 이 점을 꼭 기억하시구려. 이제 훈장님께 돌아가시오.",
               f"두 번 고쳐 써도 오류 {len(errs)}곳이 남아 바른 꼴을 보여 줌")


def _explain(item, look, res, essay):
    _, name, args, r = look
    if name == "spellcheck":
        errs = r.get("errors")   # 오류가 없으면 _expression 이 설명 없이 마친다
        # 틀린 말·문장은 옮겨 적지 않고 번호로만 가리킨다. 서버가 도구 결과에서 원문 그대로 채운다(fill.py)
        pts = [f"[오류{e.get('번호', i)}]: {e.get('이유', '')}" for i, e in enumerate(errs[:3], 1)]
        return ("그대 글에서 고칠 곳을 찾았소.\n" + "\n".join(f"- {p}" for p in pts) +
                f"\n그럼 이 문장을 직접 바르게 고쳐 써 보시구려: [오류{errs[0].get('번호', 1)} 문장]")
    items = r.get("items") or []
    word = args.get("word", "")
    d = f"사전에는 '{word}'이(가) \"{items[0]['definition']}\"라고 풀이되어 있소." if items else f"사전에서 '{word}'을(를) 찾아보았으나 딱 맞는 풀이가 없구려."
    t = _word_target(res, essay)
    sent = _sentence_with(essay, t["quote"]) or _sentence_with(essay, word)
    if t["repeat"]:
        head = f"그대는 '{word}'이라는 말을 여러 번 되풀이했구려. {d} 같은 말이 거듭되면 글이 단조로워지오. "
    else:
        head = f"{d} 그대 글의 '{t['quote']}'에서는 이 뜻과 잘 어울리지 않소. {t['why']}".rstrip() + " "
    tail = f"이 문장을 알맞은 낱말로 바꾸어 다시 써 보시구려: \"{sent}\"" if sent else "이 부분을 알맞은 낱말로 바꾸어 문장을 다시 써 보시구려."
    return head + tail


STOP = {"그리고", "하지만", "그래서", "때문에", "있습니다", "합니다", "있다", "한다", "우리", "것이다", "생각합니다", "생각한다", "그러나", "또한",
        "없다", "된다", "했다", "하는", "있는", "그것", "이것", "저는", "나는"}


def _stem(w):
    """낱말 끝의 조사를 뗀다(사전에서 찾고, 되풀이를 세려고)."""
    return re.sub(r"(에서|으로|은|는|이|가|을|를|의|에|로|과|와|도|만)$", "", w) if len(w) > 2 else w


def _word_target(res, essay):
    """낱말 수업에서 짚을 낱말. 평가 근거가 있으면 그것, 비었으면 글에서 가장 많이 되풀이한 낱말(평가 근거 빈칸 대비)."""
    mat = (res.get("material") or [{}])[0]
    g = next((g for g in mat.get("근거", []) if g.get("판정") == "단어 부적절"), None) or (mat.get("근거") or [{}])[0]
    if g.get("인용"):
        words = [_stem(w) for w in re.findall(r"[가-힣]{2,}", g["인용"])]
        words = [w for w in words if w not in STOP] or words or ["중요하다"]
        return {"word": (g.get("사전") or {}).get("낱말") or words[-1], "quote": g["인용"],
                "why": g.get("이유", ""), "repeat": g.get("판정") == "바꿀 수 있는 반복"}
    toks = [_stem(w) for w in re.findall(r"[가-힣]{2,}", essay)]
    toks = [w for w in toks if w not in STOP and len(w) >= 2]
    word = max(toks, key=toks.count) if toks else "중요하다"
    return {"word": word, "quote": word, "why": "", "repeat": toks.count(word) >= 3}


def decide(history, persona, tool_names):
    if persona == "expression":
        return _expression(history)
    return _hunjang(history)


# ---------------- 도식 정답지 목업(구성 스승 노트북 make_answer_key 의 llm 자리) ----------------
CLAIM_WORDS = ("생각한다", "생각합니다", "해야 한다", "해야 합니다", "필요하다", "필요합니다", "주장", "입장", "바람직")
CONCL_START = ("따라서", "그러므로", "결국", "이처럼", "그래서", "결론적으로", "요컨대")


def _label(text, n=18):
    t = re.sub(r"[.?!\"'“”‘’]+$", "", text.strip())
    if len(t) <= n:
        return t
    cut = t.rfind(" ", 0, n)
    return t[:cut if cut > 4 else n]


def mock_answer_key_json(prompt):
    body = prompt.split("[이번 글]")[-1]
    m = re.search(r"논제:\s*(.+)", body)
    topic = m.group(1).strip() if m else "논제"
    sents = [(int(a), b.strip()) for a, b in re.findall(r"^(\d+)\.\s+(.+)$", body, re.M)]
    if not sents:
        return "{}"
    claim = next((i for i, t in sents if any(w in t for w in CLAIM_WORDS)), sents[min(1, len(sents) - 1)][0] if len(sents) > 1 else sents[0][0])
    last_i, last_t = sents[-1]
    concl = last_i if (last_i != claim and last_t.startswith(CONCL_START)) else None
    nodes, used = [{"id": "n1", "role": "claim", "sentences": [claim], "label": _label(dict(sents)[claim]), "target": None}], set()
    used.add(nodes[0]["label"])
    k = 2
    for i, t in sents:
        if i in (claim, concl) or t.endswith("?") or len(nodes) >= 4:
            continue
        lab = _label(t)
        if lab in used or not lab:
            continue
        used.add(lab)
        nodes.append({"id": f"n{k}", "role": "evidence", "sentences": [i], "label": lab, "target": "n1"})
        k += 1
    if concl:
        lab = _label(last_t)
        if lab not in used:
            nodes.append({"id": f"n{k}", "role": "conclusion", "sentences": [concl], "label": lab, "target": None})
    return json.dumps({"problem": _label(topic, 14) + "?", "nodes": nodes}, ensure_ascii=False)
