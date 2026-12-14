"""논제 코드 검사 v3 — 느슨한 기준 (사용자 결정, 2026-12-08).

문제로 보는 것은 세 가지뿐: 답이 너무 뻔한 논제, 문장이 말이 안 되는 논제, 사실과 틀린 논제.
학생이 읽고 글을 한번 써 볼 만하면 끝맺음 꼴은 따지지 않는다("~인가?", "~할 수 있는가?", "~행복해지는가?" 허용).
"뻔함·비문"은 정규식으로 판단하지 않는다(v2에서 좋은 논제까지 떨어뜨렸음). 코드는 아래만 본다.
- 형식: 빈 문장, 물음표, 길이, 한국어만(한자·외국어 금지, AI·SNS 같은 대문자 약어와 K-pop·e스포츠만 허용), 같은 단어 반복, 제목·메타 표현
- 사실 오류로 확인된 전제: 무상급식 가격 인상·확대, 지난 쟁점(코로나 마스크 등)
- 이전에 따로 정한 제외(사용자 결정): 민감 주제(성소수자 등), 피해자에게 책임 지우기, 방법·사례 나열형
이전의 엄격한 검사는 topic_filters_v2e.py(끝맺음 허용 목록 등), topic_filters_v2a.py에 남아 있다.
"""
import re

# gen_kw.py가 키워드 후보를 거를 때 쓴다(논제 검사에는 쓰지 않음).
ADULT = re.compile(r"(원격 ?근무|재택|직장인|사무실|연금|주식|증권|펀드|대출|금리|부동산|은퇴|노후|재외공관|관세|재산세|승진|급여|세율|임대 ?주택)")
SENSITIVE = re.compile(r"(소수자|트랜스젠더|동성애|성별 분리|낙태|종교|인종|성적 ?지향)")
OUTDATED = re.compile(r"(마스크 착용|코로나|거리 ?두기)")
FACT_ERROR = re.compile(r"(급식\S* (가격|값|비용)\S* (올|인상)|급식비를? (올|인상)|(무상|무료) ?급식\S* .*(확대|도입)|급식을 모든 학생에게)")
INAPPROPRIATE = re.compile(r"피해(자|를 입은|학생)\S* .*(신원|공개|전학|책임)")
LISTING = re.compile(r"(방안|방법|대책|해결책|사례)(은|는|이)? 무엇|무엇이며|어떻게 해야")

# 한국어만: 한글·숫자·공백·문장부호 외 문자는 탈락. 라틴 문자는 대문자 약어와 예외 표기만.
NON_KOREAN = re.compile(r"[^가-힣0-9A-Za-z\s.,?!·~'\"()%\-–/:]")
LATIN_OK = {"K-pop", "K-POP", "e스포츠"}
LATIN_TOKEN = re.compile(r"[A-Za-z][A-Za-z\-]*")


def language_issue(q):
    """한국어가 아닌 문자·영어 단어가 섞였으면 이유, 아니면 None."""
    if NON_KOREAN.search(q):
        return "외국 문자 섞임"
    for m in LATIN_TOKEN.finditer(q):
        w = m.group(0)
        if not (re.fullmatch(r"[A-Z]{1,5}", w) or any(w in ok for ok in LATIN_OK)):
            return "영어 섞임"
    return None


def format_issue(q):
    """형식 검사(사용자가 준 학습 데이터용): 한국어·물음표만. 통과하면 None."""
    if not isinstance(q, str) or not q.strip():
        return "빈 논제"
    q = q.strip()
    if not q.endswith("?"):
        return "물음표 없음"
    return language_issue(q)


def check(q, category=None):
    """생성 데이터 검사. 통과하면 None, 아니면 탈락 이유 문자열."""
    r = format_issue(q)
    if r:
        return r
    q = q.strip()
    if len(q) < 8 or len(q) > 80:
        return "길이"
    if re.search(r"(\b[가-힣A-Za-z]{2,}\b) \1\b", q):
        return "단어 반복(오타)"
    if ":" in q or "논제" in q:
        return "제목·메타 표현"
    if FACT_ERROR.search(q) or OUTDATED.search(q):
        return "사실과 틀린 전제·지난 쟁점"
    if SENSITIVE.search(q):
        return "민감 주제"
    if INAPPROPRIATE.search(q):
        return "부적절한 질문(피해자 부담)"
    if LISTING.search(q):
        return "방법·사례 나열형"
    return None


LIKE_END = re.compile(r"(처럼|같이|듯이)$")
OBJ_END = re.compile(r"(을|를)$")


def _adnominal(w):
    """관형형 어미로 끝나는 꼴(끄는·하던·정한·버려진). 받침 ㄴ 전체로 보면 '일반 진료처럼'의 '일반'까지 걸려서 좁혔다."""
    return len(w) >= 2 and w[-1] in "는던한된진"


def awkward_issue(q):
    """생성 논제의 문장 꼬임(서비스 검수에서 씀, 학습 데이터 검사 check()와 따로). 통과하면 None.
    비유 겹침: '처럼·같이·듯이'가 붙은 말 앞에 목적어가 있는 관형절이 또 붙은 꼴
    ("…전등을 끄는 캠페인처럼 전기 절약을 강제해도 되는가?" — 12-14 앱 QA U9).
    "전자담배를 담배처럼", "일본 제품 불매운동처럼", "사람처럼 생긴"은 통과(학습용 논제 2,200개 중 걸리는 것 0개)."""
    words = (q or "").split()
    for i, w in enumerate(words):
        m = LIKE_END.search(w)
        if not m or len(w) == len(m.group(0)) or w.endswith("똑같이") or i < 2:
            continue
        if _adnominal(words[i - 1]) and OBJ_END.search(words[i - 2]):
            return "비유 겹침(관형절+처럼)"
    return None


BAD_INSTR = re.compile(r"(분석|설명하|비교하|탐구|서술|조사)")
DEFAULT_INSTR = "자신의 입장을 정하고 근거를 들어 논하시오."

STOP = {"청소", "학생", "우리", "사회", "어느", "무엇", "어떻", "어떤", "있는", "있을", "있다", "할까", "해야", "되어", "위한",
        "대해", "논하", "자신", "입장", "근거", "것이", "것은", "수있", "인가", "는가", "더욱", "가장", "현대", "오늘"}


def _stems(s):
    return {w[:2] for w in re.findall(r"[가-힣A-Za-z]{2,}", s)} - STOP


def too_similar(a, b, th=0.5, ignore=frozenset()):
    x, y = _stems(a) - ignore, _stems(b) - ignore
    return bool(x and y) and len(x & y) / min(len(x), len(y)) >= th


def duplicates(questions, th=0.8):
    """중복 검사(사용자가 준 학습 데이터용): 똑같거나 거의 같은 논제 쌍의 번호를 돌려준다."""
    norm = [re.sub(r"\s+", "", q or "") for q in questions]
    out = []
    for i in range(len(questions)):
        for j in range(i + 1, len(questions)):
            if norm[i] == norm[j] or too_similar(questions[i], questions[j], th):
                out.append((i, j))
    return out


def grounded(q, text, title=""):
    """논제가 기사 핵심어를 2개 이상 공유하고, 그중 하나는 기사 제목에 있는지."""
    common = _stems(q) & _stems(text)
    return len(common) >= 2 and (not title or bool(common & _stems(title)))


def pick(cands, k=2, exclude=(), ignore_text="", ground_text=None, ground_title="", category=None):
    """검사 통과 + 서로·exclude와 비슷하지 않은 논제를 k개까지 고른다(기본 2개)."""
    out = []
    ig = _stems(ignore_text)
    for c in cands:
        q = c.get("question") if isinstance(c, dict) else None
        if check(q, category):
            continue
        if any(too_similar(q, o["question"], ignore=ig) for o in out) or any(too_similar(q, e, ignore=ig) for e in exclude):
            continue
        if ground_text is not None and not grounded(q, ground_text, ground_title):
            continue
        ins = str(c.get("instruction") or "").strip()
        if not ins or BAD_INSTR.search(ins) or language_issue(ins) or len(ins) > 60 or not re.search(r"(시오|세요|하라)\.?$", ins):
            ins = DEFAULT_INSTR
        out.append({"question": q.strip(), "instruction": ins})
        if len(out) == k:
            break
    return out
