"""칸 분류기의 정답 목록.

한 칸 = 주 글자(main) + 붙은 부호(suffix). 예: "다." → ("다", "."), ".\"" → (".", "\""), "20" → ("20", "").
- main: 빈칸, 한글 2,350자(KS X 1001 완성형), 숫자 한 자·두 자, 문장부호
- suffix: 한 칸에 글자와 같이 쓴 부호(원고지 규칙: 줄 끝 "다.", 온점+닫는 따옴표 ".\"")
"""
from __future__ import annotations

BLANK = "<blank>"


def ksx1001_hangul() -> list[str]:
    out = []
    for hi in range(0xB0, 0xC9):
        for lo in range(0xA1, 0xFF):
            try:
                out.append(bytes([hi, lo]).decode("euc-kr"))
            except UnicodeDecodeError:
                pass
    assert len(out) == 2350, len(out)
    return out


HANGUL = ksx1001_hangul()
DIGITS = [str(d) for d in range(10)]
DIGIT_PAIRS = [f"{a}{b}" for a in range(10) for b in range(10)]
PUNCT = [".", ",", "?", "!", "'", '"']
MAIN = [BLANK] + HANGUL + DIGITS + DIGIT_PAIRS + PUNCT
SUFFIX = ["", ".", ",", '"', "'", '."', ".'", "?", "!"]

MAIN_ID = {c: i for i, c in enumerate(MAIN)}
SUFFIX_ID = {s: i for i, s in enumerate(SUFFIX)}


def split_label(text: str) -> tuple[int, int] | None:
    """칸 문자열 → (main id, suffix id). 목록에 없는 글자면 None(평가에서 '목록 밖'으로 센다)."""
    if text in ("", " "):
        return MAIN_ID[BLANK], 0
    if text in MAIN_ID:
        return MAIN_ID[text], 0
    for k in (2, 1):  # 긴 main 먼저("20." → "20" + ".")
        head, tail = text[:k], text[k:]
        if head in MAIN_ID and tail in SUFFIX_ID:
            return MAIN_ID[head], SUFFIX_ID[tail]
    return None


def join_label(main_id: int, suffix_id: int) -> str:
    m = MAIN[main_id]
    return "" if m == BLANK else m + SUFFIX[suffix_id]
