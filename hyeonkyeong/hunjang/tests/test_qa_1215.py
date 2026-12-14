"""12/15 앱 QA 재검사(보고서 app/앱_QA_재검사_2026-12-15.md)에서 덜 고쳐졌거나 새로 나온 훈장님 문제 재현.
평가 JSON은 서버 sub_000046·048·049(GET으로만 받음). 모델 말은 앱 시험에서 실제 모델(hunjang-lora)이 한 말 그대로."""
from qa1214_util import call, last_user, open_session, texts

from hunjang import tools as T
from hunjang.fill import drop_inner_dupes, fix_josa, vary
from hunjang.graph import apply_rules, jane, structure_note


# ---------- B1: 세 번 못 고치고 끝날 때 표현 스승 마무리 (s_bc77143a) ----------
B1_END = "괜찮소. 오늘은 훈장님께 돌아가시오. 이 공부는 어려워했어도 끝까지 붙들었구려."


def _b1_rules():
    def expr(h, p):
        return p == "expression" and last_user(h) in ("글쿤요", "네 알겠어요", "ㅇㅇ")
    return [(expr, {"content": B1_END, "tool_calls": [call("complete_lesson", lesson_id="L1", summary="고쳐 쓰기를 어려워함")]})]


def test_b1_expression_closing_no_praise_all_forms_varied_reask():
    rt, sid, r = open_session("sub_000046", _b1_rules())
    rt.message(sid, "네, 배우겠습니다")
    asks = [texts(rt.message(sid, a), "expression")[-1] for a in ("글쿤요", "네 알겠어요")]
    assert asks[0] != asks[1]                                         # (c) 2·3번째 재촉이 같지 않다
    r = rt.message(sid, "ㅇㅇ")
    st = rt._state(sid)
    end = texts(r, "expression")[-1]
    assert [d["lesson_id"] for d in st["done_lessons"]] == ["L1"]
    assert "붙들었" not in end and "고쳐 쓰지 못했" in end          # (a) 사실과 다른 칭찬 대신 사실
    errs = st["spell_last"]["essay_errors"]
    assert errs and all(f"「{e['origin']}」→「{e['revised']}」" in end for e in errs)   # (b) 짚은 오류를 모두(목업 검사기는 1개)


def test_b1_closing_lists_all_three_errors():
    """앱 시험의 실제 검사 결과(오류 3개)로: 모델이 1개만 적어도 3개 모두 보인다."""
    from hunjang.graph import expr_giveup
    errs = [{"origin": "생각 한다.", "revised": "생각한다."}, {"origin": "않된다고", "revised": "안 된다고"},
            {"origin": "몇일", "revised": "며칠"}]
    t, note = expr_giveup(B1_END + " 바른 꼴은 「생각 한다.」→「생각한다.」이오.", {"spell_last": {"essay_errors": errs}})
    assert "붙들었" not in t and note["right_form_added"] == 3 and t.count("→") == 3
    assert t == ("괜찮소. 이번에는 고쳐 쓰지 못했구려. 오늘은 훈장님께 돌아가시오. "
                 "바른 꼴은 「생각 한다.」→「생각한다.」, 「않된다고」→「안 된다고」, 「몇일」→「며칠」이오.")


# ---------- Q4: 어순만 뒤집은 답, 잘못을 인정한 답 ----------
def test_q4_word_order_shuffle_is_weak():
    from qa1214_util import eval_of
    ev = eval_of("sub_000048")
    assert T.shuffled_only("동물원은 지킨다 멸종 위기 동물을", ev, "문장 표현의 적절성")
    assert not T.shuffled_only("멸종 위기 동물을 지키는 곳이 바로 동물원이다.", ev, "문장 표현의 적절성")


def test_q4_shuffle_not_passed_in_lesson():
    say = {"content": "옳거니, '동물원은 지킨다 멸종 위기 동물을'면 충분하네. 문장의 짜임을 새로 바꿔 놓았구먼. 이 항목은 이쯤에서 마치세.",
           "tool_calls": [call("complete_lesson", lesson_id="L1", summary="바로 스스로 답함")]}
    rt, sid, _ = open_session("sub_000048", [(lambda h, p: p == "hunjang" and h[-1]["role"] == "user"
                                              and "지킨다 멸종" in last_user(h), say)])
    rt.message(sid, "[선택] 문장 표현의 적절성")
    r = rt.message(sid, "동물원은 지킨다 멸종 위기 동물을")
    said = " ".join(texts(r))
    assert not rt._state(sid)["done_lessons"] and "충분하네" not in said and "풀이말" in said


def test_q4_admission_gets_acknowledged_not_praised():
    say = {"content": "'보상을 줘야 하는지 제 생각을 안 썼어요'라, 제법 쓸 만한 생각일세! 논제가 요구한 것을 제대로 짚었구먼.",
           "tool_calls": []}
    st, ev = _lesson_state("sub_000049", "프롬프트 독해력", ["보상을 줘야 하는지 제 생각을 안 썼어요"])
    t, calls, note = apply_rules(st, "hunjang", say["content"], [])
    assert "쓸 만한 생각" not in t and "옳게 짚었네" in t and t.rstrip().endswith("?") and note["judged"] == "잘못 인정"
    # 끝내려 해도 한 번은 고칠 방향을 묻는다
    t, calls, note = apply_rules(st, "hunjang", say["content"], [{"id": "c1", "name": "complete_lesson", "arguments": {"lesson_id": "L1"}}])
    assert not calls and "옳게 짚었네" in t


def _lesson_state(sub, item, answers, asked="질문일세?"):
    from qa1214_util import eval_of
    ev = eval_of(sub)
    msgs = [{"role": "user", "content": "[알림] 시작"},
            {"role": "assistant", "speaker": "hunjang", "content": "",
             "tool_calls": [{"id": "c0", "name": "teach_content", "arguments": {"lesson_id": "L1"}}]},
            {"role": "tool", "name": "teach_content", "tool_call_id": "c0", "content": "{}"},
            {"role": "assistant", "speaker": "hunjang", "content": asked}]
    for a in answers:
        msgs += [{"role": "user", "content": a}]
    st = {"eval_json": ev, "messages": msgs, "active_lesson": "L1", "done_lessons": [],
          "plan": {"mode": "required", "lessons": [{"lesson_id": "L1", "teacher": "hunjang", "items": [item], "status": "active"}]}}
    return st, ev


# ---------- N2: 맞는 답을 딴소리로, 엉뚱한 답에 '방향은 옳네' (s_19ea97d7 #14~#17) ----------
def test_n2_right_answer_not_treated_as_off():
    q = "자네 글의 1번째 문장 '과학 기술은 우리 생활을 많이 바꾸었다'를 다시 보게. 이것으로부터 무엇을 말하려 했는지 한 문장으로 말해 보겠나?"
    st, ev = _lesson_state("sub_000049", "글 구조의 완결성", ["과학이 좋다"], asked=q)
    model = "허허, 그 이야기는 잠시 접어 두세. 질문을 좁혀 보세. 논제 물음을 다시 보게. 무엇을 하라고 했는지 낱말 하나로 말해 보겠나?"
    t, _, note = apply_rules(st, "hunjang", model, [])
    assert "접어 두세" not in t and "'과학이 좋다'라, 그것이 자네가 말하려던 것이구먼" in t and note["judged"] == "맞는 답"


def test_n2_off_answer_to_topic_question_not_praised():
    q = "다만 논제는 '급식에 음식을 남기지 않는 학생에게 보상을 줘야 하는가?' 하고 물었네. 이 물음에 답하도록 그 생각을 한 문장으로 고쳐 본다면 어떻게 쓰겠나?"
    st, ev = _lesson_state("sub_000049", "글 구조의 완결성", ["과학이 좋다", "과학 기술이 생활을 바꿔서 좋다는 거요"], asked=q)
    model = "'과학 기술이 생활을 바꿔서 좋다는 거요'라, 방향은 옳네. 다만 아직 조금 막연하구먼."
    t, _, note = apply_rules(st, "hunjang", model, [])
    assert "방향은 옳네" not in t and "논제" in t and note["judged"] == "논제와 어긋남"


# ---------- Q5: 인용 뒤 '면' ----------
def test_q5_quote_then_myeon():
    assert fix_josa("옳거니, '동물원은 지킨다 멸종 위기 동물을'면 충분하네.")[0] == "옳거니, '동물원은 지킨다 멸종 위기 동물을'이라면 충분하네."
    assert fix_josa("옳거니, '나는 정말 신기하다고 느꼈다'면 충분하네.")[0] == "옳거니, '나는 정말 신기하다고 느꼈다'라면 충분하네."
    assert fix_josa("옳거니, '보상을 주자'면 충분하네.")[0] == "옳거니, '보상을 주자'라면 충분하네."
    assert fix_josa("그렇다면 '보상'이라면 좋겠네.")[1] == 0


# ---------- N3: '네가' → '자네가' ----------
def test_n3_jane():
    t = "이 가운데 문법의 정확성은 네가 어려워했던 항목이라 눈에 띄네."
    assert jane(t) == "이 가운데 문법의 정확성은 자네가 어려워했던 항목이라 눈에 띄네."
    assert jane("그네가 흔들리네.") == "그네가 흔들리네."
    st = {"messages": [{"role": "user", "content": "[알림] 재평가"}], "done_lessons": [{"lesson_id": "L1"}], "eval_json": {}}
    assert "자네가" in apply_rules(st, "hunjang", t, [])[0]


# ---------- N4: 한 말풍선 안의 같은 뜻 상투어 ----------
def test_n4_inner_duplicate():
    t = "'급식을 남기지 않으면 쓰레기가 준다'라, 아까보다 한결 또렷해졌네. 이것만 챙겨도 글이 한결 또렷해지네. 이 항목은 이만하면 되었네."
    out, dropped = drop_inner_dupes(t)
    assert dropped == ["이것만 챙겨도 글이 한결 또렷해지네."] and "이 항목은 이만하면 되었네." in out
    # 변주가 같은 말풍선의 다른 문장과 겹치는 꼴을 고르지 않는다
    for seed in range(12):
        v, _ = vary("'가'라, 아까보다 한결 또렷해졌네. 바로 그렇게 글에 보태면 훨씬 단단해지네.", [], seed=seed)
        assert "한결 또렷해지네" not in v


# ---------- N5: 도식 수업 뒤 구조 보정 까닭 ----------
def test_n5_structure_note():
    from qa1214_util import eval_of
    ev = eval_of("sub_000048")
    assert "문단 1개에 문장 44개" in structure_note({"eval_json": ev})
    assert structure_note({"eval_json": eval_of("sub_000049")}) == ""
    st = {"eval_json": ev, "done_lessons": [{"lesson_id": "L1"}], "active_lesson": "L2",
          "messages": [{"role": "user", "content": "[알림] 구성 스승 수업 끝: 유형=x, ending=done, 힌트 4번"}]}
    model = "이이 선생께 잘 배우고 왔는가? 도식으로 보니 글의 뼈대가 한눈에 들어오지? 주장과 근거, 마무리가 어떻게 이어지는지 다음 글에서도 떠올려 보게."
    t = apply_rules(st, "hunjang", model, [])[0]
    assert t.startswith("이이 선생께 잘 배우고 왔는가? 평가에서는 자네 글이 문단 1개에 문장 44개라")


# ---------- N7: 고친 글은 typed ----------
def test_n7_revision_is_typed():
    from qa1214_util import P, eval_of
    from hunjang.service import Runtime
    rt = Runtime(P, db_path=":memory:")
    ev = eval_of("sub_000046")
    s = rt.submit("stu_fix_20261214_hunjang", "seodang", "ocr", ev["논제"], ev["답안"]["text"], ev)
    r = rt.start(s["submission_id"])
    sid = r["session_id"]
    rt.sessions[sid]   # 세션이 있다
    st = rt._state(sid)
    rt.graph.update_state(rt._cfg(sid), {"phase": "revision_offered"})
    out = rt.revision(sid, ev["답안"]["text"].replace("생각 한다", "생각한다"), ev)
    new = rt.history.get(out["reeval_submission_id"]) if "reeval_submission_id" in out else None
    subs = [x for x in rt.history.list("stu_fix_20261214_hunjang")] if hasattr(rt.history, "list") else []
    got = new or next(x for x in subs if x.get("parent_id") == s["submission_id"])
    assert got["input_method"] == "typed"
    assert rt.history.get(s["submission_id"])["input_method"] == "ocr"


# ---------- 12/15 2차 재확인: Q4 도치문, N8 어순만 뒤집은 답을 딴소리로 (s_8f0e144e, sub_000056) ----------
def test_q4_inverted_sentence_not_passed():
    from qa1214_util import eval_of
    assert T.inverted("신기했다 로봇이 식판을 나르는 모습이")
    assert not T.inverted("로봇이 식판을 나르는 모습이 정말 신기했다.") and not T.inverted("신기했다, 로봇이 식판을 나르다니.")
    say = {"content": "'신기했다 로봇이 식판을 나르는 모습이'라, 제법 쓸 만한 생각일세! 같은 말을 되풀이하지 않고 새로운 모습을 그려냈구먼. "
                      "다음에 고쳐 쓸 때 꼭 살려 보게. 이 공부는 여기까지 하세.",
           "tool_calls": [call("complete_lesson", lesson_id="L1", summary="바로 스스로 답함")]}
    rt, sid, _ = open_session("sub_000056", [(lambda h, p: p == "hunjang" and h[-1]["role"] == "user"
                                              and "로봇이 식판" in last_user(h), say)])
    rt.message(sid, "네, 배우겠습니다")
    r = rt.message(sid, "신기했다 로봇이 식판을 나르는 모습이")
    said = " ".join(texts(r))
    assert not rt._state(sid)["done_lessons"] and "쓸 만한 생각" not in said and "풀이말" in said


def test_n8_shuffled_target_is_word_order_not_off_topic():
    q = "자네 글의 1번째 문장 '과학 기술은 우리 생활을 많이 바꾸었다'를 다시 보게. 이 문장을 첫머리로 삼았을 때 좋은 점과 나쁜 점을 함께 말해 보겠나?"
    st, ev = _lesson_state("sub_000056", "글 구조의 완결성", ["바꾸었다 과학 기술은 우리 생활을 많이"], asked=q)
    model = "허허, 그 이야기는 잠시 접어 두세. 범위를 줄여 보세. 논제부터 다시 보게. 무엇을 하라고 했는지 낱말 하나로 말해 보겠나?"
    t, _, note = apply_rules(st, "hunjang", model, [])
    assert "접어 두세" not in t and "낱말 차례만 바꾸면" in t and "자네 말로 답해 보게" in t and note["judged"] == "어순만 바꿈"


def test_n9_answer_key_failure_is_logged(caplog):
    """12/15 2차 N9: 도식 정답지 실패 까닭이 메모리 상태에만 있었다. 로그에 남긴다."""
    import logging
    from qa1214_util import P, eval_of
    from hunjang import diagram_templates as dt
    from hunjang.service import Runtime
    rt = Runtime(P, db_path=":memory:")
    rt.make_answer_key = lambda topic, sents: ({"type": dt.UNDECIDABLE, "type_reason": "주제와 무관해 구조를 찾을 수 없음", "nodes": []}, {"tries": 1})
    st = {"eval_json": eval_of("sub_000056"), "session_id": "s_test", "submission_id": "sub_000056"}
    with caplog.at_level(logging.WARNING, logger="hunjang"):
        res, upd, _ = T.t_make_diagram_answer_key({}, st, rt)
    assert res["ok"] is False and upd["answer_key_failed"]
    assert "판정 불가" in caplog.text and "s_test" in caplog.text and "주제와 무관" in caplog.text


def test_n9_serving_uses_diagram_prompt_v2(monkeypatch):
    """12/15 N9: v1은 '주제와 무관하면 판정 불가'라 논제와 어긋난 글(049·056)의 도식 수업이 빠졌다(056 v1 실제 호출로 확인).
    서비스(serving_4090.yaml)는 v2를 쓰고, v2는 논제와 무관해도 답안 짜임으로 판정한다. 판(champion) params는 그대로."""
    from hunjang import config, diagram_key
    monkeypatch.setenv("HUNJANG_OVERRIDES", str(config.ROOT / "serving_4090.yaml"))
    p = config.load_params()
    assert diagram_key.settings(p)["프롬프트"] == "v4"   # 12/15 골든 B G14 뒤 v3, G12 뒤 v4(v2 문구는 그대로 들어 있음)
    for v in ("v2", "v3", "v4"):
        txt = config.load_prompt("diagram_key", v)
        assert "논제와 무관한 답안이어도 답안 자체의 짜임으로 판정한다" in txt and "주제와 무관하거나" not in txt and "{TEMPLATES}" in txt
    monkeypatch.delenv("HUNJANG_OVERRIDES")
    assert diagram_key.settings(config.load_params())["프롬프트"] == "v1"   # 저장소 기본(판)은 그대로


def test_b1_no_giveup_words_when_essay_had_no_errors():
    """골든 B(G16, 12/15 로컬): 검사해 보니 오류가 없어 끝내는데 '이번에는 고쳐 쓰지 못했구려'가 붙었다(a19b777 회귀)."""
    rt, sid, r = open_session("sub_000048")   # 오류 없는 글(목업 검사기)
    st = rt._state(sid)
    st2 = dict(st, active_lesson="L9", spell_last={"lesson": "L9", "target": "essay", "errors": [], "all_errors": [], "essay_errors": []},
               plan={"lessons": [{"lesson_id": "L9", "teacher": "expression", "items": ["문법의 정확성"], "status": "active"}]})
    said = "검사해 보니 그대 글에서는 맞춤법이나 띄어쓰기 오류가 잡히지 않았소. 이제 훈장님께 돌아가시오."
    t, _, _ = apply_rules(st2, "expression", said, [{"id": "c1", "name": "complete_lesson", "arguments": {"lesson_id": "L9"}}])
    assert t == said
