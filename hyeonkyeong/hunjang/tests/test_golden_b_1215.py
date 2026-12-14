"""골든 B v2 빨간불(12/15 서버 실행, 골든_hunjang-v1_v5_openai_1215_004832.json) 재현.
말은 그 실행에서 실제 모델(hunjang-lora)과 바른 API가 낸 것 그대로."""
from golden_runner import ERR_LINE, check_case  # noqa: F401
from hunjang import graph, tools as T
from hunjang.graph import apply_rules, chat_fresh, odd_error_phrase

API_WHY = ["앞말 '발생시킬'은 동사 '발생시키다'의 활용형이고 뒷말 '수도'는 의존 명사 '수'에 조사 '도'가 붙은 말이라 띄어 씁니다.",
           "'플랜카드들이'는 사전에 없는 말이라 문맥으로 판정한 결과 오타로 보여 '플래카드들이'로 적습니다.",
           "'겠습니다.'는 '하겠다'가 줄어든 말이라 앞말 '절약해야'에 붙여 씁니다."]
REAL_BAD = ["'-되다' 서술어는 목적어를 가질 수 없습니다. 앞말이 그 일을 당하는 쪽이면 주격 조사(이/가)로 쓰거나, 서술어를 '-하다'로 바꿔 주어를 따로 둡니다(국립국어원 공공언어 바로 쓰기, 주어와 서술어의 호응).",
            "'플랜카드들이'는 사전에 없는 말이라 문맥으로 판정한 결과 오타로 보여 '플래카드들이'로 적습니다.",
            "'던'은 '지난 일을 나타내는 어미', '든'은 '일의 내용을 가리지 않음을 나타내는 어미'입니다. 이 자리의 '던'이 어느 뜻으로 쓰였는지 문맥으로 판정한 결과 '일의 내용을 가리지 않음을 나타내는 어미'의 뜻이라 '든'으로 적습니다."]


# ---------- 말투_섞임_없음 (G12·G16·G23·G28·G29): 바른 API 까닭 풀이의 합쇼체 ----------
def test_api_reason_has_no_hapsyo_ending():
    out = [T.noun_end(w) for w in API_WHY + REAL_BAD]
    assert out[0].endswith("띄어 씀.") and out[1].endswith("'플래카드들이'로 적음.")
    assert out[2] == "'겠습니다.'는 '하겠다'가 줄어든 말이라 앞말 '절약해야'에 붙여 씀."   # 따온 말 안은 그대로
    assert out[3] == ("'-되다' 서술어는 목적어를 가질 수 없음. 앞말이 그 일을 당하는 쪽이면 주격 조사(이/가)로 쓰거나, "
                      "서술어를 '-하다'로 바꿔 주어를 따로 둠(국립국어원 공공언어 바로 쓰기, 주어와 서술어의 호응).")
    from golden_runner import CASUAL, QUOTE_RE
    assert all(CASUAL.search(QUOTE_RE.sub("", w)) for w in REAL_BAD)          # 서버 골든 B가 잡은 줄
    assert not any(CASUAL.search(QUOTE_RE.sub("", w)) for w in out)


def test_spellcheck_tool_reason_and_rest(monkeypatch):
    errs = [{"origin": f"말{i}수", "revised": f"말{i} 수", "category": "SPACING", "이유": API_WHY[0], "sentence": 0} for i in range(14)]
    monkeypatch.setattr(T.korean_tools, "spellcheck", lambda text, mode: {"ok": True, "errors": errs, "backend": "bareun"})
    from qa1214_util import P, eval_of

    class RT:
        params = P
    st = {"eval_json": eval_of("sub_000046"), "active_lesson": "L1"}
    r, upd, _ = T.t_spellcheck({"target": "essay"}, st, RT())
    assert len(r["errors"]) == 12 and [x["origin"] for x in r["나머지_오류"]] == ["말12수", "말13수"]   # G11 '지어낸 교정'은 13번째 오류였다
    assert all(e["이유"].endswith("띄어 씀.") for e in upd["spell_last"]["all_errors"])


# ---------- 반복_없음 G19·G11: '끝까지 붙들었구먼' 돌아보는 말 ----------
def _st(done):
    return {"messages": [{"role": "user", "content": "[알림]"}], "eval_json": {}, "done_lessons": done}


def test_hold_on_praise_replaced_and_varied():
    done = [{"lesson_id": "L1", "items": ["문법의 정확성"], "teacher": "expression", "student_turns": 2, "rewrote": True},
            {"lesson_id": "L2", "items": ["구조의 일관성"], "teacher": "hunjang", "student_turns": 3}]
    said = []
    for k in (1, 2):
        t = f"앞의 '{done[k - 1]['items'][0]}' 공부는 어려워했어도 끝까지 붙들었구먼. 이번 '사고의 창의성'은 내가 직접 가르치겠네."
        out, _, note = apply_rules(_st(done[:k]), "hunjang", t, [])
        assert "붙들었" not in out and note.get("hold_on_fixed")
        said.append(out.split(".")[0])
    assert said[0] != said[1].replace("구조의 일관성", "문법의 정확성")   # 차례마다 꼴이 다르다
    t, _, _ = apply_rules(_st(done[:1]), "expression", "반갑소, 나는 표현 스승이오. 앞 수업을 어려워했어도 끝까지 붙들었구먼. 오늘은 낱말을 보겠소.", [])
    assert t == "반갑소, 나는 표현 스승이오. 앞 수업 이야기는 훈장님께 들었소. 오늘은 낱말을 보겠소."


def test_odd_error_phrase():
    assert odd_error_phrase("이번에도 '발생시킬수도'에서 오류가구려.\n- 「발생시킬수도」→「발생시킬 수도」") == \
        "이번에도 '발생시킬수도'가 그대로 남았구려.\n- 「발생시킬수도」→「발생시킬 수도」"
    assert odd_error_phrase("이번에도 '파괴할 것'에서 오류가구려.").startswith("이번에도 '파괴할 것'이 그대로")


# ---------- 반복_없음 G11 체크: 남은 오류 줄을 다시 보이는 것은 되풀이가 아니다 ----------
def test_repeat_check_ignores_server_error_lines():
    """main G11: 두 수업에서 '아깝소. 아직 한 곳이 남았구려.' 틀이 같고 오류 줄만 달라 되풀이로 잡혔다.
    체크는 서버가 붙인 오류 줄을 빼고 견주고, 틀 문장은 세션 안에서 바꿔 쓴다(fill.vary)."""
    from hunjang.fill import vary as v
    l1 = "- 「발생시킬수도」→「발생시킬 수도」: 앞말 '발생시킬'은 동사 '발생시키다'의 활용형이라 띄어 씀."
    a = f"아깝소. 아직 한 곳이 남았구려.\n{l1}\n이 곳만 고쳐 한 번 더 써 보시구려."
    assert ERR_LINE.sub("", a) == "아깝소. 아직 한 곳이 남았구려.\n이 곳만 고쳐 한 번 더 써 보시구려."
    b, n = v("아깝소. 아직 한 곳이 남았구려.\n- 「파괴할수도」→「파괴할 수도」: …\n이 곳만 고쳐 한 번 더 써 보시구려.", [a], seed=0)
    assert n == 1 and ERR_LINE.sub("", b) != ERR_LINE.sub("", a)


# ---------- 다시뽑기: 틀 문장 되풀이에 다시 뽑지 않는다 ----------
def test_repeated_frame_sentence_not_resampled():
    msgs = [{"role": "assistant", "content": "먼저 '문법의 정확성'부터 보세. 이건 표현 스승께서 잘 가르치시니 그분을 모셔 오겠네."},
            {"role": "user", "content": "네"}]

    class Same:
        temperature, seed, calls = 0.3, 7, 0

        def chat(self, *a, **k):
            Same.calls += 1
            return {"content": "먼저 '단어 사용의 적절성'부터 보세. 이건 표현 스승께서 잘 가르치시니 그분을 모셔 오겠네.", "tool_calls": []}
    out = chat_fresh(Same(), [], [], {"messages": msgs}, "hunjang")
    assert Same.calls == 1 and out["resampled"] == 0 and out["content"] == "먼저 '단어 사용의 적절성'부터 보세."
    # 물음 문장은 되풀이여도 빼지 않는다
    msgs2 = [{"role": "assistant", "content": "그것을 자네 글에 넣는다면 어떤 문장이 되겠나?"}, {"role": "user", "content": "네"}]
    Same.chat = lambda self, *a, **k: {"content": "좋네. 그것을 자네 글에 넣는다면 어떤 문장이 되겠나?", "tool_calls": []}
    assert chat_fresh(Same(), [], [], {"messages": msgs2}, "hunjang")["content"].endswith("되겠나?")
    assert graph.repeated_sentences("좋네. 그것을 자네 글에 넣는다면 어떤 문장이 되겠나?", msgs2)
