"""표현 스승 말의 자리표시를 맞춤법 도구 결과로 채운다.

모델은 학생 글의 틀린 말을 옮겨 적다가 글자를 바꾸거나(「돈이없다고」→「돈이가없다고」) 두 오류를 섞는다.
그래서 모델은 번호만 쓰고, 글자는 서버가 도구 결과에서 그대로 넣는다.
  [오류N]      → 「틀린 말」→「고친 말」   (가장 최근 spellcheck 결과의 번호 N)
  [오류N 문장] → "그 오류가 든 학생 문장" (검사한 글에서 원문 그대로)
모델이 꼴을 조금 틀려도([오류 3번], [ 오류3 문장 ]) 알아본다.
채울 수 없는 자리표시(없는 번호, 검사 결과 없음, 문장 못 찾음, 못 알아본 꼴 '[오류…')가 든 줄은 통째로 뺀다.
"""
import re

PLACE_RE = re.compile(r"\[\s*오류\s*(\d+)\s*번?\s*(?:의\s*)?(문장)?\s*\]")
LEFT_RE = re.compile(r"\[\s*오류")   # 채운 뒤에도 남은 자리표시 흔적 → 학생에게 보이지 않게 그 줄을 뺀다
PAIR_RE = re.compile(r"「([^」]+)」\s*→\s*「([^」]+)」")
_END = ".?!\n"


def sentence_around(text, piece):
    """text 에서 piece 가 든 문장을 원문 그대로. piece 가 문장 끝 부호를 품어도('없어요.그건') 그 앞뒤 문장까지 함께 준다."""
    pos = text.find(piece) if piece else -1
    if pos < 0:
        return ""
    start = max(text.rfind(c, 0, pos) for c in _END) + 1
    end = len(text)
    for i in range(pos + len(piece), len(text)):
        if text[i] in _END:
            end = i + 1 if text[i] != "\n" else i
            break
    return text[start:end].strip()


def fill(text, spell):
    """반환 (학생에게 보일 말, 뺀 줄 목록). spell: {"text": 검사한 글, "errors": [{번호, origin, revised, ...}]} | None"""
    if not text or not LEFT_RE.search(text):
        return text, []
    errs = {e.get("번호"): e for e in (spell or {}).get("errors") or []}
    checked = (spell or {}).get("text") or ""
    out, dropped = [], []
    for line in text.split("\n"):
        ok = True

        def put(m):
            nonlocal ok
            e = errs.get(int(m.group(1)))
            if e is None:
                ok = False
                return m.group(0)
            if m.group(2):
                s = sentence_around(checked, e["origin"])
                if not s:
                    ok = False
                return f"\"{s}\""
            return f"「{e['origin']}」→「{e['revised']}」"

        new = PLACE_RE.sub(put, line)
        if ok and not LEFT_RE.search(new):
            out.append(new)
        else:
            dropped.append(line)
    return "\n".join(out).strip(), dropped


# ---------- 훈장님 분량 훈수의 숫자 (2026-12-12) ----------
# 훈장님은 teach_content 결과의 글자 수·제시 분량을 말로 옮기다가 숫자를 바꾼다(267자 → "2,667자", 400자 → "4,000자").
# 재학습 없이 서버가 이번 턴의 분량 결과로 "N자" 숫자를 바로잡는다. 맞게 쓴 숫자는 그대로 둔다.
#   틀린 숫자 앞 열두 글자 안에 '제시'·'분량은'·'요구'·'기준'이 있으면 제시 분량, 아니면 아직 말하지 않은 값(글자 수 → 제시 분량 순서)으로.
NUM_JA_RE = re.compile(r"(\d{1,3}(?:,\d{3})+|\d+)(\s*자)")
GOAL_HINT = ("제시", "분량은", "요구", "기준")


def fill_volume(text, vol):
    """반환 (학생에게 보일 말, 바꾼 것 [(원래, 바꾼)]). vol: {"글자수": n, "제시분량": goal} | None"""
    if not text or not vol:
        return text, []
    n, goal = vol.get("글자수"), vol.get("제시분량")
    if not isinstance(n, int) or not isinstance(goal, int):
        return text, []
    nums = list(NUM_JA_RE.finditer(text))
    said = {int(m.group(1).replace(",", "")) for m in nums}
    todo = [v for v in (n, goal) if v not in said]
    changed, out, last = [], [], 0
    for m in nums:
        v = int(m.group(1).replace(",", ""))
        if v in (n, goal) or not todo:
            continue
        before = text[max(0, m.start() - 12):m.start()]
        want = goal if goal in todo and any(h in before for h in GOAL_HINT) else todo[0]
        todo.remove(want)
        new = f"{want:,}" if "," in m.group(1) else str(want)
        out.append(text[last:m.start()] + new + m.group(2))
        last = m.end()
        changed.append((m.group(0), new + m.group(2)))
    out.append(text[last:])
    return "".join(out), changed
