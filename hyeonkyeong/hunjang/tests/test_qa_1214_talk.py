"""12/14 앱 QA 말 다듬기.
Q1 같은 맺음말이 한 세션에 7번('그렇게 글에 보태면 훨씬 단단해지겠네'), '몰라요' 답이 세션끼리 글자까지 같음.
Q2 학생 '말'을 따오다 잘림("과학 기술은 계속 발전할 것이다를…"). Q5 따온 말 뒤 조사("'…있다'을").
Q6 분량 수업이 질문 없이 끝나고 '잘 해냈구먼'(학생은 아무것도 안 함)."""
from qa1214_util import call, last_user, open_session, texts

from hunjang.fill import STOCK, TOPIC_CLOSE, fill_quotes, fix_josa, vary
from hunjang.graph import chat_fresh, repeated_sentences

CLOSE = "그렇게 글에 보태면 훨씬 단단해지겠네."


# ---------------- Q1 ----------------
def test_q1_closing_not_repeated_in_session():
    used, outs = [], []
    for k in range(5):
        t, _ = vary(f"자네가 말한 '답{k}', 바로 그것일세! {CLOSE} 이 공부는 여기까지 하세.", used, seed=3)
        outs.append(t)
        used.append(t)
    closes = [next(f for f in STOCK[0][1] if f in t) for t in outs]
    assert len(set(closes)) == 5                                   # 다섯 번 모두 다른 맺음말
    assert len({next(f for f in STOCK[4][1] if f in t) for t in outs[:4]}) == 4
    assert len({next(f for f in STOCK[5][1] if f in t) for t in outs[:4]}) == 4


def test_q1_topic_lesson_closing():
    t, _ = vary(f"바로 그것일세! {CLOSE}", [], topic_lesson=True)
    assert TOPIC_CLOSE in t and "보태면" not in t


def test_q1_dont_know_differs_between_essays():
    a = "괜찮네, 처음엔 다 어렵지. 질문을 좁혀 보세. 그 문장의 첫 낱말만 바꾼다면 무엇으로 시작하겠나?"
    assert vary(a, [], seed=0)[0] != vary(a, [], seed=1)[0]


def test_q1_sentence_repeat_anywhere_in_session():
    """바로 앞 말이 아니어도 세션 안에서 이미 한 문장(따옴표·상투어 아닌 15자 넘는 문장)이면 그 문장만 뺀다(12/15: 다시 뽑지 않음)."""
    said = "주장과 근거, 마무리가 어떻게 이어지는지 다음 글에서도 떠올려 보게."
    msgs = [{"role": "assistant", "content": said}, {"role": "user", "content": "네"}, {"role": "assistant", "content": "다른 말일세."},
            {"role": "user", "content": "네"}]
    assert repeated_sentences(f"좋네. {said}", msgs) == [said]

    class Same:
        temperature, seed = 0.3, 7

        def chat(self, *a, **k):
            return {"content": f"이제 다음으로 가세. {said}", "tool_calls": []}
    out = chat_fresh(Same(), [], [], {"messages": msgs}, "hunjang")
    assert out["resampled"] == 0 and out["content"] == "이제 다음으로 가세."   # 12/15 골든 B: 반복문장은 다시 뽑지 않고 그 문장만 뺀다


# ---------------- Q2 ----------------
def test_q2_clipped_student_words_filled():
    said = ["\"과학 기술은 계속 발전할 것이다\"를 \"앞으로도 과학 기술은 계속 발전할 것이다\"로 바꿨어요.",
            "학교가 전기 절약을 강제하는 건 반대예요. 강제하면 학생들이 억지로 하고 집에서는 안 지키기 때문이에요."]
    sents = [(15, "과학 기술은 계속 발전할 것이다."), (19, "앞으로도 과학 기술이 더 발전하면 좋겠다.")]
    out, ch = fill_quotes("옳거니, \"과학 기술은 계속 발전할 것이다를…\"면 충분하네.", sents, said)
    assert "\"과학 기술은 계속 발전할 것이다를 앞으로도 과학 기술은 계속 발전할 것이다로 바꿨어요\"면" in out and ch
    out, _ = fill_quotes("자네가 말한 '학교가 전기 절약을 강제하는 건…', 바로 그것일세!", sents, said)
    assert "'학교가 전기 절약을 강제하는 건 반대예요'," in out
    # 글 문장이 먼저다
    out, _ = fill_quotes("'과학 기술은 계속…'을 보게.", sents, said)
    assert "'과학 기술은 계속 발전할 것이다'을" in out


# ---------------- Q5 ----------------
def test_q5_josa_after_quote():
    assert fix_josa("그럼 자네 글의 2번째 문장 '옛날에는 … 연락할 수 있다'을 다시 보게.")[0].endswith("있다'를 다시 보게.")
    assert fix_josa("'책'를 보게")[0] == "'책'을 보게"
    assert fix_josa("'학교'으로 가세. '길'으로 가세. '산'로 가세.")[0] == "'학교'로 가세. '길'로 가세. '산'으로 가세."
    assert fix_josa("'바다'이 넓네. '강'가 길구먼.")[0] == "'바다'가 넓네. '강'이 길구먼."
    for keep in ("'문법'을(를) 보세.", "'좋다'이라는 말", "'정답'이다.", "'SNS'를 보게"):   # 건드리지 않는 꼴
        assert fix_josa(keep) == (keep, 0)


# ---------------- Q6 ----------------
VOL_SAY = "자네 글은 249자로, 제시한 800자보다 너무 짧구먼. 다음부터는 분량을 지켜 쓰는 연습을 하게나."


def test_q6_volume_asks_and_praises_only_after_answer():
    """실제 모델처럼 분량 훈수 한마디 뒤 바로 끝내려 해도, 서버가 끝내기를 빼고 질문을 붙인다."""
    rule = (lambda h, p: p == "hunjang" and h[-1]["role"] == "tool" and h[-1].get("name") == "teach_content",
            {"content": VOL_SAY, "tool_calls": [call("complete_lesson", lesson_id="L1", summary="분량이 맞지 않아 짧게 훈수만 함")]})
    rt, sid, r = open_session("sub_000037", [rule])
    lessons = [l["items"] for l in r["lesson_plan"]["lessons"]]
    assert lessons[0] == ["분량의 적절성"]
    r = rt.message(sid, "네, 배우겠습니다")
    said = texts(r)
    assert said[-1].startswith(VOL_SAY) and said[-1].endswith("그럼 800자에 맞추려면 몇 자쯤 더 써야 하겠나?")
    assert not any("잘 해냈" in t for t in said)
    assert rt._state(sid)["active_lesson"] == "L1"
    r = rt.message(sid, "몰라요")                                     # 엉뚱한 답에는 셈을 도와 다시 묻는다
    assert "다시 셈해 보게" in texts(r)[-1] and rt._state(sid)["active_lesson"] == "L1"
    r = rt.message(sid, "551자쯤 더 써야 해요")
    st = rt._state(sid)
    assert [d["lesson_id"] for d in st["done_lessons"]] == ["L1"] and st["done_lessons"][0]["student_turns"] == 2


def test_q6_server_takes_volume_answer_and_fixes_digits():
    """실제 모델(12/14 재현)은 맞는 답에도 '막연하구먼' 하며 되묻고, '800자'를 '8000자'로 썼다. 분량 답은 서버가 받는다."""
    from hunjang.fill import fill_volume
    out, ch = fill_volume("자네 글은 249자인데 제시한 800자보다 너무 짧구먼. 그럼 8000자에 맞추려면 몇 자쯤 더 써야겠나?",
                          {"글자수": 249, "제시분량": 800})
    assert "그럼 800자에 맞추려면" in out and ch == [("8000자", "800자")]
    vague = {"content": "'551자쯤 더 써야 해요'라, 방향은 옳네. 다만 아직 조금 막연하구먼.", "tool_calls": []}
    rt, sid, _ = open_session("sub_000037", [(lambda h, p: p == "hunjang" and h[-1]["role"] == "user" and "551자" in last_user(h), vague)])
    rt.message(sid, "네, 배우겠습니다")
    r = rt.message(sid, "551자쯤 더 써야 해요")
    assert "셈이 맞네" in texts(r)[0] and "막연" not in " ".join(texts(r))
    assert ("script", "hunjang") not in rt.llm.calls                       # 모델에 맡기지 않았다
    assert [d["lesson_id"] for d in rt._state(sid)["done_lessons"]] == ["L1"]
