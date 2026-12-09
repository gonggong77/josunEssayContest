"""도식 정답지 6유형 템플릿과 검증.

훈장님이 학생 답안을 6유형 중 하나로 판정하고, 그 유형의 칸(role)에 답안 내용을 배치한 것이 도식 정답지다.
구성 스승(structure_teacher.py)은 이 정답지로 수업한다. 평가가 아니다(점수·잘잘못 없음).

정답지 형식(검증을 통과한 뒤)
{"version": "six-type-v1", "topic": str,
 "type": 유형 id, "type_label": str, "type_reason": str, "relation": str,
 "nodes": [{"id", "role", "role_label", "text", "missing", "sentences": [문장 번호], "tag"}],
 "edges": [{"from": id, "to": id}],      # from 칸이 to 칸에 딸리거나(근거→입장) to 칸을 겨냥한다(반박→상대 논거)
 "outside": [{"text", "sentences"}]}     # 어느 칸에도 들어가지 않은 내용

missing=True 인 칸은 '필수 칸인데 답안에 없는 내용'이다(text 는 빈 글). 내용을 지어내지 않는다.
"""
import re

VERSION = "six-type-v1"
UNDECIDABLE = "undecidable"
RELATIONS = ("병렬", "위계", "순서")
NO_RELATION = "해당 없음"
REBUT_KINDS = ("한계", "모순", "허점", "전제 오류")
VERDICTS = ("공통점", "차이점")


def R(label, lo=0, hi=None, out=(), out_lo=0, out_hi=0, missing_ok=False, tags=None):
    """칸 하나의 규칙. lo~hi: 개수(hi None = 제한 없음). out: 화살표로 이어질 수 있는 칸, out_lo~out_hi: 나가는 화살표 수."""
    return {"label": label, "lo": lo, "hi": hi, "out": tuple(out), "out_lo": out_lo, "out_hi": out_hi,
            "missing_ok": missing_ok, "tags": tags}


TEMPLATES = {
    "summary": {
        "label": "요약·설명형",
        "anchors": ("target", "main"),
        "roles": {
            "target": R("설명 대상", 1, 1),
            "main": R("중심 내용", 1, 1),
            "feature": R("핵심 개념·특성", 1, None, out=("main",), out_lo=1, out_hi=1),
            "detail": R("설명·예시", 0, None, out=("feature",), out_lo=1, out_hi=1),
            "synthesis": R("종합 정리", 1, 1, missing_ok=True),
        },
    },
    "compare": {
        "label": "비교·대조형",
        "anchors": ("subject_a", "subject_b"),
        "roles": {
            "subject_a": R("대상 A", 1, 1),
            "subject_b": R("대상 B", 1, 1),
            "criterion": R("비교 기준", 1, None),
            "a_side": R("A의 특성", 1, None, out=("criterion",), out_lo=1, out_hi=1, missing_ok=True),
            "b_side": R("B의 특성", 1, None, out=("criterion",), out_lo=1, out_hi=1, missing_ok=True),
            "verdict": R("공통점·차이점", 1, None, out=("criterion",), out_lo=1, out_hi=1, missing_ok=True, tags=VERDICTS),
            "synthesis": R("종합", 1, 1, missing_ok=True),
            "evaluation": R("평가", 0, 1),
        },
        # 기준마다 A·B·판정이 하나씩 들어온다
        "in_exact": {"criterion": {"a_side": 1, "b_side": 1, "verdict": 1}},
    },
    "cause_effect": {
        "label": "원인·영향 분석형",
        "anchors": ("phenomenon",),
        "roles": {
            "phenomenon": R("현상·문제", 1, 1),
            "cause": R("원인", 0, None, out=("phenomenon", "cause"), out_lo=1, out_hi=1),
            "effect": R("영향", 0, None, out=("phenomenon",), out_lo=1, out_hi=1),
            "conclusion": R("결론·시사점", 1, 1, missing_ok=True),
            "response_dir": R("대응 방향", 0, 1),
        },
        "need_any": ("cause", "effect"),
    },
    "rebuttal": {
        "label": "비판·반박형",
        "anchors": ("claim_target",),
        "roles": {
            "claim_target": R("대상 주장", 1, 1),
            "opp_reason": R("상대 논거", 0, None, out=("claim_target",), out_lo=1, out_hi=1),
            "rebuttal": R("반박", 1, None, out=("opp_reason", "claim_target"), out_lo=1, out_hi=1, tags=REBUT_KINDS),
            "rebut_basis": R("반박 근거", 0, None, out=("rebuttal",), out_lo=1, out_hi=1),
            "re_counter": R("예상 재반론", 0, None),
            "re_rebuttal": R("재반박", 0, None, out=("re_counter",), out_lo=1, out_hi=1),
            "stance": R("필자 입장·대안", 1, 1, missing_ok=True),
            "stance_basis": R("입장 근거", 0, None, out=("stance",), out_lo=1, out_hi=1),
            "stance_plan": R("방안", 0, None, out=("stance",), out_lo=1, out_hi=1),
        },
    },
    "problem_solving": {
        "label": "문제 해결형",
        "anchors": ("problem",),
        "roles": {
            "problem": R("문제 상황", 1, 1),
            "severity": R("심각성", 0, None, out=("problem",), out_lo=1, out_hi=1),
            "cause": R("원인(진단)", 1, None, missing_ok=True),
            "solution": R("해결 방안", 1, None, out=("cause",), out_lo=0, out_hi=None),
            "solution_basis": R("실현 가능성·타당성 근거", 0, None, out=("solution",), out_lo=1, out_hi=1),
            "limit": R("예상 한계·부작용", 0, None),
            "remedy": R("보완", 0, None, out=("limit",), out_lo=1, out_hi=1),
            "conclusion": R("결론", 1, 1, missing_ok=True),
        },
    },
    "argument": {
        "label": "주장·논증형",
        "anchors": ("stance",),
        "roles": {
            "background": R("배경·문제 제기", 0, None),
            "stance": R("필자 입장", 1, None),
            "reason": R("근거", 1, None, out=("stance",), out_lo=1, out_hi=1),
            "support": R("뒷받침(사례·자료·설명)", 0, None, out=("reason",), out_lo=1, out_hi=1),
            "objection": R("예상 반론·한계", 0, None),
            "response": R("대응", 0, None, out=("objection",), out_lo=1, out_hi=1),
            "conclusion": R("결론", 1, 1, missing_ok=True),
            "proposal": R("제안·바람", 0, None),
        },
    },
}
TYPE_LABEL = {k: v["label"] for k, v in TEMPLATES.items()}
TYPE_LABEL[UNDECIDABLE] = "판정 불가"
ALL_TYPES = tuple(TEMPLATES) + (UNDECIDABLE,)
ALL_ROLES = tuple(sorted({r for t in TEMPLATES.values() for r in t["roles"]}))


class AnswerKeyError(ValueError):
    """도식 정답지가 템플릿 규칙에 맞지 않을 때. problems 에 문제 목록."""

    def __init__(self, problems):
        super().__init__("\n".join(problems))
        self.problems = list(problems)


def role_label(typ, role):
    return TEMPLATES[typ]["roles"][role]["label"]


def roles_of(typ):
    """구성 스승 화면의 칸 목록(순서 = 템플릿 순서)."""
    t = TEMPLATES[typ]
    return [{"role": r, "label": s["label"], "anchor": r in t["anchors"], "links_to": list(s["out"])}
            for r, s in t["roles"].items()]


def validate_answer_key(raw, n_sentences=None, topic=""):
    """모델이 낸 정답지(raw dict)를 검사하고 정리한 사본을 돌려준다. 문제가 있으면 AnswerKeyError."""
    p = []
    if not isinstance(raw, dict):
        raise AnswerKeyError(["정답지가 JSON 객체가 아니다"])
    typ = raw.get("type")
    if typ not in ALL_TYPES:
        raise AnswerKeyError([f"알 수 없는 유형: {typ!r} (가능: {', '.join(ALL_TYPES)})"])
    reason = (raw.get("type_reason") or "").strip()
    if not reason:
        p.append("type_reason(판정 이유)이 비었다")
    nodes = raw.get("nodes") if isinstance(raw.get("nodes"), list) else None
    outside = raw.get("outside") if isinstance(raw.get("outside"), list) else []
    if nodes is None:
        raise AnswerKeyError(p + ["nodes 목록이 없다"])

    def sents(v, where):
        if not isinstance(v, list) or any(isinstance(x, bool) or not isinstance(x, int) for x in v):
            p.append(f"{where}: sentences 는 정수 목록이어야 한다")
            return []
        if n_sentences:
            bad = [x for x in v if not 1 <= x <= n_sentences]
            if bad:
                p.append(f"{where}: 없는 문장 번호 {bad} (1~{n_sentences})")
        return sorted(set(v))

    out_side = []
    for i, o in enumerate(outside):
        if isinstance(o, dict) and (o.get("text") or "").strip():
            out_side.append({"text": o["text"].strip(), "sentences": sents(o.get("sentences", []), f"outside[{i}]")})

    if typ == UNDECIDABLE:
        if nodes:
            p.append("판정 불가(undecidable)면 nodes 는 비워야 한다")
        if p:
            raise AnswerKeyError(p)
        return {"version": VERSION, "topic": topic, "type": typ, "type_label": TYPE_LABEL[typ], "type_reason": reason,
                "relation": NO_RELATION, "nodes": [], "edges": [], "outside": out_side}

    tpl = TEMPLATES[typ]
    rules = tpl["roles"]
    by_id, texts, clean = {}, set(), []
    for n in nodes:
        if not isinstance(n, dict):
            p.append(f"칸이 객체가 아니다: {n!r}"[:80])
            continue
        nid, role = n.get("id"), n.get("role")
        if not isinstance(nid, str) or not nid.strip():
            p.append(f"칸 id가 비었다: {n!r}"[:80])
            continue
        nid = nid.strip()
        if nid in by_id:
            p.append(f"칸 id가 겹친다: {nid}")
            continue
        if re.match(r"^stu\d+$", nid):
            p.append(f"칸 id는 stu+숫자 꼴을 쓸 수 없다(학생 조각 id와 겹침): {nid}")
        if role not in rules:
            p.append(f"{nid}: {TYPE_LABEL[typ]}에 없는 칸 {role!r} (가능: {', '.join(rules)})")
            continue
        missing = bool(n.get("missing"))
        text = (n.get("text") or "").strip()
        if missing:
            if not rules[role]["missing_ok"]:
                p.append(f"{nid}: '{rules[role]['label']}' 칸은 (답안에 없음)으로 둘 수 없다. 답안에 없으면 칸을 만들지 않는다")
            text = ""
        elif not text:
            p.append(f"{nid}: 글귀가 비었다(답안에 없으면 missing=true)")
        elif text in texts:
            p.append(f"글귀가 겹친다: {text!r} (구성 스승은 글귀로 칸을 알아보므로 모든 글귀가 달라야 한다)")
        else:
            texts.add(text)
        tag = (n.get("tag") or "").strip()
        allowed_tags = rules[role]["tags"]
        if allowed_tags is not None and not missing and tag not in allowed_tags:
            p.append(f"{nid}: '{rules[role]['label']}' 칸의 tag 는 {'/'.join(allowed_tags)} 중 하나여야 한다(지금 {tag!r})")
        if allowed_tags is None and role != "effect":
            tag = ""
        to = n.get("to") if isinstance(n.get("to"), list) else []
        node = {"id": nid, "role": role, "role_label": rules[role]["label"], "text": text, "missing": missing,
                "sentences": [] if missing else sents(n.get("sentences", []), nid), "tag": tag,
                "_to": [t.strip() for t in to if isinstance(t, str)]}
        by_id[nid] = node
        clean.append(node)

    # 칸 개수
    count = {}
    for n in clean:
        count[n["role"]] = count.get(n["role"], 0) + 1
    for role, s in rules.items():
        c = count.get(role, 0)
        if c < s["lo"]:
            p.append(f"'{s['label']}'({role}) 칸이 {s['lo']}개 이상 있어야 한다(지금 {c}개)"
                     + (". 답안에 없으면 missing=true 칸으로 둔다" if s["missing_ok"] else ""))
        if s["hi"] is not None and c > s["hi"]:
            p.append(f"'{s['label']}'({role}) 칸은 {s['hi']}개까지다(지금 {c}개)")
    if tpl.get("need_any") and not any(n["role"] in tpl["need_any"] and not n["missing"] for n in clean):
        p.append(f"{' 또는 '.join(rules[r]['label'] for r in tpl['need_any'])} 칸이 하나 이상 있어야 한다")
    if not any(n["role"] not in tpl["anchors"] and not n["missing"] for n in clean):
        p.append("처음부터 주어지는 칸 말고도 학생이 채울 칸이 하나 이상 있어야 한다")

    # 화살표
    edges, seen = [], set()
    for n in clean:
        s = rules[n["role"]]
        k = 0
        for t in n["_to"]:
            if t not in by_id:
                p.append(f"{n['id']} → {t}: 없는 칸을 가리킨다")
                continue
            if t == n["id"] or (n["id"], t) in seen:
                p.append(f"{n['id']} → {t}: 이어질 수 없는 화살표(자기 자신 또는 중복)")
                continue
            tr = by_id[t]["role"]
            if tr not in s["out"]:
                ok = ", ".join(rules[r]["label"] for r in s["out"]) or "없음"
                p.append(f"{n['id']}('{s['label']}') → {t}('{rules[tr]['label']}'): 허용되지 않는 연결(이 칸이 이어질 수 있는 칸: {ok})")
                continue
            if by_id[t]["missing"]:
                p.append(f"{n['id']} → {t}: (답안에 없음) 칸으로는 화살표를 이을 수 없다(연결 없음이면 to 를 비운다)")
                continue
            seen.add((n["id"], t))
            edges.append({"from": n["id"], "to": t})
            k += 1
        if k < s["out_lo"] or (s["out_hi"] is not None and k > s["out_hi"]):
            want = f"{s['out_lo']}개" if s["out_lo"] == s["out_hi"] else f"{s['out_lo']}~{s['out_hi'] if s['out_hi'] is not None else '여러'}개"
            p.append(f"{n['id']}('{s['label']}'): 이어진 칸이 {want}여야 한다(지금 {k}개)")
    for role, need in (tpl.get("in_exact") or {}).items():
        for n in clean:
            if n["role"] != role:
                continue
            for src_role, cnt in need.items():
                c = sum(1 for e in edges if e["to"] == n["id"] and by_id[e["from"]]["role"] == src_role)
                if c != cnt:
                    p.append(f"{n['id']}('{rules[role]['label']}')에 '{rules[src_role]['label']}' 칸이 {cnt}개 이어져야 한다(지금 {c}개)")
    # 원인 → 원인 사슬이 돌면 안 된다
    nxt = {}
    for e in edges:
        nxt.setdefault(e["from"], []).append(e["to"])
    for start in by_id:
        stack, seen_ = list(nxt.get(start, [])), set()
        while stack:
            cur = stack.pop()
            if cur == start:
                p.append(f"화살표가 돌고 돈다: {start}")
                break
            if cur not in seen_:
                seen_.add(cur)
                stack.extend(nxt.get(cur, []))

    relation = (raw.get("relation") or "").strip()
    if typ == "summary":
        if relation not in RELATIONS:
            p.append(f"요약·설명형은 relation(특성 간 관계)이 {'/'.join(RELATIONS)} 중 하나여야 한다(지금 {relation!r})")
    else:
        relation = NO_RELATION

    if p:
        raise AnswerKeyError(p)
    for n in clean:
        del n["_to"]
    return {"version": VERSION, "topic": topic, "type": typ, "type_label": TYPE_LABEL[typ], "type_reason": reason,
            "relation": relation, "nodes": clean, "edges": edges, "outside": out_side}


def response_schema():
    """Claude 구조화 출력(output_config.format)에 넣을 JSON 스키마. 템플릿 세부 규칙은 validate_answer_key 가 검사한다."""
    sent = {"type": "array", "items": {"type": "integer"}, "description": "근거가 된 문장 번호"}
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["type", "type_reason", "relation", "nodes", "outside"],
        "properties": {
            "type": {"type": "string", "enum": list(ALL_TYPES)},
            "type_reason": {"type": "string", "description": "판정 이유 한 줄"},
            "relation": {"type": "string", "enum": list(RELATIONS) + [NO_RELATION]},
            "nodes": {"type": "array", "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["id", "role", "text", "missing", "sentences", "to", "tag"],
                "properties": {
                    "id": {"type": "string"},
                    "role": {"type": "string", "enum": list(ALL_ROLES)},
                    "text": {"type": "string"},
                    "missing": {"type": "boolean"},
                    "sentences": sent,
                    "to": {"type": "array", "items": {"type": "string"}},
                    "tag": {"type": "string"},
                },
            }},
            "outside": {"type": "array", "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["text", "sentences"],
                "properties": {"text": {"type": "string"}, "sentences": sent},
            }},
        },
    }


def template_prompt_block():
    """프롬프트에 넣을 템플릿 설명(코드의 규칙에서 만든다. 규칙과 프롬프트가 어긋나지 않게)."""
    lines = []
    for typ, t in TEMPLATES.items():
        lines.append(f"### {t['label']} (type: {typ})")
        for role, s in t["roles"].items():
            cnt = f"{s['lo']}" + ("개 이상" if s["hi"] is None else ("개" if s["lo"] == s["hi"] else f"~{s['hi']}개"))
            bits = [f"- {role}: {s['label']} — {cnt}"]
            if s["out"]:
                tgt = " 또는 ".join(f"{t['roles'][r]['label']}({r})" for r in s["out"])
                if s["out_lo"] == s["out_hi"]:
                    bits.append(f"to: {tgt} 정확히 {s['out_lo']}개")
                else:
                    bits.append(f"to: {tgt} 0개 이상(겨냥하는 칸이 답안에서 확인될 때만)")
            if s["missing_ok"]:
                bits.append("답안에 없으면 missing=true")
            if s["tags"]:
                bits.append(f"tag: {'/'.join(s['tags'])}")
            lines.append(", ".join(bits))
        if typ == "summary":
            lines.append(f"- relation: 특성 간 관계 {'/'.join(RELATIONS)}")
        if t.get("in_exact"):
            lines.append("- 비교 기준마다 A의 특성·B의 특성·공통점·차이점 칸이 하나씩 그 기준으로 이어진다")
        if t.get("need_any"):
            lines.append("- 원인과 영향 중 답안이 다루는 쪽만 만든다(둘 중 하나는 있어야 한다)")
        lines.append("")
    return "\n".join(lines).strip()
