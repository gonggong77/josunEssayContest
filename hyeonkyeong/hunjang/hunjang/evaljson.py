"""평가 JSON 읽기·검사. 스키마에 기대는 이름은 여기에 모은다(평가 JSON 형식이 바뀌면 여기만 고친다)."""
from .rubric import AREA_OF, ITEM_NAMES


class EvalJsonError(ValueError):
    pass


def validate(ev):
    """루브릭 형식(표현3·구성4·내용4, 0~3점)과 훈장님이 읽는 자리를 검사한다. 문제 목록(비면 통과)."""
    problems = []
    if not isinstance(ev, dict):
        return ["평가 JSON이 객체가 아니다"]
    topic = (ev.get("논제") or {}).get("text") if isinstance(ev.get("논제"), dict) else None
    if not isinstance(topic, str) or not topic.strip():
        problems.append("논제.text 가 없다")
    ans = ev.get("답안")
    if not isinstance(ans, dict) or not isinstance(ans.get("문장"), list) or not ans["문장"]:
        problems.append("답안.문장 목록이 없다")
    else:
        for s in ans["문장"]:
            if not (isinstance(s, dict) and isinstance(s.get("i"), int) and isinstance(s.get("text"), str)):
                problems.append(f"답안.문장 형식이 다르다: {s!r}"[:120])
                break
    items = ev.get("항목")
    if not isinstance(items, list):
        problems.append("항목 목록이 없다")
        return problems
    names = [it.get("이름") for it in items if isinstance(it, dict)]
    for n in ITEM_NAMES:
        if n not in names:
            problems.append(f"항목 '{n}' 이 없다")
    for it in items:
        if not isinstance(it, dict):
            continue
        n, s = it.get("이름"), it.get("score")
        if n in AREA_OF and it.get("영역") not in (None, AREA_OF[n]):
            problems.append(f"'{n}' 의 영역이 {it.get('영역')} (기대 {AREA_OF[n]})")
        if it.get("measured") is True and (isinstance(s, bool) or s not in (0, 1, 2, 3)):
            problems.append(f"'{n}' 점수가 0~3 정수가 아니다: {s!r}")
    return problems


def essay_text(ev):
    t = (ev.get("답안") or {}).get("text")
    sents = sentences(ev)
    if isinstance(t, str) and len(t.strip()) > 3 and t.strip() != "…":
        return t
    return " ".join(x for _, x in sents)


def sentences(ev):
    return [(s["i"], s["text"]) for s in (ev.get("답안") or {}).get("문장", [])]


def topic_text(ev):
    return (ev.get("논제") or {}).get("text", "")


def item(ev, name):
    for it in ev.get("항목", []):
        if it.get("이름") == name:
            return it
    return None


def item_brief(ev, name, max_evidence=4):
    """수업 재료: 점수와 근거(문장 번호·인용·판정·이유). 훈장님/표현 스승이 수업할 때 읽는다(평가 JSON RAG)."""
    it = item(ev, name) or {}
    ev_list = []
    for g in (it.get("근거") or [])[:max_evidence]:
        e = {k: g.get(k) for k in ("문장", "인용", "판정", "이유") if g.get(k) not in (None, "…")}
        if g.get("사전"):
            e["사전"] = {k: v for k, v in g["사전"].items() if v not in (None, "…")}
        ev_list.append(e)
    out = {"item": name, "score": it.get("score"), "근거": ev_list}
    for k in ("기준", "판정", "요점", "글자수", "제시분량"):
        if k in it:
            out[k] = it[k]
    return out


def one_liners(ev):
    return ev.get("한줄평") or {}
