"""문장 분리기 (평가LLM_판정기준_확정안.md 4-6). kiwipiepy split_into_sents + 보정.
보정1: 말줄임표(... …)는 분리 전 자리표시자로 보호
보정2: 앞 문장 끝에 '마침표 + 기호'로 매달린 제시문 기호 [가] (가) ⑵ [마] ‘용어’ <그림 1> 을 다음 문장 앞으로 옮김
"""
import re
from kiwipiepy import Kiwi

_kiwi = None
MARK = (r"(?:[⑴-⒇①-⑳]\s*[\(\[][가-힣A-Za-z]{1,2}[\)\]]"
        r"|[\(\[][가-힣A-Za-z]{1,2}[\)\]]|‘[^’]{1,20}’|<[^>]{1,15}>)")

def split_sentences(text):
    global _kiwi
    if _kiwi is None:
        _kiwi = Kiwi()
    held = []
    def hold(m):
        held.append(m.group(0))
        return f"{len(held)-1}"
    text = re.sub(r"\.{2,}|…", hold, text)
    out = [s.text.strip() for s in _kiwi.split_into_sents(text)]
    for i in range(len(out) - 1):
        m = re.search(r"(?<=[.?!])\s*(" + MARK + r")$", out[i])
        if m:
            out[i + 1] = m.group(1) + out[i + 1]
            out[i] = out[i][:m.start()].rstrip()
    return [re.sub(r"(\d+)", lambda m: held[int(m.group(1))], s) for s in out if s]

if __name__ == "__main__":
    import sys
    for s in split_sentences(sys.stdin.read()):
        print(s)
