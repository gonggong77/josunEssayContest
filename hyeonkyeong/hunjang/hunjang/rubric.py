"""루브릭(고정): 표현3·구성4·내용4, 0~3점. 진단 규칙과 스승 배정.

진단 규칙(Q&A 확정)
  - 1점 이하(필수_수업_최대점수) 항목마다 수업을 한 번씩 하면 끝.
  - 1점 이하가 없으면 2점 이하 항목을 보여 주고, 학생이 고른 항목만 수업.
  - 모든 항목이 3점(가안): 칭찬하고 수업 없이 마침.
스승 배정
  - 표현 스승: 문법의 정확성, 단어 사용의 적절성 (실제로는 훈장님 에이전트가 맞춤법·사전 도구로 가르침, 화면엔 표현 스승)
  - 구성 스승: 문단 내 구조의 적절성, 글 구조의 완결성 (도식 정답지 → 규칙 기반 도식 수업)
  - 원고지 스승: 원고지 작성법 오류(평가 JSON에 아직 항목 없음. 자리만)
  - 그 밖의 항목(내용 4개, 문장 표현의 적절성, 구조의 일관성, 분량의 적절성): 훈장님이 직접
"""

ITEMS = [
    ("문법의 정확성", "표현"),
    ("단어 사용의 적절성", "표현"),
    ("문장 표현의 적절성", "표현"),
    ("문단 내 구조의 적절성", "구성"),
    ("글 구조의 완결성", "구성"),
    ("구조의 일관성", "구성"),
    ("분량의 적절성", "구성"),
    ("주제의 명료성", "내용"),
    ("설명의 구체성", "내용"),
    ("사고의 창의성", "내용"),
    ("프롬프트 독해력", "내용"),
]
ITEM_NAMES = [n for n, _ in ITEMS]
AREA_OF = dict(ITEMS)
AREAS = ("표현", "구성", "내용")
SCORE_LABEL = {0: "하", 1: "중", 2: "상", 3: "최상"}

TEACHER_NAME = {"hunjang": "훈장님", "expression": "표현 스승", "structure": "구성 스승", "manuscript": "원고지 스승"}
EXPRESSION_ITEMS = ("문법의 정확성", "단어 사용의 적절성")
STRUCTURE_ITEMS = ("문단 내 구조의 적절성", "글 구조의 완결성")
MANUSCRIPT_ITEMS = ("원고지 작성법",)   # 평가 JSON에 생기면 자동으로 원고지 스승에게 간다

RUBRIC_TEXT = {
    "문법의 정확성": "글에 맞춤법·띄어쓰기·문법 오류가 없는가.",
    "단어 사용의 적절성": "상황에 맞는 단어를 쓰고(예: 회사를 올렸다 → 회사를 설립하다), 같은 단어를 되풀이하지 않고 다양하게 쓰는가.",
    "문장 표현의 적절성": "문장 구조가 다양하고 문장 길이가 알맞은가.",
    "문단 내 구조의 적절성": "문단마다 주제문장과 보조문장이 잘 이어지는가.",
    "글 구조의 완결성": "시작(주제·논점 제시), 전개(설명·근거), 마무리(정리)가 갖추어지고 마무리가 앞 내용을 받아 하나로 이어지는가.",
    "구조의 일관성": "접속어 등으로 문장과 문장이 자연스럽게 이어지는가.",
    "분량의 적절성": "제시한 분량과 ±10% 이내로 썼는가.",
    "주제의 명료성": "주제가 분명히 드러나고 글 전체가 그 주제와 관련되는가.",
    "설명의 구체성": "설명이 구체적이고 상세하며, 이유·사례·비교 등 다양한 방법으로 설명했는가.",
    "사고의 창의성": "문제를 특이하면서도 논리적으로 통찰하고, 새로운 발상이나 관점 전환을 시도했는가.",
    "프롬프트 독해력": "논제(문제)가 요구한 내용을 정확히 이해하고 빠짐없이 썼는가.",
}


def teacher_of(item):
    if item in EXPRESSION_ITEMS:
        return "expression"
    if item in STRUCTURE_ITEMS:
        return "structure"
    if item in MANUSCRIPT_ITEMS:
        return "manuscript"
    return "hunjang"


def item_scores(eval_json):
    """[{item, area, score, label, measured}] 루브릭 순서."""
    by = {it.get("이름"): it for it in eval_json.get("항목", [])}
    out = []
    for name, area in ITEMS + [(m, "원고지") for m in MANUSCRIPT_ITEMS]:
        it = by.get(name)
        if it is None:
            continue
        s = it.get("score")
        measured = it.get("measured") is True and isinstance(s, int) and not isinstance(s, bool)
        out.append({"item": name, "area": area, "score": s if measured else None,
                    "label": SCORE_LABEL.get(s) if measured else None, "measured": measured})
    return out


def build_lessons(items, merge_structure=True):
    """수업 단위 목록. 구성 스승 항목은 (설정이 켜져 있으면) 한 수업으로 묶는다."""
    lessons, struct = [], []
    for it in items:
        t = teacher_of(it)
        if t == "structure" and merge_structure:
            struct.append(it)
            continue
        lessons.append({"teacher": t, "items": [it]})
    if struct:
        # 표현 스승 수업 다음, 훈장님 직접 수업 앞에 둔다(루브릭 순서: 표현 → 구성 → 내용)
        pos = next((i for i, l in enumerate(lessons) if AREA_OF.get(l["items"][0]) != "표현"), len(lessons))
        lessons.insert(pos, {"teacher": "structure", "items": struct})
    for i, l in enumerate(lessons, 1):
        l["lesson_id"] = f"L{i}"
        l["teacher_name"] = TEACHER_NAME[l["teacher"]]
    return lessons


def cap_required(must, limit, merge=True):
    """필수 수업이 너무 많으면(12/14 앱 시험: 8개) 수업 limit 개까지만 하고 나머지는 다음 서당으로 미룬다(Q7).
    고르는 순서: 프롬프트 독해력(논제와 어긋난 글이면 가장 먼저 짚어야 함) → 점수 낮은 것 → 루브릭 순서.
    구성 스승 항목 둘은 (merge면) 한 수업이라 함께 들어간다. 반환 (할 것, 미룬 것) — 둘 다 루브릭 순서."""
    if not limit or limit <= 0:
        return must, []
    order = sorted(must, key=lambda s: (s["item"] != "프롬프트 독해력", s["score"], ITEM_NAMES.index(s["item"])))
    keep, units = [], set()
    for s in order:
        unit = "structure" if merge and teacher_of(s["item"]) == "structure" else s["item"]
        if unit not in units and len(units) >= limit:
            continue
        units.add(unit)
        keep.append(s["item"])
    return [s for s in must if s["item"] in keep], [s for s in must if s["item"] not in keep]


def diagnose(eval_json, params, selected_items=None):
    """평가 JSON → 수업 계획.
    반환 {"mode": required|choice|perfect, "targets": [점수 dict], "candidates": [...], "lessons": [...], "needs_choice": bool}"""
    d = params["진단"]
    scores = [s for s in item_scores(eval_json) if s["measured"]]
    must = [s for s in scores if s["score"] <= d["필수_수업_최대점수"]]
    merge = d.get("구성_항목_한번에", True)
    if must:
        keep, later = cap_required(must, d.get("필수_수업_최대수", 4), merge)
        return {"mode": "required", "targets": keep, "candidates": [], "deferred": [s["item"] for s in later],
                "lessons": build_lessons([s["item"] for s in keep], merge), "needs_choice": False}
    cands = [s for s in scores if s["score"] <= d["선택_수업_최대점수"]]
    if not cands:
        return {"mode": "perfect", "targets": [], "candidates": [], "lessons": [], "needs_choice": False}
    if selected_items is None:
        return {"mode": "choice", "targets": [], "candidates": cands, "lessons": [], "needs_choice": True}
    names = {c["item"] for c in cands}
    bad = [x for x in selected_items if x not in names]
    if bad:
        raise ValueError(f"고를 수 없는 항목: {bad}. 고를 수 있는 항목: {sorted(names)}")
    chosen = [c for c in cands if c["item"] in set(selected_items)]   # 루브릭 순서로
    return {"mode": "choice", "targets": chosen, "candidates": cands,
            "lessons": build_lessons([c["item"] for c in chosen], merge), "needs_choice": False}
