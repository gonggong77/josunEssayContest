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
    return "\n".join(add_rest(out, text, spell)).strip(), dropped


ITEM_RE = re.compile(r"^\s*-\s*\[\s*오류\s*(\d+)\s*번?\s*\]")


def add_rest(out, raw, spell):
    """글 전체 검사 뒤 스승이 오류를 몇 개만 짚었으면(예: 3개) 나머지도 같은 꼴의 줄로 이어 붙인다.
    글 전체 검사(target=essay)에만 붙이고, '이 한 곳만 보시오'처럼 일부러 하나만 짚는 말에는 붙이지 않는다."""
    every = (spell or {}).get("all_errors") or (spell or {}).get("errors") or []
    raw_lines = raw.split("\n")
    said = {int(m.group(1)) for ln in raw_lines for m in [ITEM_RE.match(ln)] if m}
    if not said or (spell or {}).get("target") != "essay" or "한 곳" in raw or "하나만" in raw:
        return out
    rest = [f"- 「{e['origin']}」→「{e['revised']}」: {e.get('이유', '')}".rstrip(": ") for e in every if e.get("번호") not in said]
    if not rest:
        return out
    # 마지막 오류 줄 바로 뒤에 넣는다
    last = max((i for i, ln in enumerate(out) if PAIR_RE.search(ln) and ln.lstrip().startswith("-")), default=len(out) - 1)
    return out[:last + 1] + rest + out[last + 1:]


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
    gap = abs(goal - n)
    for m in nums:
        v = int(m.group(1).replace(",", ""))
        if v in (n, goal, gap):
            continue
        before = text[max(0, m.start() - 12):m.start()]
        if todo:
            want = goal if goal in todo and any(h in before for h in GOAL_HINT) else todo[0]
            todo.remove(want)
        else:   # 둘 다 이미 말했는데 또 틀린 숫자: 자릿수만 틀린 꼴(800 → 8000)이면 그 값으로(12/14 실제 모델)
            want = next((x for x in (goal, n, gap) if str(v).startswith(str(x)) and len(str(v)) == len(str(x)) + 1), None)   # 12/15 N10: 모자란 값도
            if want is None:
                continue
        new = f"{want:,}" if "," in m.group(1) else str(want)
        out.append(text[last:m.start()] + new + m.group(2))
        last = m.end()
        changed.append((m.group(0), new + m.group(2)))
    out.append(text[last:])
    return "".join(out), changed


# ---------- 줄여 따온 학생 문장 (2026-12-14) ----------
# 훈장님·스승이 학생 문장을 따오다 '동물원은 … 멸종 위기의…'처럼 끝을 줄이면 학생은 어느 문장인지 끝까지 못 본다.
# 따옴표 안 글이 '…'(또는 '...')로 끝나고 그 앞부분으로 시작하는(없으면 그 앞부분이 든) 학생 문장이 하나뿐이면 문장 전체로 바꾼다.
CLIP_RE = re.compile(r"(['‘\"“「])([^'’\"”」\n]{2,}?)\s*(?:…|\.{2,})\s*(['’\"”」])")


def _norm(s):
    return re.sub(r"\s+", " ", s).strip()


SAID_STRIP = re.compile(r"[\"'“”‘’「」ㅋㅎㅠㅜ]+")


def said_pool(said):
    """학생 말(대화 기록) → 따온 말을 찾을 곳: 말 한 문장씩, 그다음 말 전체. 스승은 따올 때 따옴표·웃음 글자를 떼고 옮긴다(Q2)."""
    sents, whole = [], []
    for s in said or []:
        t = _norm(SAID_STRIP.sub("", s or ""))
        if not t:
            continue
        sents += [x.strip() for x in re.split(r"(?<=[.?!])\s+", t) if x.strip()]
        whole.append(t)
    return sents, whole


def fill_quotes(text, sents, said=None):
    """반환 (학생에게 보일 말, 바꾼 것 [(원래, 바꾼)]). sents: [(번호, 문장)] 학생 글, said: [학생이 한 말] (대화 차례대로)
    찾는 차례(12/15 N11): 바로 앞 학생 말 → 학생 글 → 그 앞 학생 말. 학생 답을 받아 '옳거니, …'라 할 때 따온 말은 그 답이다.
    앞부분이 같은(startswith) 문장을 모든 곳에서 먼저 찾고, 없을 때만 그 조각이 든 문장을 찾는다.
    한 곳에서 서로 다른 문장이 둘 넘게 걸리면 애매하니 채우지 않는다."""
    if not text or not (sents or said) or not CLIP_RE.search(text):
        return text, []
    said = [x for x in said or [] if x and x.strip()]
    last_s, last_w = said_pool(said[-1:])
    old_s, old_w = said_pool(said[:-1])
    essay = [_norm(t) for _, t in sents or [] if isinstance(t, str) and t.strip()]
    pools = [last_s, last_w, essay, old_s, old_w]
    changed = []

    def put(m):
        head = _norm(m.group(2))
        for how in (lambda s_: s_.startswith(head), lambda s_: head in s_):
            for pool in pools:
                hits = {s_ for s_ in pool if how(s_)}
                if len(hits) > 1:
                    return m.group(0)
                if hits:
                    full = hits.pop().rstrip(".!?。 ")
                    changed.append((m.group(0), full))
                    return f"{m.group(1)}{full}{m.group(3)}"
        return m.group(0)

    return CLIP_RE.sub(put, text), changed


# ---------- 따온 말 뒤 조사 (2026-12-14 Q5) ----------
# 모델은 따온 말 뒤 조사를 '을'로 굳혀 쓴다("'…연락할 수 있다'을"). 따옴표 안 마지막 글자의 받침에 맞춘다.
JOSA_RE = re.compile(r"(을|를|은|는|이|가|과|와|으로|로|면)(?=[\s,.!?]|$)")
JOSA_PAIR = {"을": ("을", "를"), "를": ("을", "를"), "은": ("은", "는"), "는": ("은", "는"), "이": ("이", "가"), "가": ("이", "가"),
             "과": ("과", "와"), "와": ("과", "와"), "으로": ("으로", "로"), "로": ("으로", "로")}
QUOTE_SPAN = re.compile(r"'[^'\n]*'|‘[^’\n]*’|\"[^\"\n]*\"|“[^”\n]*”|「[^」\n]*」")


def _final(ch):
    """받침 번호(0=없음, 8=ㄹ), 한글이 아니면 None."""
    return (ord(ch) - 0xAC00) % 28 if "가" <= ch <= "힣" else None


def fix_josa(text):
    """반환 (고친 말, 바꾼 수). 따옴표로 닫힌 말 바로 뒤 조사를 그 말의 끝 글자 받침에 맞춘다."""
    if not text:
        return text, 0
    out, last, n = [], 0, 0
    for q in QUOTE_SPAN.finditer(text):
        m = JOSA_RE.match(text, q.end())
        if not m:
            continue
        inner = re.sub(r"[\s.…?!,~]+$", "", q.group(0)[1:-1])
        f = _final(inner[-1]) if inner else None
        if f is None:
            continue
        j = m.group(1)
        if j == "면":   # 12/15 Q5: "'…동물을'면" → "'…동물을'이라면", "'…느꼈다'면" → "'…느꼈다'라면"
            want = "라면" if inner[-1] == "다" or not f else "이라면"
        else:
            with_f, without_f = JOSA_PAIR[j]
            want = (without_f if f in (0, 8) else with_f) if j in ("으로", "로") else (with_f if f else without_f)
        if want == j:
            continue
        out.append(text[last:q.end()] + want)
        last = q.end() + len(j)
        n += 1
    out.append(text[last:])
    return "".join(out), n


# ---------- 상투어 변주 (2026-12-14 Q1) ----------
# 학습 데이터(목업 훈장님)의 맺음말·힌트 머리말이 굳어서 한 세션에 같은 말이 일곱 번 나왔다("그렇게 글에 보태면 훨씬 단단해지겠네").
# 알려진 상투어는 이 세션에서 아직 안 쓴 말로 바꾼다(세션마다 고르는 차례도 달리 해 세션끼리도 덜 겹치게).
STOCK = [
    (re.compile(r"(?:바로 )?그렇게 글에 보태면 (?:훨씬|한결) 단단해지(?:겠네|네)\.?"),
     ["그렇게 글에 보태면 훨씬 단단해지겠네.", "그 생각을 글에 옮기면 한결 나아지겠네.", "다음에 고쳐 쓸 때 꼭 살려 보게.",
      "이것만 챙겨도 글이 한결 또렷해지네.", "그 점을 글에 담으면 읽는 이가 더 잘 알아듣겠지.", "이 깨달음을 글에 고스란히 옮겨 보게나."]),
    (re.compile(r"괜찮네, 처음엔 다 어렵지\."),
     ["괜찮네, 처음엔 다 어렵지.", "걱정 말게, 누구나 처음엔 막히는 법일세.", "괜찮네, 천천히 생각해도 되네.", "그럴 수 있지, 서두를 것 없네."]),
    (re.compile(r"음, 그건 이 항목과는 조금 거리가 있네\."),
     ["음, 그건 이 항목과는 조금 거리가 있네.", "허허, 그 이야기는 잠시 접어 두세.", "그건 나중에 이야기하고, 지금 공부로 돌아오세."]),
    (re.compile(r"질문을 좁혀 보세\."),
     ["질문을 좁혀 보세.", "더 쉽게 물어보겠네.", "하나만 콕 집어 묻겠네.", "범위를 줄여 보세."]),
    (re.compile(r"이 공부는 여기까지 하세\."),
     ["이 공부는 여기까지 하세.", "이 항목은 이만하면 되었네.", "이번 공부는 여기서 매듭짓세.", "이 항목은 이쯤에서 마치세."]),
    (re.compile(r"바로 그것일세!"),
     ["바로 그것일세!", "옳게 짚었네!", "그렇지, 잘 보았네!", "맞네, 그게 요점일세!"]),
    (re.compile(r"좋은 생각일세!"),
     ["좋은 생각일세!", "그럴듯한 생각이구먼!", "제법 쓸 만한 생각일세!", "괜찮은 생각이네!"]),
    # 골든 B 12/15 G11: 표현 스승이 수업마다 같은 틀로 남은 오류를 알렸다
    (re.compile(r"아깝소\. 아직 한 곳이 남았구려\."),
     ["아깝소. 아직 한 곳이 남았구려.", "거의 다 되었소. 한 곳만 더 보시오.", "아직 손볼 곳이 하나 있구려."]),
    (re.compile(r"이번에도 한 곳이 남았구려\."),
     ["이번에도 한 곳이 남았구려.", "여전히 한 곳이 남아 있구려.", "그 자리가 아직 그대로구려."]),
    (re.compile(r"조금만 더 말해 주겠나\?"),
     ["조금만 더 말해 주겠나?", "한마디만 더 보태 주겠나?", "조금 더 풀어서 말해 보겠나?"]),
]
# 논제와 어긋난 글(독해력 수업)에서 '글에 보태라'는 맺음말은 엉뚱하다(L07). 이때는 이 말로 바꾼다.
TOPIC_CLOSE = "다음에는 논제를 먼저 읽고, 그 물음에 답하는 글을 써 보게."


def vary(text, used, seed=0, topic_lesson=False):
    """반환 (바꾼 말, 바꾼 수). used: 이 세션에서 학생에게 이미 보인 말들."""
    if not text:
        return text, 0
    seen = "\n".join(used or [])
    n = 0
    for k, (pat, forms) in enumerate(STOCK):
        def put(m, forms=forms, k=k):
            nonlocal n, seen
            if k == 0 and topic_lesson:
                pick = TOPIC_CLOSE
            else:
                start = (seed + k) % len(forms)
                order = forms[start:] + forms[:start]
                others = _pairs(text.replace(m.group(0), ""))
                fresh = [f for f in order if f not in seen and not (_pairs(f) & others)]
                pick = fresh[0] if fresh else min(order, key=seen.count)
            if pick != m.group(0):
                n += 1
            seen += "\n" + pick
            return pick
        text = pat.sub(put, text)
    return text, n


def is_stock(sentence):
    return any(p.search(sentence) for p, _ in STOCK)


STOCK_FORMS = {f for _, forms in STOCK for f in forms} | {TOPIC_CLOSE}
CLOSING_FORMS = set(next(forms for p, forms in STOCK if p.search("이 공부는 여기까지 하세.")))   # 수업 맺음말


def _pairs(sentence):
    """같은 뜻 겹침을 보는 낱말 쌍(낱말 앞 두 글자): '한결 또렷해졌네'와 '한결 또렷해지네'가 같게 잡힌다."""
    w = [x[:2] for x in re.findall(r"[가-힣]{2,}", sentence)]
    return set(zip(w, w[1:]))


def drop_inner_dupes(text):
    """12/15 N4: 한 말풍선 안에서 앞 문장과 같은 뜻을 되풀이하는 상투 문장을 뺀다. 반환 (말, 뺀 문장들)."""
    if not text:
        return text, []
    parts = re.split(r"(?<=[.?!])[ \t]+", text.strip())
    keep, dropped = [], []
    for p in parts:
        if (p.strip() in STOCK_FORMS or is_stock(p)) and any(_pairs(p) & _pairs(k) for k in keep):
            dropped.append(p)
            continue
        keep.append(p)
    return " ".join(keep), dropped


# ---------- 내용 수업 질문에 대상 문장 넣기 (2026-12-14 Q3) ----------
# 모델이 "같은 꼴로 시작하는 문장 하나를…"처럼 어느 문장인지 안 짚고 묻는다. 학생 글 문장을 하나도 따오지 않았으면
# 서버가 평가 근거 문장을 질문 바로 앞에 넣고, 막연한 질문 말머리는 '이 문장'으로 바꾼다.
VAGUE = [("같은 꼴로 시작하는 문장 하나를", "이 문장을"), ("끊긴 두 문장 사이에", "이 문장과 그 앞 문장 사이에"),
         ("그 부분에 구체적인", "이 문장에 구체적인"), ("이 부분을 어떻게 고치면", "이 문장을 어떻게 고치면")]


# 12/15 5차(066): 문장 표현 수업에서 모델이 "같은 꼴로 시작하는 짧은 문장 하나를 더 써 보겠나?"처럼 수업 목표(짜임을 다양하게)와
# 거꾸로 묻는다. '같은 꼴·같은 낱말로 시작'을 더 쓰라는 질문(바꾸라는 말 없이)은 바꿔 쓰라는 질문으로 바로잡는다.
SAME_START_Q = re.compile(r"같은 (?:꼴|낱말|말)로 시작하는[^?]*?(?:더 )?(?:써|쓰)[^?]*\?")
CHANGE_WORDS = re.compile(r"다른 짜임|바꿔|바꾸|바꾼")


def fix_same_start_question(text):
    """반환 (고친 말, 고쳤나)."""
    parts = re.split(r"(?<=[.?!])\s+", (text or "").strip())
    done = False
    for i, p in enumerate(parts):
        if SAME_START_Q.search(p) and not CHANGE_WORDS.search(p):
            parts[i] = SAME_START_Q.sub("이 문장을 다른 짜임으로 바꿔 써 보겠나?", p)
            done = True
    return (" ".join(parts), True) if done else (text, False)


def quotes_essay(text, sents):
    """말 속 따옴표 안에 학생 글 문장(6자 넘는 조각)이 있는가."""
    for q in QUOTE_SPAN.finditer(text or ""):
        piece = re.sub(r"[…]|\.{2,}", "", q.group(0)[1:-1]).strip(" .")
        if any((len(piece) >= 6 and piece in t) or (len(t.rstrip(". ")) >= 2 and t.rstrip(". ") in piece) for _, t in sents):
            return True
    return False


def fill_target(text, clause, sents):
    """반환 (고친 말, 넣었나). clause: "자네 글의 N번째 문장 '…'를 다시 보게." 질문(?)이 있고 글 문장을 하나도 안 따왔을 때만."""
    # 짚을 말이 논제일 때(글 문장이 아님) 모델이 이미 그 말을 했으면 또 넣지 않는다(12/15 연기 시험: "논제는 …" 두 번)
    if not text or not clause or "?" not in text or quotes_essay(text, sents) or clause in text:
        return text, False
    parts = re.split(r"(?<=[.?!])\s+", text.strip())
    qi = next(i for i, p in enumerate(parts) if "?" in p)
    q = parts[qi]
    for a, b in VAGUE:
        q = q.replace(a, b)
    parts[qi] = clause + " " + q
    return " ".join(parts), True
