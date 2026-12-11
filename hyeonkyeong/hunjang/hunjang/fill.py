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
