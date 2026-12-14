"""U10: 낱말 뜻 질문('음서가 뭐야?')은 위키백과보다 사전을 먼저 쓴다.
'음서'는 한국어기초사전(학습자용 5만여 낱말)에 없어서 사전 단계가 '없음'으로 끝나고 위키백과로 답했다(12-14 서버 로그).
표준국어대사전 Open API(키 STDICT_API_KEY)를 두 번째 사전으로 찾는다. 키가 없으면 예전처럼 위키백과로 간다."""
import json

import pytest

import memo_service as ms

# 표준국어대사전 Open API(search.do, req_type=json) 실제 응답 꼴(12-14 '음서' 조회, 키 없음·일부 필드 뺌)
STDICT_EUMSEO = {"channel": {"total": 3, "num": 10, "start": 1, "item": [
    {"sup_no": "1", "target_code": "471261", "pos": "명사", "origin": "淫書", "word": "음서",
     "sense": {"link": "https://kdict.korean.go.kr/standard/search/searchView.do?wordNo=471261", "definition": "음란하고 방탕한 내용을 적은 책.", "type": "일반어"}},
    {"sup_no": "2", "target_code": "266238", "pos": "명사", "origin": "飮暑", "word": "음서",
     "sense": {"link": "https://kdict.korean.go.kr/standard/search/searchView.do?wordNo=266238", "definition": "더위를 먹음.", "type": "일반어"}},
    {"sup_no": "3", "target_code": "471262", "pos": "명사", "origin": "蔭敍", "word": "음서",
     "sense": {"link": "https://kdict.korean.go.kr/standard/search/searchView.do?wordNo=471262", "definition": "고려·조선 시대에, 공신이나 전현직 고관의 자제를 과거에 의하지 않고 관리로 채용하던 일.", "type": "일반어"}},
]}}


def _chat(msgs, max_new_tokens, temperature, top_p):
    sys_ = msgs[0]["content"]
    if sys_ == ms.CLASSIFY_SYS:
        return json.dumps({"type": "배경지식", "terms": ["음서"], "alt": []}, ensure_ascii=False)
    if sys_.startswith(ms.ANSWER_SYS[:30]):
        return "음서는 고려와 조선 시대에 공신이나 고관의 자제를 과거에 의하지 않고 관리로 채용하던 일이에요."
    return "예"  # 근거 확인


class NoDict:
    fn, why = None, ""

    def lookup(self, word):
        return None


@pytest.fixture
def svc(monkeypatch):
    s = ms.MemoService(chat_fn=_chat)
    s.dict = NoDict()  # 한국어기초사전에는 '음서'가 없다

    def no_wiki(term):
        raise AssertionError("낱말 질문인데 사전보다 위키백과를 먼저 찾음")
        yield  # noqa

    monkeypatch.setattr(ms, "wiki_candidates", no_wiki)
    return s


def test_word_question_uses_standard_dictionary(svc, monkeypatch):
    monkeypatch.setenv("STDICT_API_KEY", "test-key")
    calls = []
    monkeypatch.setattr(ms, "_stdict_query", lambda key, word: calls.append(word) or STDICT_EUMSEO)
    r = svc.answer("음서가 뭐야?", "과거 시험의 공정성")
    assert r["type"] == "answer", r["meta"]["steps"]
    assert r["source"] == "표준국어대사전"
    assert calls == ["음서"]
    assert any("표준국어대사전(음서): 찾음" in s for s in r["meta"]["steps"])
    assert "관리로 채용" in r["text"]


def test_stdict_entry_parsing():
    e = ms.StdDict.parse("음서", STDICT_EUMSEO)
    assert e["source"] == "표준국어대사전" and e["title"] == "음서"
    assert e["text"].splitlines() == ["음서(淫書): 음란하고 방탕한 내용을 적은 책.", "음서(飮暑): 더위를 먹음.",
                                      "음서(蔭敍): 고려·조선 시대에, 공신이나 전현직 고관의 자제를 과거에 의하지 않고 관리로 채용하던 일."]
    # 동형이의어도 같이(뜻은 근거 확인과 답 모델이 고름). 예전 문서 꼴(sense가 목록)도 읽는다
    listed = {"channel": {"item": [{"word": "음서", "sense": [{"definition": "음악에 관한 책."}]}]}}
    assert ms.StdDict.parse("음서", listed)["text"] == "음서: 음악에 관한 책."
    # 다른 낱말(띄어쓰기·^·- 표기는 같게 봄)만 나오면 근거로 쓰지 않는다
    other = {"channel": {"item": [{"word": "음서-가", "sense": {"definition": "다른 말."}}]}}
    assert ms.StdDict.parse("음서", other) is None
    multi = {"channel": {"item": [{"word": "베른^협약", "sense": {"definition": "저작권 보호 조약."}}]}}
    assert ms.StdDict.parse("베른 협약", multi)["text"] == "베른 협약: 저작권 보호 조약."
    assert ms.StdDict.parse("음서", {}) is None


def test_no_key_falls_back_to_wiki(monkeypatch):
    """키가 없으면 표준국어대사전을 부르지 않고 예전처럼 위키백과로 간다."""
    monkeypatch.delenv("STDICT_API_KEY", raising=False)
    monkeypatch.setattr(ms, "_stdict_query", lambda *a: (_ for _ in ()).throw(AssertionError("키 없이 호출")))
    assert ms.StdDict().lookup("음서") is None


def test_stdict_error_is_skipped(monkeypatch):
    monkeypatch.setenv("STDICT_API_KEY", "test-key")

    def boom(key, word):
        raise OSError("timeout")

    monkeypatch.setattr(ms, "_stdict_query", boom)
    d = ms.StdDict()
    assert d.lookup("음서") is None and "OSError" in d.why


def test_no_key_word_question_still_answers_from_wiki(monkeypatch):
    """키가 없을 때는 예전 흐름 그대로: 사전 없음 → 위키백과."""
    monkeypatch.delenv("STDICT_API_KEY", raising=False)
    s = ms.MemoService(chat_fn=_chat)
    s.dict = NoDict()
    page = {"source": "위키백과", "title": "음서", "text": "음서는 고려ㆍ조선 시대에 공신이나 고관의 자제를 과거에 의하지 아니하고 관리로 채용하던 일.",
            "url": "https://ko.wikipedia.org/wiki/음서", "how": "title"}
    monkeypatch.setattr(ms, "wiki_candidates", lambda t: iter([dict(page)]))
    r = s.answer("음서가 뭐야?", "")
    assert r["type"] == "answer" and r["source"] == "위키백과"
    assert r["meta"]["steps"][1:3] == ["사전(음서): 없음", "위키(음서): '음서' 첫 부분"]


# ---- N1(12-15 QA 재검사): 글 고치기 화면 메모봇이 problem 없이 시작돼 '음서'를 淫書(음란한 책) 뜻으로 단정함 ----
def _chat_picks_wrong(msgs, max_new_tokens, temperature, top_p):
    """모델이 첫 뜻(淫書)을 골라 답하는 경우를 흉내."""
    if msgs[0]["content"] == ms.CLASSIFY_SYS:
        return json.dumps({"type": "배경지식", "terms": ["음서"], "alt": []}, ensure_ascii=False)
    if msgs[0]["content"].startswith(ms.ANSWER_SYS[:30]):
        return "음서는 음란하고 방탕한 내용을 적은 책을 말해요."
    return "예"


def test_homonyms_without_problem_prefer_app_topic(svc, monkeypatch):
    monkeypatch.setenv("STDICT_API_KEY", "test-key")
    monkeypatch.setattr(ms, "_stdict_query", lambda key, word: STDICT_EUMSEO)
    svc.chat_fn = _chat_picks_wrong
    r = svc.answer("음서가 뭐야?", "")                    # problem 없음(글 고치기 화면)
    assert r["type"] == "answer" and r["source"] == "표준국어대사전"
    assert "蔭敍" in r["headline"] and "관리로 채용" in r["headline"]   # 과거·조선 제도 뜻을 먼저
    assert "음란" not in r["headline"]                                  # 다른 뜻을 단정하지 않음
    assert "淫書" in r["body"] and "飮暑" in r["body"]                    # 다른 뜻은 한 줄로 덧붙임
    assert r["text"] == r["headline"] + " " + r["body"]


def test_homonyms_follow_problem_when_it_matches(svc, monkeypatch):
    """논제에 그 뜻의 말이 나오면 그 뜻을 먼저(여기서는 더위)."""
    monkeypatch.setenv("STDICT_API_KEY", "test-key")
    monkeypatch.setattr(ms, "_stdict_query", lambda key, word: STDICT_EUMSEO)
    r = svc.answer("음서가 뭐야?", "[문제] 여름철 더위를 먹는 학생을 위해 학교가 할 일은?")
    assert "飮暑" in r["headline"]


def test_homonyms_no_clue_lists_without_asserting():
    senses = [{"origin": "論述", "def": "어떤 것에 관하여 의견을 논리적으로 서술함."},
              {"origin": "論術", "def": "논하는 기술이나 술법."}]
    head, body = ms.homonym_answer("논술", senses, "")
    assert head == "논술은 뜻이 여러 개인 낱말이에요."
    assert "論述" in body and "論術" in body


def test_single_sense_still_uses_model(svc, monkeypatch):
    """뜻이 하나면 예전처럼 A.X가 답한다."""
    monkeypatch.setenv("STDICT_API_KEY", "test-key")
    one = {"channel": {"item": [STDICT_EUMSEO["channel"]["item"][2]]}}
    monkeypatch.setattr(ms, "_stdict_query", lambda key, word: one)
    r = svc.answer("음서가 뭐야?", "")
    assert r["text"].startswith("음서는 고려와 조선 시대에")
