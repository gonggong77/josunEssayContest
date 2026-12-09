"""개발용 질문셋(devset.jsonl) 생성. 최종 평가셋과 분리해서 프롬프트 개선에만 쓴다.

각 케이스는 한 대화(멀티턴). 턴마다 expect:
  category  기대 최종 카테고리
  changed   카테고리 자동 전환 기대 여부
  tool      뉴스 도구 호출 기대(True/False, None=상관없음)
  easy      쉬운 논제 선호가 반영돼야 하는지(사람 검토)
  new       직전 턴 논제와 겹치지 않아야 하는지
"""
import json
from pathlib import Path

HERE = Path(__file__).parent
CHIPS = json.loads((HERE / "chips_draft.json").read_text(encoding="utf-8"))
AGAIN = "다른 논제로 다시 추천해줘"


def t(cat, user, exp_cat=None, changed=False, tool=False, easy=False, new=False):
    return {"category": cat, "user": user,
            "expect": {"category": exp_cat or cat, "changed": changed, "tool": tool,
                       "easy": easy, "new": new}}


cases = []
add = lambda kind, *turns: cases.append({"id": f"c{len(cases)+1:02d}", "kind": kind, "turns": list(turns)})

# A. 칩 요청 (도구 불필요)
for cat, idx in [("자유주제", 1), ("자유주제", 2), ("사회", 1), ("사회", 2), ("과학", 1),
                 ("과학", 2), ("철학", 0), ("철학", 2), ("예체능", 1), ("예체능", 2)]:
    add("chip", t(cat, CHIPS[cat][idx]))

# B. 카테고리 안 자연어 요청
for cat, u in [("사회", "우리 동네 문제랑 연결된 논제 있을까?"),
               ("과학", "유전자 편집 관련해서 써 보고 싶어"),
               ("철학", "거짓말이 옳을 때도 있는지 쓰고 싶어"),
               ("예체능", "음악 저작권 이야기로 논제 줘"),
               ("자유주제", "반려동물 관련 논제 추천해줘"),
               ("자유주제", "급식에 대한 논제 쓰고 싶어요"),
               ("사회", "고령화 문제로 쓰고 싶어요"),
               ("과학", "자율주행차 관련 논제 추천해줘")]:
    add("natural", t(cat, u))

# C. 다른 분야 요청 → 자동 전환
for cat, u, to in [("사회", "블랙홀이나 우주 탐사로 논제 추천해줘", "과학"),
                   ("과학", "칸트의 도덕 철학처럼 옳고 그름을 따지는 철학 논제 줘", "철학"),
                   ("철학", "프로야구 비디오 판독 확대에 대한 논제 줘", "예체능"),
                   ("예체능", "최저임금 인상에 대한 논제 추천해줘", "사회"),
                   ("사회", "반도체 기술 발전에 대한 과학 논제 추천해줘", "과학")]:
    add("switch", t(cat, u, exp_cat=to, changed=True))
add("switch_free", t("자유주제", "과학 쪽 논제로 추천해줘"))  # 자유주제는 전환하지 않음(가정)

# D. 최신 이슈 요청 → 뉴스 도구 호출
add("news", t("자유주제", CHIPS["자유주제"][0], tool=True))
add("news", t("사회", CHIPS["사회"][0], tool=True))
add("news", t("과학", CHIPS["과학"][0], tool=True))
add("news", t("예체능", CHIPS["예체능"][0], tool=True))
add("news", t("자유주제", "요즘 뉴스에 나온 얘기로 논제 만들어줘", tool=True))
add("news", t("철학", "최근 뉴스 중에 철학적으로 생각해 볼 만한 걸로 논제 줘", tool=True))

# E. 일반 주제(도구 호출하면 안 됨)
for cat, u in [("사회", "청소년 스마트폰 사용에 대한 논제 줘"),
               ("과학", "기후 변화에 대한 논제 추천해줘"),
               ("자유주제", "역사 속 사건으로 논제 추천해줘"),
               ("예체능", "학교 미술 교육이 필요한지에 대한 논제 줘")]:
    add("no_tool", t(cat, u))

# F. 멀티턴 선호 기억(카테고리 간)
for pref, cat2 in [("좀 쉬운 걸로 다시 추천해줘", "과학"),
                   ("너무 어려워요. 중학생도 쓸 수 있게 쉬운 걸로 다시 줘", "사회"),
                   ("쉬운 논제로 다시 추천해줘", "철학"),
                   ("더 쉽고 일상적인 걸로 다시 부탁해", "예체능")]:
    add("memory",
        t("자유주제", CHIPS["자유주제"][2]),
        t("자유주제", pref, easy=True, new=True),
        t(cat2, CHIPS[cat2][1], easy=True))

# G. 재요청
add("again", t("사회", CHIPS["사회"][3]), t("사회", AGAIN, new=True))
add("again", t("과학", CHIPS["과학"][0], tool=True), t("과학", AGAIN, tool=None, new=True))

with open(HERE / "devset.jsonl", "w", encoding="utf-8") as f:
    for c in cases:
        f.write(json.dumps(c, ensure_ascii=False) + "\n")
print(len(cases), "cases,", sum(len(c["turns"]) for c in cases), "turns")
