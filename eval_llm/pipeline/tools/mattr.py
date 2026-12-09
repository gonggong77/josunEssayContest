"""MATTR 측정 (평가LLM_판정기준_확정안.md 4-5). kiwipiepy, 창 50.
조건: 제시문 기호 제거 / 사용자 사전 '제시문' / 명사 NNG·NNP, 동사 VV·형용사 VA 기본형 / 불용어 17개 / 제외 명사 점·때·제시문
"""
import re
from kiwipiepy import Kiwi

STOP_V = {'하다','있다','되다','않다','이다','같다','그렇다','이렇다','통하다','대하다','위하다',
          '따르다','나다','가지다','보다','지니다','없다'}
STOP_N = {'점', '때', '제시문'}
LABEL = re.compile(r"[⑴-⒇①-⑳]?\s*[\(\[][가-힣A-Za-z]{1,2}[\)\]]")
_kiwi = None

def lemmas(text, exclude=()):
    """내용어 기본형 목록. exclude: LLM이 핵심 용어로 판정해 뺄 단어(최대 5개, 4-5)."""
    global _kiwi
    if _kiwi is None:
        _kiwi = Kiwi(); _kiwi.add_user_word("제시문", "NNG", 10)
    out = []
    for t in _kiwi.tokenize(LABEL.sub(' ', text)):
        if t.tag in ('NNG', 'NNP'):
            w = t.form
            if w in STOP_N: continue
        elif t.tag in ('VV', 'VA'):
            w = t.form + '다'
            if w in STOP_V: continue
        else:
            continue
        if w not in exclude: out.append(w)
    return out

def mattr(tokens, window=50):
    """내용어가 창보다 적으면 None(측정 불가, 4-5 5번)."""
    if len(tokens) < window: return None
    r = [len(set(tokens[i:i+window])) / window for i in range(len(tokens) - window + 1)]
    return sum(r) / len(r)
