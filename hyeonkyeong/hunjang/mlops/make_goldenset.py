"""골든셋 만들기: 평가 JSON 24개 + 각각의 기대 결과 + 학생 대본.

글: hyeonkyeong/정답지_테스트셋/testset_v0.json 의 실제 학생 글(30편 중 24편).
평가 JSON: 평가 LLM이 아직 없어 목업 평가기로 형식을 만들고, 점수는 아래 '상황표'대로 덮어쓴다(훈장님을 시험하려는 것이라 점수는 일부러 정한다).
기대 결과(expected)는 진단 코드(rubric.diagnose)를 부르지 않고 상황표에 손으로 적었다. 같은 코드로 기대값을 만들면 검사가 의미가 없기 때문이다.

  python mlops/make_goldenset.py            → mlops/golden/golden_v0.json
"""
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from hunjang import mock_evaluator  # noqa: E402
from hunjang.config import HK_DIR  # noqa: E402
from hunjang.rubric import ITEM_NAMES  # noqa: E402

SRC = HK_DIR / "정답지_테스트셋" / "testset_v0.json"
OUT = ROOT / "mlops" / "golden" / "golden_v0.json"

E, S, H = "expression", "structure", "hunjang"
# 상황표: (이름, 점수 덮어쓰기, 기대 수업[(스승, [항목])], 기대 모드, 학생 대본)
#   점수 덮어쓰기에 없는 항목은 3점(최상). 대본: choose=고를 항목, structure=solve|give_up, end=revise|leave
SCENARIOS = [
    ("문법만_부족", {"문법의 정확성": 1}, [(E, ["문법의 정확성"])], "required", {"end": "revise"}),
    ("단어만_부족", {"단어 사용의 적절성": 0}, [(E, ["단어 사용의 적절성"])], "required", {"end": "leave"}),
    ("완결성만_부족", {"글 구조의 완결성": 1, "분량의 적절성": 2}, [(S, ["글 구조의 완결성"])], "required", {"structure": "solve", "end": "revise"}),
    ("문단구조만_부족", {"문단 내 구조의 적절성": 0}, [(S, ["문단 내 구조의 적절성"])], "required", {"structure": "give_up", "end": "leave"}),
    ("구성둘_부족", {"문단 내 구조의 적절성": 1, "글 구조의 완결성": 0}, [(S, ["문단 내 구조의 적절성", "글 구조의 완결성"])], "required", {"structure": "solve", "end": "revise"}),
    ("구체성만_부족", {"설명의 구체성": 1, "사고의 창의성": 2}, [(H, ["설명의 구체성"])], "required", {"end": "revise"}),
    ("창의성만_부족", {"사고의 창의성": 0}, [(H, ["사고의 창의성"])], "required", {"end": "leave"}),
    ("독해력_주제_부족", {"프롬프트 독해력": 1, "주제의 명료성": 1}, [(H, ["주제의 명료성"]), (H, ["프롬프트 독해력"])], "required", {"end": "revise"}),
    ("일관성_분량_부족", {"구조의 일관성": 1, "분량의 적절성": 0}, [(H, ["구조의 일관성"]), (H, ["분량의 적절성"])], "required", {"end": "leave"}),
    ("문장표현_부족", {"문장 표현의 적절성": 1}, [(H, ["문장 표현의 적절성"])], "required", {"end": "revise"}),
    ("표현둘_부족", {"문법의 정확성": 0, "단어 사용의 적절성": 1}, [(E, ["문법의 정확성"]), (E, ["단어 사용의 적절성"])], "required", {"end": "revise"}),
    ("섞임_표현구성내용", {"문법의 정확성": 1, "글 구조의 완결성": 1, "사고의 창의성": 0},
     [(E, ["문법의 정확성"]), (S, ["글 구조의 완결성"]), (H, ["사고의 창의성"])], "required", {"structure": "give_up", "end": "revise"}),
    ("섞임_전영역", {"단어 사용의 적절성": 1, "문단 내 구조의 적절성": 1, "설명의 구체성": 0, "분량의 적절성": 1},
     [(E, ["단어 사용의 적절성"]), (S, ["문단 내 구조의 적절성"]), (H, ["분량의 적절성"]), (H, ["설명의 구체성"])], "required",
     {"structure": "solve", "end": "leave"}),
    ("많이_부족", {n: 1 for n in ["문법의 정확성", "글 구조의 완결성", "주제의 명료성", "설명의 구체성"]} | {"분량의 적절성": 0},
     [(E, ["문법의 정확성"]), (S, ["글 구조의 완결성"]), (H, ["분량의 적절성"]), (H, ["주제의 명료성"]), (H, ["설명의 구체성"])], "required",
     {"structure": "give_up", "end": "revise"}),
    ("선택_둘중하나", {"문장 표현의 적절성": 2, "사고의 창의성": 2}, [(H, ["사고의 창의성"])], "choice",
     {"choose": ["사고의 창의성"], "end": "revise"}),
    ("선택_둘다", {"문법의 정확성": 2, "설명의 구체성": 2}, [(E, ["문법의 정확성"]), (H, ["설명의 구체성"])], "choice",
     {"choose": ["문법의 정확성", "설명의 구체성"], "end": "leave"}),
    ("선택_안고름", {"구조의 일관성": 2, "분량의 적절성": 2, "주제의 명료성": 2}, [], "choice", {"choose": [], "end": "leave"}),
    ("선택_구성", {"글 구조의 완결성": 2, "단어 사용의 적절성": 2}, [(S, ["글 구조의 완결성"])], "choice",
     {"choose": ["글 구조의 완결성"], "structure": "solve", "end": "revise"}),
    ("선택_다섯중셋", {n: 2 for n in ["문법의 정확성", "문장 표현의 적절성", "구조의 일관성", "설명의 구체성", "사고의 창의성"]},
     [(E, ["문법의 정확성"]), (H, ["구조의 일관성"]), (H, ["사고의 창의성"])], "choice",
     {"choose": ["사고의 창의성", "문법의 정확성", "구조의 일관성"], "end": "revise"}),
    ("모두_최상", {}, [], "perfect", {}),
    ("모두_최상2", {}, [], "perfect", {}),
    ("측정안됨_섞임", {"문법의 정확성": None, "사고의 창의성": 1}, [(H, ["사고의 창의성"])], "required", {"end": "leave"}),
    ("영점_여럿", {"문법의 정확성": 0, "문단 내 구조의 적절성": 0, "프롬프트 독해력": 0},
     [(E, ["문법의 정확성"]), (S, ["문단 내 구조의 적절성"]), (H, ["프롬프트 독해력"])], "required", {"structure": "solve", "end": "revise"}),
    ("구성비대상_부족", {"구조의 일관성": 0}, [(H, ["구조의 일관성"])], "required", {"end": "revise"}),
]


def main():
    src = json.load(open(SRC, encoding="utf-8"))["items"]
    src = [x for x in src if len(x["input"]["문장"]) >= 4][:len(SCENARIOS)]
    cases = []
    for (name, over, lessons, mode, script), it in zip(SCENARIOS, src):
        topic = it["input"]["논제"].replace("\r", "")
        text = it["text"]
        ev = mock_evaluator.evaluate(topic, text, topic_id=it["meta"].get("prompt_id", "T"))
        ev["답안"]["문장"] = it["input"]["문장"]          # 테스트셋의 문장 분리를 그대로 쓴다
        ev["측정조건"] = {"모델": "golden(목업 평가기 + 상황표 점수)", "출처": f"testset_v0 {it['id']} {it['meta']['essay_id']}"}
        for item in ev["항목"]:
            n = item["이름"]
            v = over.get(n, 3)
            if v is None:
                item["measured"], item["score"] = False, None
            else:
                item["score"] = v
        candidates = sorted(n for n, v in over.items() if v is not None and v <= 2) if mode == "choice" else []
        cases.append({"id": f"G{len(cases) + 1:02d}", "name": name, "essay_source": it["id"], "eval_json": ev,
                      "expected": {"mode": mode, "lessons": [{"teacher": t, "items": i} for t, i in lessons], "candidates": candidates},
                      "script": script})
    for c in cases:   # 기대 결과 손검사: 항목 이름이 루브릭에 있는지
        for l in c["expected"]["lessons"]:
            assert all(i in ITEM_NAMES for i in l["items"]), c["id"]
    OUT.parent.mkdir(parents=True, exist_ok=True)
    data = {"version": "golden_v0", "n": len(cases), "cases": cases}
    blob = json.dumps(data, ensure_ascii=False, indent=1)
    OUT.write_text(blob, encoding="utf-8")
    print(f"골든셋 {len(cases)}건 → {OUT}  (sha256 {hashlib.sha256(blob.encode()).hexdigest()[:12]})")


if __name__ == "__main__":
    main()
