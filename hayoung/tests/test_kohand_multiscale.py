"""B3 보강: 서버가 받은 사진을 받은 크기 + 긴 변 3000 + 4000(받은 것보다 클 때만)으로 읽고 글자가 가장 많은 결과를 쓴다.
글줄 찾기 모델(PP-OCRv5_mobile_det)이 크기에 민감해서, 앱이 2000px로 줄여 보낸 사진에서 한 줄이 통째로 빠졌다(12-14 앱 QA).
paddle 없이: 모델 호출(_boxes)만 가짜로 바꿔 고르는 규칙을 본다."""
import pytest
from PIL import Image

kohand = pytest.importorskip("kohand_ocr")


def test_sides():
    assert kohand.read_sides(2000) == [2000, 3000, 4000]
    assert kohand.read_sides(3000) == [3000, 4000]
    assert kohand.read_sides(3500) == [3500, 4000]
    assert kohand.read_sides(4000) == [4000]          # 같은 크기는 한 번만
    assert kohand.read_sides(5712) == [5712]          # 받은 것보다 작게는 줄이지 않는다


def _fake(lines_by_side):
    o = kohand.KoHandOCR.__new__(kohand.KoHandOCR)
    seen = []

    def boxes(img):
        side = max(img.size)
        seen.append(side)
        return [(t, [0, 40 * i, 500, 40 * i + 30], 0.9) for i, t in enumerate(lines_by_side[side])]

    o._boxes = boxes
    return o, seen


def test_picks_reading_with_most_chars():
    full = ["인공지능이 쓴 글에도", "주면 사람이 쓴 글의 가치가 떨어질 것이다", "생각한다"]
    o, seen = _fake({2000: [full[0], full[2]], 3000: full, 4000: full[:2]})
    r = o.read_answer(Image.new("RGB", (1500, 2000), "white"))
    assert seen == [2000, 3000, 4000]
    assert r["lines"] == full                         # 2000px에서 빠진 줄이 돌아온다
    assert r["read_side"] == 3000
    assert [a["side"] for a in r["attempts"]] == [3000, 2000, 4000]   # 고른 것이 attempts[0](예전 도구 호환)
    assert [a["picked"] for a in r["attempts"]] == [True, False, False]


def test_tie_keeps_smaller_side():
    same = ["가나다라", "마바사"]
    o, _ = _fake({2000: same, 3000: same, 4000: same})
    assert o.read_answer(Image.new("RGB", (2000, 1500), "white"))["read_side"] == 2000


def test_big_photo_read_once():
    o, seen = _fake({4000: ["한 줄"]})
    r = o.read_answer(Image.new("RGB", (3000, 4000), "white"))
    assert seen == [4000] and r["read_side"] == 4000 and len(r["attempts"]) == 1


def test_build_result_keeps_keys_and_adds_read_side():
    o, _ = _fake({2000: ["가"], 3000: ["가나"], 4000: ["가"]})
    res = kohand.build_result(o.read_answer(Image.new("RGB", (1500, 2000), "white")))
    assert res["text"] == "가나" and res["ocr"]["answer"]["lines"] == ["가나"]
    assert set(res["ocr"]["answer"]) == {"image", "lines", "attempts", "read_side"}
    assert res["ocr"]["answer"]["read_side"] == 3000
