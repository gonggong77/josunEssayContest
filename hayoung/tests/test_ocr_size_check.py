"""B3 회귀 시험 도구(server/ocr_size_check.py)가 줄 빠짐을 잡는지: 서버 없이 채점·판정만 본다."""
import json
from pathlib import Path

import ocr_size_check as oc

REFS = [json.loads(l) for l in open(oc.DATA / "t3.jsonl", encoding="utf-8")]
T3_1 = REFS[0]["text"]
LOST = "주면 사람이 쓴 글의 가치가 떨어질 것이다. 둘째, 책임을 질 사람이"   # 12-14 앱 QA에서 2000px일 때 빠진 줄


def test_line_drop_detected():
    hyp = T3_1.replace(LOST + " ", "")
    s = oc.score(T3_1, hyp)
    assert s["max_gap"] >= oc.GAP_LIMIT
    assert s["gap_text"] == oc.nows(LOST)


def test_small_misreads_are_not_line_drop():
    hyp = T3_1.replace("않된다고", "안된다고").replace("몇일", "며칠")
    s = oc.score(T3_1, hyp)
    assert s["max_gap"] < oc.GAP_LIMIT and s["cer"] < 0.03


def test_judge_only_must_pass_sizes():
    row = lambda size, gap: {"id": "T3_1", "size": size, "status": "ok", "max_gap": gap, "gap_text": "x" * gap,
                             "cer": 0.02, "lines": 8}
    got = {"T3_1@2000px": row(2000, 40), "T3_1@3000px": row(3000, 0), "T3_1@원본": row(0, 0)}
    assert oc.judge(got, {"must_pass": [3000, 0]}) == []          # must_pass 밖(2000px) 줄 빠짐은 보여 주기만
    got["T3_1@3000px"] = row(3000, 40)
    assert len(oc.judge(got, {"must_pass": [3000, 0]})) == 1
    exp = {"must_pass": [0], "results": {"T3_1@원본": {"cer": 0.01, "lines": 9}}}
    assert len(oc.judge({"T3_1@원본": row(0, 0)}, exp)) == 1      # 줄 수가 기대보다 적음


def test_shrink_like_app():
    data, mime, wh = oc.shrink(oc.DATA / "t3" / "T3_1.jpg", 2000)
    assert wh == (1500, 2000) and mime == "image/jpeg" and data[:2] == b"\xff\xd8"
    raw, _, wh0 = oc.shrink(oc.DATA / "t3" / "T3_1.jpg", 0)
    assert wh0 == (3000, 4000) and raw == (oc.DATA / "t3" / "T3_1.jpg").read_bytes()


def test_expected_file_has_all_cases():
    exp = json.loads(oc.EXPECT.read_text(encoding="utf-8"))
    assert set(exp["results"]) == {f"{r['id']}@{oc.size_name(s)}" for r in REFS for s in oc.SIZES}
    for k, g in exp["results"].items():   # 기대값 자체가 must_pass 크기에서 줄 빠짐이 없어야 한다
        if g["size"] in exp["must_pass"]:
            assert g["max_gap"] < oc.GAP_LIMIT, k
