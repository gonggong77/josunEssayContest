"""평가 LLM 평가기: 평가 JSON 조립·창의성 코드 규칙·실패 시 목업 대체. 실제 LLM(Ollama)은 부르지 않는다."""
import pytest

from hunjang import config, evaljson, llm_evaluator as L
from hunjang.rubric import ITEMS
from hunjang.service import Runtime

TOPIC = "인공지능 시대에 필요한 능력에 대한 자신의 견해를 서술하시오. (800자 내외)"
TEXT = "인공지능이 발전하고 있다. 그래서 판단력이 중요하다. 따라서 우리는 판단력을 길러야 한다."


def fake_result(scores):
    names = ["단어 사용의 적절성", "문장 표현의 적절성", "문단 내 구조의 적절성", "글 구조의 완결성", "구조의 일관성",
             "주제의 명료성", "설명의 구체성", "프롬프트 독해력"]
    items = {n: {"이름": n, "score": scores.get(n, 3), "measured": scores.get(n, 3) is not None, "근거": [], "초": 1.0} for n in names}
    items["문법의 정확성"] = {"이름": "문법의 정확성", "score": None, "measured": False, "사유": "앱 서버가 따로 계산"}
    items["사고의 창의성"] = {"이름": "사고의 창의성", "score": None, "measured": False, "사유": "앱 서버가 따로 계산"}
    return {"항목": items, "문장": ["인공지능이 발전하고 있다.", "그래서 판단력이 중요하다.", "따라서 우리는 판단력을 길러야 한다."],
            "문단수": 1, "프롬프트버전": "pipeline_v7@test", "호출": 24, "캐시": 0, "초": 5.0}


@pytest.fixture
def patched(monkeypatch):
    monkeypatch.setattr(L.korean_tools, "spellcheck", lambda text, mode="auto": {
        "ok": True, "errors": [], "error_sentences": 0, "total_sentences": 3, "backend": "mock"})
    return monkeypatch


def test_assemble_passes_validation_and_rubric_order(patched):
    ev = L.assemble(TOPIC, TEXT, "T1", fake_result({}), L.grammar_item(TEXT), "m")
    assert evaljson.validate(ev) == []
    assert [i["이름"] for i in ev["항목"]] == [n for n, _ in ITEMS]
    assert ev["측정조건"]["평가기"] == "llm"
    assert [s["i"] for s in ev["답안"]["문장"]] == [1, 2, 3]


def test_failed_item_is_unmeasured_not_zero(patched):
    ev = L.assemble(TOPIC, TEXT, "T1", fake_result({"주제의 명료성": None}), L.grammar_item(TEXT), "m")
    it = evaljson.item(ev, "주제의 명료성")
    assert it["score"] is None and it["measured"] is False
    assert evaljson.validate(ev) == []


@pytest.mark.parametrize("scores,expect", [
    ({"글 구조의 완결성": 3, "문단 내 구조의 적절성": 3, "구조의 일관성": 3}, 3),                   # 구성 3항목 만점
    ({"글 구조의 완결성": 3, "문단 내 구조의 적절성": 3, "구조의 일관성": 3, "문장 표현의 적절성": 2}, 3),   # 표현·내용 항목은 안 본다
    ({"글 구조의 완결성": 3, "문단 내 구조의 적절성": 3, "구조의 일관성": 2}, 2),                   # m=2.67, 만점은 아님
    ({"글 구조의 완결성": 2, "문단 내 구조의 적절성": 1, "구조의 일관성": 2}, 2),                   # m=1.67
    ({"글 구조의 완결성": 1, "문단 내 구조의 적절성": 1, "구조의 일관성": 2}, 1),                   # m=1.33
    ({"글 구조의 완결성": 1, "문단 내 구조의 적절성": 0, "구조의 일관성": 1}, 0),                   # m=0.67
    ({"글 구조의 완결성": 2, "문단 내 구조의 적절성": None, "구조의 일관성": 1}, 2),                # 미평가는 뺀다(m=1.5)
    ({"글 구조의 완결성": None, "문단 내 구조의 적절성": None, "구조의 일관성": None}, None),
    ({"글 구조의 완결성": 3, "분량의 적절성": 0, "문단 내 구조의 적절성": 3, "구조의 일관성": 3}, 3),  # 분량은 안 본다
])
def test_creativity_rule(scores, expect):
    assert L.creativity_by_rule(scores) == expect


def test_grammar_score_bands():
    assert [L.grammar_score(e, 20) for e in (0, 1, 2, 6, 7)] == [3, 2, 1, 1, 0]


def test_llm_backend_used_and_fallback_to_mock(monkeypatch):
    rt = Runtime(config.load_params(overrides={"모델.backend": "mock", "평가.엔진": "pipeline_v7"}), db_path=":memory:")
    monkeypatch.setenv("HUNJANG_EVALUATOR", "llm")
    monkeypatch.setattr(L.korean_tools, "spellcheck", lambda text, mode="auto": {
        "ok": True, "errors": [], "error_sentences": 0, "total_sentences": 3, "backend": "mock"})
    monkeypatch.setattr(L, "run_pipeline", lambda *a, **k: fake_result({}))
    r = rt.submit("s1", "gwageo", "typed", {"id": "T1", "text": TOPIC}, TEXT)
    assert r["evaluator"] == "llm"

    def boom(*a, **k):
        raise L.LLMEvalError("Ollama 꺼짐")
    monkeypatch.setattr(L, "run_pipeline", boom)
    r = rt.submit("s1", "gwageo", "typed", {"id": "T1", "text": TOPIC}, TEXT)
    assert r["evaluator"] == "mock(llm 실패)"      # 평가가 안 돼도 앱 흐름은 이어진다
    assert evaljson.validate(r["eval_json"]) == []


def test_default_backend_is_mock(monkeypatch):
    monkeypatch.delenv("HUNJANG_EVALUATOR", raising=False)
    rt = Runtime(config.load_params(overrides={"모델.backend": "mock"}), db_path=":memory:")
    assert rt.submit("s2", "gwageo", "typed", {"id": "T1", "text": TOPIC}, TEXT)["evaluator"] == "mock"


# ---------- direct545 (eval_llm/direct545/서빙/평가기.py 를 실제 다른 프로세스로 돌린다. 점수·설명·맞춤법은 목업) ----------
D545 = {"모델.backend": "mock", "평가.엔진": "direct545", "평가.점수": "mock", "평가.설명": "mock", "평가.맞춤법": "mock"}


def test_direct545_subprocess_passes_validation(monkeypatch):
    monkeypatch.delenv("EVAL_LLM_URL", raising=False)
    ev = L.evaluate(TOPIC, TEXT, "T1", config.load_params(overrides=D545))
    assert evaljson.validate(ev) == []
    assert [i["이름"] for i in ev["항목"]] == [n for n, _ in ITEMS]
    assert ev["측정조건"]["평가기"] == "direct545"
    assert ev["측정조건"]["판이름"] == "direct545-v2-교사분포"
    assert ev["측정조건"]["레지스트리"]["alias"] == "champion"      # 레지스트리 josun-eval@champion 판을 쓴다


def test_direct545_through_service(monkeypatch):
    monkeypatch.delenv("EVAL_LLM_URL", raising=False)
    monkeypatch.setenv("HUNJANG_EVALUATOR", "llm")
    rt = Runtime(config.load_params(overrides=D545), db_path=":memory:")
    r = rt.submit("s3", "gwageo", "typed", {"id": "T1", "text": TOPIC}, TEXT)
    assert r["evaluator"] == "llm"


def test_direct545_vllm_down_falls_back_to_mock(monkeypatch):
    monkeypatch.setenv("EVAL_LLM_URL", "http://127.0.0.1:9/v1")     # 아무것도 없는 포트
    monkeypatch.setenv("HUNJANG_EVALUATOR", "llm")
    rt = Runtime(config.load_params(overrides={**D545, "평가.점수": "vllm"}), db_path=":memory:")
    r = rt.submit("s4", "gwageo", "typed", {"id": "T1", "text": TOPIC}, TEXT)
    assert r["evaluator"] == "mock(llm 실패)"


def test_direct545_explain_usage_summed():
    """Sonnet 설명 호출마다 토큰 수와 합계를 측정조건.설명에 남긴다(12/12). 목업이면 넣지 않는다."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("평가기_test", L.DIRECT545)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    u = m.설명_사용량({"calls": [{"model": "s", "usage": {"input": 10, "output": 5, "cache_read": 0, "cache_write": 7}},
                              {"model": "s", "usage": {"input": 3, "output": 2, "cache_read": 7, "cache_write": 0}}]})
    assert u["토큰"] == {"input": 13, "output": 7, "cache_read": 7, "cache_write": 7} and len(u["호출"]) == 2
    assert m.설명_사용량({"calls": [{"usage": {}}]}) == {}


def test_direct545_structure_cap_recorded(monkeypatch):
    """E1(12/14 QA): 한 문단에 문장을 많이 나열한 글은 측정조건.구조보정에 보정 여부가 남고, 평가 JSON 계약(evaljson)은 그대로다."""
    monkeypatch.delenv("EVAL_LLM_URL", raising=False)
    text = " ".join(["동물원은 유지해야 한다.", "동물원은 멸종 위기 동물을 지킨다.", "아이들이 동물을 볼 수 있다.", "연구에 도움이 된다."] * 11)
    ev = L.evaluate(TOPIC, text, "T1", config.load_params(overrides=D545))
    assert evaljson.validate(ev) == []
    b = ev["측정조건"]["구조보정"]
    assert b["문단수"] == 1 and b["문장수"] == 44 and b["해당"] is True
    sc = {i["이름"]: i["score"] for i in ev["항목"]}
    assert sc["글 구조의 완결성"] <= 2 and sc["문단 내 구조의 적절성"] <= 2, sc
    ev2 = L.evaluate(TOPIC, TEXT, "T1", config.load_params(overrides=D545))
    assert ev2["측정조건"]["구조보정"]["적용"] is False


def test_direct545_topic_relevance_recorded(monkeypatch):
    """E2(12/15 재검사): 측정조건.논제관련보정이 붙고(점수 목업이면 판정 안 함), 평가 JSON 계약(evaljson)은 그대로다."""
    monkeypatch.delenv("EVAL_LLM_URL", raising=False)
    ev = L.evaluate("역사 교과서를 국정에서 검정으로 바꿔야 하는가?", TEXT, "T1", config.load_params(overrides=D545))
    assert evaljson.validate(ev) == []
    b = ev["측정조건"]["논제관련보정"]
    assert b["적용"] is False and b["판정"].startswith("안 함"), b
