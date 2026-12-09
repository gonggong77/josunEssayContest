"""문장 분리기 (평가시스템_구현명세.md 2-1). kiwipiepy split_into_sents로 경계 후보를 찾고 규칙으로 거른다.

원칙: 학생의 글을 고치지 않는다. 문장은 원문을 위치(offset)로 잘라낸 것이라 글자·공백이 그대로이고,
문장 사이에는 공백만 있다. 학생이 잘못 쓴 것(마침표 없이 이어 쓴 문장, 띄어쓰기·문장부호 실수, 줄바꿈 습관)은
그대로 남겨서 평가 항목이 지적하게 한다.

규칙
  1. 글자 보존   결과를 이어 붙이면 원문과 같다(앞뒤 공백만 뗀다). 글자를 더하거나 빼거나 바꾸지 않는다.
  2. 줄바꿈       줄바꿈은 항상 경계다. 문장이 줄바꿈을 가로지르지 않는다(학생이 나눈 줄이 문단이다).
  3. 부호 경계   줄바꿈이 아닌 자리의 경계는 앞 문장이 . ? ! … (뒤에 따옴표·괄호가 붙을 수 있음)로 끝날 때만 만든다.
                 kiwi가 부호 없는 자리에서 나눈 것은 버린다.
  4. 결정성       같은 글은 항상 같은 결과.
보정(경계만 옮기고 글자는 건드리지 않는다)
  - 앞 문장 끝에 '마침표 + 기호'로 매달린 제시문 기호 [가] (가) ⑵ [마] ‘용어’ '용어' "용어" <그림 1> 은
    경계를 그 기호 앞으로 옮겨 다음 문장 앞에 둔다.
  - 말줄임표·부호 연속(... … ?!)의 한가운데는 경계로 삼지 않고 부호 끝으로 옮긴다.
  - 부호 뒤에 공백과 여는 따옴표(' " ‘ “ 「 『)가 오면 kiwi가 놓쳐도 경계로 본다. 번호 목록('1. ')은 제외한다.
검수: python tools/test_split_sentences.py
"""
import re
from kiwipiepy import Kiwi

_kiwi = None
MARK = (r"(?:[⑴-⒇①-⑳]\s*[\(\[][가-힣A-Za-z]{1,2}[\)\]]"
        r"|[\(\[][가-힣A-Za-z]{1,2}[\)\]]|‘[^’]{1,20}’|'[^']{1,20}'|\"[^\"]{1,20}\"|<[^>]{1,15}>)")
_MARK_TAIL = re.compile(r"(?<=[.?!])\s*(" + MARK + r")$")
_TERM_END = re.compile(r"[.?!…]+[\"'”’)\]」』]*$")
_TERM = ".?!…"
# 부호 뒤에 공백과 여는 따옴표가 오면 경계 후보다(kiwi가 놓치는 '. "다음 문장..."'을 살린다).
_BEFORE_QUOTE = re.compile(r"[.?!…]+[\"'”’)\]」』]*(?=\s+['\"‘“「『])")
_LIST_NUM = re.compile(r"(?:^|\s)\d{1,2}\.$")   # '1. ' 같은 번호 목록은 끊지 않는다


def _line_sentences(line):
    """줄 하나를 문장으로 나눈다. 반환: 원문 조각(앞뒤 공백 제거)의 리스트."""
    global _kiwi
    if _kiwi is None:
        _kiwi = Kiwi()
    cuts = []
    for s in _kiwi.split_into_sents(line)[:-1]:
        a = cuts[-1] if cuts else 0
        b = s.end
        if b <= a:
            continue
        m = _MARK_TAIL.search(line[a:b].rstrip())
        if m:                                   # 매달린 제시문 기호는 다음 문장으로
            b = a + m.start(1)
        while b < len(line) and line[b] in _TERM:   # 부호 연속의 한가운데에서는 끊지 않는다
            b += 1
        if b <= a or b >= len(line.rstrip()):
            continue
        if not _TERM_END.search(line[a:b].rstrip()):   # 부호 없는 경계는 만들지 않는다
            continue
        cuts.append(b)
    for m in _BEFORE_QUOTE.finditer(line):
        if _LIST_NUM.search(line[:m.end()]):
            continue
        if 0 < m.end() < len(line.rstrip()):
            cuts.append(m.end())
    cuts = sorted(set(cuts))
    edges = [0] + cuts + [len(line)]
    return [p for p in (line[x:y].strip() for x, y in zip(edges, edges[1:])) if p]


def split_sentences(text):
    out = []
    for line in text.split("\n"):
        if line.strip():
            out += _line_sentences(line)
    return out


if __name__ == "__main__":
    import sys
    for s in split_sentences(sys.stdin.read()):
        print(s)
