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
                return _say(txt, _call("complete_lesson", lesson_id=lid, summary="도식으로 글의 짜임을 살펴봄"))
            return _say("구성 스승과의 공부를 마저 마치고 오게나.")
        if name == "teach_content":
            taught = _assistant_texts(history, after=i, speaker="hunjang")
            if not taught:
                if res.get("items") == ["분량의 적절성"]:
                    n, goal = res.get("글자수"), res.get("제시분량")
                    how = "짧구먼" if n and goal and n < goal else "길구먼"
                    return _say(f"자네 글은 {n}자로, 제시한 {goal}자보다 너무 {how}. 다음부터는 분량을 지켜 쓰는 연습을 하게나.",
                                _call("complete_lesson", lesson_id=lid, summary="분량을 지켜 쓰기"))
                return _say(_content_lesson_text(res))
            student = [(j, u) for j, u in users if j > taught[0][0] and not u.startswith("[")]
            if student:
                ans = student[-1][1]
                hinted = any("실마리" in m["content"] for _, m in taught)
                if not hinted and (len(ans) < 6 or any(w in ans for w in ("모르", "힌트", "어렵"))):
                    crit = ((res.get("material") or [{}])[0].get("기준") or "").rstrip(".")
                    return _say(f"괜찮네, 처음엔 다 어렵지. 실마리를 하나 주지. 이 항목은 '{crit}'를 보네. 이것을 떠올리며 다시 한번 말해 보겠나?")
                fb = ("좋은 생각일세! 바로 그런 방향으로 글을 보태면 훨씬 단단해지네. " if len(ans) >= 15
                      else "음, 조금 짧구먼. 다음에는 왜 그렇게 생각하는지까지 한 문장 더 붙여 보게. ")
                return _say(fb + "이 공부는 여기까지 하세.",
                            _call("complete_lesson", lesson_id=lid, summary=f"{', '.join(res.get('items', []))} 보완 방향을 스스로 말해 봄"))
            return _say("천천히 생각해 보고 답해 주게나.")

    nxt = next((l for l in lessons if l["lesson_id"] not in done), None)
    after_expr = _last(ev, "complete_lesson", ok=True)
    lead = ""
    if after_expr and history and history[-1]["role"] == "tool" and ev[-1][1] == "complete_lesson":
        lead = "수고했네. "

    if nxt is None:
        if not _last(ev, "recommend_revision", ok=True):
            n = len(lessons)
            msg = (f"{lead}오늘 수업은 모두 마쳤네({n}가지를 공부했구먼). " if n else f"{lead}그래, 알겠네. ")
            msg += "배운 것을 살려 자네 글을 한번 고쳐 보면 어떻겠나? 억지로 할 것은 없으니, 고치지 않고 서당을 나가도 괜찮네."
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
            return _say("도식을 그리기가 쉽지 않구먼. 짜임 공부는 내가 직접 해 주겠네.", _call("teach_content", lesson_id=lid))
        return _say(f"{lead}다음은 '{items}'일세. 구성 스승께 보여 드리려면 자네 글을 도식으로 옮겨야 하니 잠시 기다리게.",
                    _call("make_diagram_answer_key"))
    if t == "manuscript":
        mk = _last(ev, "call_manuscript_teacher")
        if mk:
            return _say("원고지 스승은 아직 자리를 비우셨구먼. 이번엔 내가 직접 짚어 주겠네.", _call("teach_content", lesson_id=lid))
        return _say(f"{lead}'{items}'은(는) 원고지 스승 몫일세.", _call("call_manuscript_teacher", lesson_id=lid))
    return _say(f"{lead}이번 '{items}'은(는) 내가 직접 가르치겠네.", _call("teach_content", lesson_id=lid))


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
        txt += f"자네 글의 {where}{quote}을 보게. {pick.get('이유', '')} "
    q = {
        "사고의 창의성": "자네만이 할 수 있는 새로운 생각이 있다면 무엇이겠나? 남들과 다르게 이 문제를 바라본다면 어떻게 말해 보겠나?",
        "설명의 구체성": "그 부분에 구체적인 예나 까닭을 하나 붙인다면 무엇을 들겠나?",
        "주제의 명료성": "자네 글의 주제를 한 문장으로 말해 보겠나? 그리고 그 주제와 먼 문장은 어느 것인가?",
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
    if not look:
        if item == "문법의 정확성":
            return _say("반갑소, 나는 표현 스승이오. 훈장님의 부탁으로 그대 글의 맞춤법과 문법을 살피러 왔소. 먼저 글을 꼼꼼히 검사해 보겠소.",
                        _call("spellcheck", target="essay"))
        mat = (res.get("material") or [{}])[0]
        g = next((g for g in mat.get("근거", []) if g.get("판정") == "단어 부적절"), None) or (mat.get("근거") or [{}])[0]
        quote_words = (g.get("인용") or "").split()
        word = (g.get("사전") or {}).get("낱말") or (quote_words[-1] if quote_words else "")
        return _say("반갑소, 나는 표현 스승이오. 오늘은 낱말을 알맞게 쓰는 법을 함께 보겠소. 먼저 사전부터 펼쳐 보겠소.",
                    _call("dict_lookup", word=word or "중요하다"))
    first = look[0]
    explain = _assistant_texts(history, after=first[0], speaker="expression")
    if not explain:
        return _say(_explain(item, first, res, essay))
    ei = explain[0][0]
    student = [(j, u) for j, u in users if j > ei and not u.startswith("[")]
    if not student:
        return _say("고쳐 쓴 문장을 적어 보시구려.")
    sj, ans = student[-1]
    chk = [e for e in ev if e[0] > sj and e[1] == "spellcheck"]
    if not chk:
        return _say("", _call("spellcheck", target="answer"))
    errs = chk[-1][3].get("errors") or []
    if errs:
        e = errs[0]
        fb = (f"아깝소. 아직 「{e['origin']}」→「{e['revised']}」 한 곳이 남았구려. {e.get('이유', '')} "
              "이 점만 기억하면 되오. 이제 훈장님께 돌려보내 드리겠소.")
    else:
        fb = "훌륭하오! 고친 문장에는 더 고칠 곳이 없소. 이렇게 하나씩 바로잡으면 글이 한결 깔끔해지오. 이제 훈장님께 돌아가시오."
    return _say(fb, _call("complete_lesson", lesson_id=lid, summary=f"{item}: 스스로 고쳐 써 봄"))


def _explain(item, look, res, essay):
    _, name, args, r = look
    if name == "spellcheck":
        errs = r.get("errors") or []
        if not errs:
            mat = (res.get("material") or [{}])[0]
            g = (mat.get("근거") or [{}])[0]
            return (f"검사기로는 큰 오류가 잡히지 않았소. 다만 평가에서는 '{g.get('인용', '')}'을(를) 짚었구려. {g.get('이유', '')} "
                    "이 문장을 바르게 고쳐 써 보시구려.")
        pts = []
        for e in errs[:3]:
            pts.append(f"「{e['origin']}」→「{e['revised']}」: {e.get('이유', '')}")
        sent = _sentence_with(essay, errs[0]["origin"]) or errs[0]["origin"]
        return ("그대 글에서 고칠 곳을 찾았소.\n" + "\n".join(f"- {p}" for p in pts) +
                f"\n그럼 이 문장을 직접 바르게 고쳐 써 보시구려: \"{sent}\"")
    items = r.get("items") or []
    word = args.get("word", "")
    d = f"사전에는 '{word}'이(가) \"{items[0]['definition']}\"라고 풀이되어 있소." if items else f"사전에서 '{word}'을(를) 찾아보았으나 딱 맞는 풀이가 없구려."
    mat = (res.get("material") or [{}])[0]
    g = next((g for g in mat.get("근거", []) if g.get("판정") == "단어 부적절"), None) or (mat.get("근거") or [{}])[0]
    sent = _sentence_with(essay, g.get("인용") or word) if (g.get("인용") or word) else ""
    if g.get("판정") == "바꿀 수 있는 반복":
        head = f"그대는 '{g.get('인용')}'이라는 말을 여러 번 되풀이했구려. {d} 같은 말이 거듭되면 글이 단조로워지오. "
    else:
        head = f"{d} 그대 글의 '{g.get('인용', '')}'에서는 이 뜻과 잘 어울리지 않소. {g.get('이유', '')} "
    tail = f"이 문장을 알맞은 낱말로 바꾸어 다시 써 보시구려: \"{sent}\"" if sent else "이 부분을 알맞은 낱말로 바꾸어 문장을 다시 써 보시구려."
    return head + tail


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
