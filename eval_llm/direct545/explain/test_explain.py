"""설명 모듈 검사(인터넷·API 없이). 사용: python -X utf8 direct545/explain/test_explain.py"""
import json

from explain import ExplainError, explain_scores, response_schema, system_prompt, user_message, validate

S = [(1, "나는 학교에 cctv를 설치해야 한다고 생각한다."), (2, "왜냐하면 학교폭력이 줄어들기 때문이다."),
     (3, "그리고 급식이 맛있다.")]
SC = {"org_essay": 2, "con_clearance": 1, "exp_vocab": 3, "exp_grammar": 1}


ONE = {"한줄평": {"표현": "a", "구성": "b", "내용": "c", "전반": "d"}}


class FakeExplainer:
    """정해 둔 응답을 차례로 돌려준다."""
    name = "claude"

    def __init__(self, answers): self.answers = list(answers); self.seen = []
    def ask(self, system, messages, schema):
        self.seen.append(messages[-1]["content"])
        return json.dumps(self.answers.pop(0), ensure_ascii=False), [], {"usage": {}}


def ok_item(code, n, q, word="", better=""):
    return {"code": code, "findings": [{"sentence": n, "quote": q, "problem": "p", "word": word, "better": better}], "summary": "s"}


def main():
    codes = [c for c in SC if c != "exp_grammar"]
    sp = system_prompt(codes)
    assert "{RUBRIC}" not in sp and "[글 구조의 완결성]" in sp and "[문법의 정확성]" not in sp
    assert "[3] 그리고 급식이 맛있다." in user_message("논제", S, {c: SC[c] for c in codes})
    json.dumps(response_schema(codes))

    good = {**ONE, "items": [ok_item("org_essay", 0, ""), ok_item("con_clearance", 3, "급식이 맛있다"),
                      {"code": "exp_vocab", "findings": [], "summary": "좋아요"}]}
    sc3 = {c: SC[c] for c in codes}
    _, p = validate(good, S, sc3); assert p == [], p
    # 띄어쓰기만 다른 인용은 통과(공백 정규화), 글자가 다르면 실패
    _, p = validate({**ONE, "items": [ok_item("org_essay", 0, ""), ok_item("con_clearance", 3, "급식이  맛있다"),
                               {"code": "exp_vocab", "findings": [], "summary": "좋아요"}]}, S, sc3); assert p == [], p
    bad = {**ONE, "items": [ok_item("org_essay", 1, "CCTV를"), ok_item("exp_vocab", 1, "학교에"),
                     ok_item("con_clearance", 9, "x")]}
    _, p = validate(bad, S, sc3)
    assert any("글자 그대로" in x for x in p) and any("3점인데" in x for x in p) and any("9이 글에 없다" in x for x in p), p

    # 문법은 Claude에게 보내지 않고 바른 API 결과로 채운다. 나머지는 틀리면 문제 목록을 주고 다시 받는다
    text = " ".join(t for _, t in S)
    off = text.index("cctv를")
    spell = {"ok": True, "notes": [], "errors": [
        {"offset": off, "origin": "cctv를", "revised": "CCTV를", "category": "STANDARD", "이유": "로마자 약어는 대문자로 써요.", "규정": "R1"},
        {"offset": text.index("줄어들기"), "origin": "줄어들기", "revised": "줄어들기", "category": "SPACING", "이유": "", "규정": ""}]}
    fake = FakeExplainer([bad, good])
    out, meta = explain_scores("논제", S, SC, text=text, spell=spell, explainer=fake)
    assert meta["tries"] == 2 and "글자 그대로" in fake.seen[1]
    설명할 = fake.seen[0].split("[채점 결과]")[1].split("[참고 점수]")[0]
    assert "exp_grammar" not in 설명할 and "문법의 정확성" not in 설명할, "문법 설명이 Claude에게 갔다"
    assert "줄어들기" not in fake.seen[0].split("[참고 점수]")[1] and "SPACING" not in fake.seen[0], "바른 API 결과가 Claude에게 갔다"
    assert [i["code"] for i in out["items"]] == list(SC)
    g = out["items"][-1]
    assert g["source"] == "bareun" and g["score"] == 1 and [f["sentence"] for f in g["findings"]] == [1, 2], g
    assert "CCTV를" in g["findings"][0]["problem"] and "대문자" in g["findings"][0]["problem"] and g["findings"][0]["rule"] == "R1"
    assert out["items"][1]["source"] == "claude" and out["items"][1]["findings"][0]["sentence"] == 3
    # API 실패: 점수는 그대로, 틀린 곳은 보여 주지 않는다(Claude로 대신하지 않는다)
    out, meta = explain_scores("논제", S, {"exp_grammar": 2}, text=text, spell={"ok": False, "errors": [], "notes": ["실패"]},
                               explainer=FakeExplainer([]))
    assert out["items"][0]["api_ok"] is False and out["items"][0]["findings"] == [] and out["items"][0]["score"] == 2
    try:
        explain_scores("논제", S, {c: SC[c] for c in codes}, explainer=FakeExplainer([bad] * 4)); raise AssertionError
    except ExplainError as e:
        assert e.problems
    out, _ = explain_scores("논제", S, SC, text=text, spell=spell, backend="mock"); assert len(out["items"]) == 4
    # 단어: 사전에 없는 형태(활용형)면 다시 쓰게 하고, 뜻풀이를 준 뒤 한 번 더 받아 사전 원문을 붙인다
    S2 = [(1, "아버지는 작은 회사를 올렸다."), (2, "그래서 기뻤다.")]
    t2 = " ".join(t for _, t in S2)
    v1 = {**ONE, "items": [ok_item("exp_vocab", 1, "회사를 올렸다", "올렸다", "설립하다")]}
    v2 = {**ONE, "items": [ok_item("exp_vocab", 1, "회사를 올렸다", "올리다", "설립하다")]}
    fake = FakeExplainer([v1, v2, v2])
    out, meta = explain_scores("논제", S2, {"exp_vocab": 1}, text=t2, explainer=fake)
    assert meta["tries"] == 3 and "표제어에 없다" in fake.seen[1] and "한국어기초사전 뜻풀이" in fake.seen[2], fake.seen
    f = out["items"][0]["findings"][0]
    assert out["items"][0]["source"] == "claude+krdict" and f["count_in_essay"] == 1
    assert f["dictionary"]["설립하다"][0]["definition"].startswith("단체나 기관") and f["dictionary"]["올리다"], f
    # 단어 3점이면 사전 확인 호출이 없다
    fake = FakeExplainer([{**ONE, "items": [{"code": "exp_vocab", "findings": [], "summary": "좋아요"}]}])
    out, meta = explain_scores("논제", S2, {"exp_vocab": 3}, text=t2, explainer=fake); assert meta["tries"] == 1
    # v2: 3점 항목은 잘한 근거(strengths) 1~2개. 단어 사용은 summary만, 2점 이하는 비운다
    sc4 = {"org_essay": 3, "con_clearance": 3, "exp_vocab": 3, "con_prompt": 2}
    def s3(code, n, q): return {"code": code, "findings": [], "strengths": [{"sentence": n, "quote": q, "good": "g"}], "summary": "s"}
    vocab3 = {"code": "exp_vocab", "findings": [], "strengths": [], "summary": "좋아요"}
    good4 = {**ONE, "items": [s3("org_essay", 0, ""), s3("con_clearance", 1, "cctv를 설치해야 한다고"), vocab3,
                       {**ok_item("con_prompt", 2, "학교폭력이 줄어들기"), "strengths": []}]}
    out, p = validate(good4, S, sc4); assert p == [], p
    assert out["items"][1]["strengths"][0]["sentence"] == 1 and out["items"][3]["strengths"] == []
    bad4 = {**ONE, "items": [{"code": "org_essay", "findings": [], "strengths": [], "summary": "s"},          # 3점인데 근거 없음
                      s3("con_clearance", 1, "CCTV를 설치"),                                          # 인용이 글자 그대로 아님
                      {**vocab3, "strengths": [{"sentence": 1, "quote": "학교에", "good": "g"}]},      # 단어 사용은 비운다
                      {**ok_item("con_prompt", 2, "학교폭력이"), "strengths": [{"sentence": 2, "quote": "학교폭력이", "good": "g"}]}]}
    _, p = validate(bad4, S, sc4)
    assert any("org_essay: 3점이면 strengths가 1~2개" in x for x in p), p
    assert any("con_clearance 잘한 점 1" in x and "글자 그대로" in x for x in p), p
    assert any("단어 사용 항목은 strengths를 비운다" in x for x in p) and any("2점 항목은 strengths를 비운다" in x for x in p), p
    fake = FakeExplainer([bad4, good4])
    out, meta = explain_scores("논제", S, {**sc4, "exp_grammar": 3}, text=text, spell=spell, explainer=fake)
    assert meta["tries"] == 2 and "잘한 점" in fake.seen[1]
    assert out["items"][0]["strengths"][0]["good"] == "g" and out["items"][-1]["strengths"] == [], out["items"][-1]
    out, _ = explain_scores("논제", S, sc4, backend="mock")
    assert out["items"][0]["strengths"] and out["items"][2]["strengths"] == []
    assert "strengths" in json.dumps(response_schema(list(sc4))) and "strengths" in system_prompt(list(sc4))
    # 한줄평: 네 칸이 다 있어야 하고, 문법·분량 같은 참고 점수는 메시지에만 들어간다
    _, p = validate({"items": good4["items"], "한줄평": {"표현": "a", "구성": ""}}, S, sc4)
    assert any("한줄평 '구성'" in x for x in p) and any("한줄평 '내용'" in x for x in p), p
    fake = FakeExplainer([good4])
    out, _ = explain_scores("논제", S, {**sc4, "exp_grammar": 1}, text=text, spell=spell, explainer=fake,
                            extra={"분량의 적절성": ("구성", 2)})
    assert out["한줄평"]["전반"] == "d"
    assert "[참고 점수]" in fake.seen[0] and "문법의 정확성 (표현): 1점" in fake.seen[0] and "분량의 적절성 (구성): 2점" in fake.seen[0], fake.seen[0]
    assert "한줄평" in json.dumps(response_schema(list(sc4)), ensure_ascii=False)
    out, _ = explain_scores("논제", S, {"exp_grammar": 2}, text=text, spell=spell, explainer=FakeExplainer([]))
    assert out["한줄평"] == {}   # Claude를 부르지 않으면 한줄평도 없다

    # 설명 2회 시도(12/14 QA): 호출마다 검사 결과를 meta.calls에 남긴다 — 실패면 사유, 사전 확인이면 그렇다고
    fake = FakeExplainer([bad, good])
    _, meta = explain_scores("논제", S, SC, text=text, spell=spell, explainer=fake)
    c0, c1 = meta["calls"]
    assert c0["검사"] == "실패" and any("글자 그대로" in x for x in c0["문제"]), c0
    assert c1["검사"] == "통과" and "문제" not in c1, c1
    fake = FakeExplainer([v1, v2, v2])
    _, meta = explain_scores("논제", S2, {"exp_vocab": 1}, text=t2, explainer=fake)
    assert [c["검사"] for c in meta["calls"]] == ["실패", "통과·단어 뜻풀이 확인 요청", "통과"], meta["calls"]
    try:
        explain_scores("논제", S, {c: SC[c] for c in codes}, explainer=FakeExplainer([bad] * 4)); raise AssertionError
    except ExplainError as e:
        assert all(c["검사"] == "실패" and c["문제"] for c in e.meta["calls"]), e.meta
    fake = FakeExplainer([["배열"], good])   # JSON이지만 객체가 아니어도 사유를 남긴다
    _, meta = explain_scores("논제", S, SC, text=text, spell=spell, explainer=fake)
    assert meta["calls"][0]["검사"] == "실패" and meta["calls"][0]["문제"], meta["calls"]

    # U8(12/14 QA): 분량이 넘쳤는데 한줄평이 "분량 면에서는 조금 더 보완하면" → 넘침/모자람을 알려 주고 어긋나면 다시 쓰게 한다
    over = {"score": 2, "글자수": 899, "제시분량": 800, "차이": 0.12}
    under = {"score": 0, "글자수": 249, "제시분량": 800, "차이": -0.69}
    msg = user_message("논제", S, {c: SC[c] for c in codes}, volume=over)
    ref = msg.split("[참고 점수]")[1]
    assert "분량의 적절성 (구성): 2점" in ref and "899자" in ref and "넘침" in ref, ref
    assert "모자람" in user_message("논제", S, {c: SC[c] for c in codes}, volume=under)
    assert "분량" in system_prompt(codes) and "넘" in system_prompt(codes)
    bad_vol = {**good4, "한줄평": {**ONE["한줄평"], "구성": "짜임은 탄탄하지만, 분량 면에서는 조금 더 보완하면 좋겠습니다."}}
    _, p = validate(bad_vol, S, sc4, volume=over)
    assert any("분량" in x and "넘" in x for x in p), p
    _, p = validate(bad_vol, S, sc4, volume=under); assert p == [], p           # 모자란 글이면 '보완'은 맞다
    ok_vol = {**good4, "한줄평": {**ONE["한줄평"], "구성": "짜임은 탄탄하지만, 분량이 넘쳐 조금 줄이면 좋겠습니다."}}
    _, p = validate(ok_vol, S, sc4, volume=over); assert p == [], p
    _, p = validate(ok_vol, S, sc4, volume=under); assert any("모자" in x for x in p), p
    _, p = validate(bad_vol, S, sc4); assert p == [], p                         # 분량 정보가 없으면 보지 않는다
    fake = FakeExplainer([bad_vol, ok_vol])
    out, meta = explain_scores("논제", S, sc4, explainer=fake, volume=over)
    assert meta["tries"] == 2 and "분량" in fake.seen[1] and "줄이" in out["한줄평"]["구성"]
    # 채점 참고(점수 보정 사유)는 메시지에 들어간다
    msg = user_message("논제", S, {c: SC[c] for c in codes}, notes=["글 구조의 완결성: 문단이 1개, 문장이 44개라 2점 이하로 보정"])
    assert "[채점 참고]" in msg and "44개" in msg.split("[채점 참고]")[1]

    # E2 후속(12/15 QA 2차): 논제 어긋남 사유([채점 참고], 꼭: "논제")는 그 항목 summary와 '내용' 한줄평에 들어가야 한다
    note = {"code": "con_clearance", "text": "주제의 명료성: 글이 논제('급식에 채식 메뉴를 더 늘려야 하는가?')가 묻는 것이 아니라 다른 주제를 다룬다고 판정됐다", "꼭": "논제"}
    msg = user_message("논제", S, {c: SC[c] for c in codes}, notes=[note, "글 구조의 완결성: 문단 1개"])
    assert "급식에 채식" in msg.split("[채점 참고]")[1] and "문단 1개" in msg.split("[채점 참고]")[1], msg
    def clr(summary, 내용="논제와 다른 주제를 다루었습니다."):
        return {**good4, "items": [it if it["code"] != "con_clearance" else {**it, "findings": [], "summary": summary} for it in good4["items"]],
                "한줄평": {**ONE["한줄평"], "내용": 내용}}
    sc_n = {**sc4, "con_clearance": 3}
    _, p = validate(clr("동물원 유지라는 주장은 분명해요."), S, sc_n, notes=[note])
    assert any("con_clearance" in x and "논제" in x for x in p), p
    _, p = validate(clr("주장은 분명하지만 논제가 묻는 급식 문제에 대한 답이 아니에요."), S, sc_n, notes=[note]); assert p == [], p
    _, p = validate(clr("논제에 대한 답이 아니에요.", 내용="주장이 분명합니다."), S, sc_n, notes=[note])
    assert any("한줄평 '내용'" in x for x in p), p
    _, p = validate(clr("동물원 유지라는 주장은 분명해요."), S, sc_n, notes=["글 구조의 완결성: 문단 1개"]); assert p == [], p   # 꼭이 없는 참고는 검사 안 함
    fake = FakeExplainer([clr("동물원 유지라는 주장은 분명해요."), clr("논제에 대한 답이 아니에요.")])
    out, meta = explain_scores("논제", S, sc_n, explainer=fake, notes=[note])
    assert meta["tries"] == 2 and "논제" in fake.seen[1] and "논제" in out["items"][1]["summary"], out["items"][1]
    print("모든 검사 통과")


if __name__ == "__main__":
    main()
