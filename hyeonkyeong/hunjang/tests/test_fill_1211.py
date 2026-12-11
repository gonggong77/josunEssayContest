"""v4: 표현 스승은 [오류N]·[오류N 문장]만 쓰고 서버가 spellcheck 결과로 채운다(v3 골든 G11·G23 옮겨 적기 실수 대책)."""
import copy
import json

from golden_runner import check_case, run_case
from hunjang import config
from hunjang.fill import fill, sentence_around
from hunjang.service import Runtime
from make_sft_data import keeps_facts, line_ok, to_hf

P = config.load_params(overrides={"모델.backend": "mock"})
CASES = json.load(open(config.ROOT / P["추적"]["골든셋"], encoding="utf-8"))["cases"]

# G23·G11에서 실제로 나온 도구 결과 꼴
ESSAY = "그건 어쩔수 없어요.그건 내 몫이오. 우리집이 돈이없다고 원망해서는 안되니까요. 이런식으로 계속가다가 는 큰일이오."
SPELL = {"text": ESSAY, "errors": [
    {"번호": 1, "origin": "어쩔수", "revised": "어쩔 수"},
    {"번호": 2, "origin": "없어요.그건", "revised": "없어요. 그건"},
    {"번호": 3, "origin": "돈이없다고", "revised": "돈이 없다고"},
    {"번호": 4, "origin": "계속가다가", "revised": "계속 가다가"},
    {"번호": 5, "origin": "가다가 는", "revised": "가다가는"},
]}


def test_fill_puts_exact_pairs_and_sentence():
    raw = ("그대 글에서 고칠 곳을 찾았소.\n- [오류3]: 앞말과 뒷말을 띄어 쓰오.\n- [오류4]: 띄어 쓰오.\n"
           "이 문장을 고쳐 써 보시구려: [오류3 문장]")
    shown, dropped = fill(raw, SPELL)
    assert dropped == []
    assert "- 「돈이없다고」→「돈이 없다고」: 앞말과 뒷말을 띄어 쓰오." in shown
    assert "- 「계속가다가」→「계속 가다가」: 띄어 쓰오." in shown
    assert shown.endswith('고쳐 써 보시구려: "우리집이 돈이없다고 원망해서는 안되니까요."')


def test_fill_drops_only_lines_it_cannot_fill():
    raw = "고칠 곳이오.\n- [오류9]: 없는 번호요.\n- [오류1]: 띄어 쓰오.\n그럼 고쳐 보시구려."
    shown, dropped = fill(raw, SPELL)
    assert dropped == ["- [오류9]: 없는 번호요."]
    assert shown == "고칠 곳이오.\n- 「어쩔수」→「어쩔 수」: 띄어 쓰오.\n그럼 고쳐 보시구려."
    # 검사 결과가 아직 없으면 자리표시 줄은 모두 빠진다
    shown, dropped = fill("- [오류1]: 까닭이오.\n다시 보시구려.", None)
    assert shown == "다시 보시구려." and len(dropped) == 1


def test_fill_accepts_loose_forms_and_hides_unknown_ones():
    shown, dropped = fill("- [오류 3번]: 띄어 쓰오.\n- [ 오류1 문장 ]\n- [오류3번 문장]\n- [오류셋]: 이상한 꼴이오.\n끝이오.", SPELL)
    assert shown == ('- 「돈이없다고」→「돈이 없다고」: 띄어 쓰오.\n- "그건 어쩔수 없어요."\n'
                     '- "우리집이 돈이없다고 원망해서는 안되니까요."\n끝이오.')
    assert dropped == ["- [오류셋]: 이상한 꼴이오."]


def test_fill_leaves_text_without_placeholders():
    t = "반갑소, 나는 표현 스승이오. 「학교」→「핵교」"
    assert fill(t, SPELL) == (t, [])


def test_sentence_around_keeps_original_even_across_punctuation():
    assert sentence_around(ESSAY, "어쩔수") == "그건 어쩔수 없어요."
    assert sentence_around(ESSAY, "없어요.그건") == "그건 어쩔수 없어요.그건 내 몫이오."
    assert sentence_around(ESSAY, "가다가 는") == "이런식으로 계속가다가 는 큰일이오."
    assert sentence_around(ESSAY, "없는말") == ""


def test_graph_fills_and_keeps_raw_for_model():
    rt = Runtime(config.load_params(overrides={"모델.backend": "mock", "도구.맞춤법": "mock"}), db_path=":memory:")   # API 키 없이도 같은 결과
    case = copy.deepcopy(next(c for c in CASES if c["name"] == "문법만_부족"))
    ans = case["eval_json"]["답안"]   # 목업 맞춤법 규칙에 걸리는 문장을 붙인다(골든 글에는 거의 없음)
    extra = "나는 그 일을 할수 있을것 같다. 그래도 몇일은 걸릴 것이다."
    ans["문장"] = ans["문장"] + [{"i": len(ans["문장"]) + 1, "text": extra}]
    if isinstance(ans.get("text"), str):
        ans["text"] = ans["text"].rstrip() + " " + extra
    run = run_case(rt, case)
    assert run["error"] is None
    msgs = run["state"]["messages"]
    tool = next(m for m in msgs if m["role"] == "tool" and m["name"] == "spellcheck")
    assert [e["번호"] for e in json.loads(tool["content"])["errors"]][:2] == [1, 2]
    expr = [m for m in msgs if m["role"] == "assistant" and m.get("speaker") == "expression" and "raw" in m]
    assert expr, "표현 스승이 자리표시를 쓴 말이 있어야 한다"
    for m in expr:
        assert "[오류" in m["raw"] and "[오류" not in m["content"] and "「" in m["content"] + '"'
    # 모델에 돌려주는 기록과 학습 데이터는 자리표시 꼴
    assert to_hf(expr[0])["content"] == expr[0]["raw"]
    res = check_case(case, run)["맞춤법_일치"]
    assert res["pass"] is True and res["self_written"] == [] and res["fill_dropped"] == []


def test_rewrite_must_keep_placeholders():
    old = "그대 글에서 고칠 곳을 찾았소.\n- [오류1]: 띄어 쓰오.\n고쳐 써 보시구려: [오류1 문장]"
    assert keeps_facts(old, "고칠 곳이 보이오.\n- [오류1]: 띄어 써야 하오.\n이 문장을 고쳐 보시구려: [오류1 문장]")
    assert not keeps_facts(old, "고칠 곳이 보이오.\n- 「어쩔수」→「어쩔 수」: 띄어 쓰오.\n고쳐 보시구려: [오류1 문장]")
    assert not keeps_facts(old, "고칠 곳이 보이오.\n- [오류2]: 띄어 쓰오.\n고쳐 보시구려: [오류1 문장]")
    assert line_ok(old, "expression")
