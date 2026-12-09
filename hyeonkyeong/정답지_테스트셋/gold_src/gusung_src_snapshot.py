# %% [markdown]
# # 구성 스승(이이 선생) — 도식 수업 프로토타입
#
# 훈장님 에이전트가 학생 글을 도식으로 바꾼 **도식정답지**를 넘기면, 구성 스승은 LLM 없이 규칙만으로 수업을 진행한다.
# 이 노트북은 (1) 도식정답지 형식과 검증, (2) 가상의 훈장님 출력, (3) 수업 세션(상태 머신), (4) 시나리오 검증,
# (5) 구성 스승 호출 조건과 정답지 생성 호출(가짜 LLM 검증 + 실제 A.X 4.0 Light 시험)을 담는다.
#
# ## 확정된 규칙
# | 항목 | 내용 |
# |---|---|
# | 정답지 | 학생 글의 충실한 변환(빠진 요소를 보강하지 않는다). 훈장님이 만들어 넘긴다 |
# | 도형 5종 | 단말(문제·결론), 사각형(주장), 평행사변형(근거), 육각형(전제), 마름모(반론). 화살표는 학생이 직접 연결 |
# | 학생 조작 | 도형 놓기, 글귀 놓기(보기에서 선택), 화살표 연결. 제출 또는 "잘 모르겠어요" 버튼 둘 중 하나만 누를 수 있다 |
# | 시작 | 시작(문제) 단말과, 글에 결론이 있으면 끝(결론) 단말만 보인다. 결론은 없어도 된다(예: 주장-근거1-근거2-근거3) |
# | 화살표 | 근거·전제→주장, 반론→주장, 근거→반론, **근거→근거**(근거를 다시 받치는 근거, 사슬 가능), 문제→주장, 주장→결론. 근거→결론은 불가. 순환 불가, 모든 근거·전제·반론은 끝내 주장에 닿아야 한다 |
# | 힌트1 | 중간 노드의 도형 50%(내림) 공개 |
# | 힌트2 | 도형·화살표 100% 공개(글귀는 비어 있음) |
# | 힌트3 | 글귀 50%(내림) 공개 |
# | 힌트4 | 글귀 100% 공개 → 수업 종료 |
# | 힌트로 넘어갈 때 | 학생이 맞게 놓은 조각(도형·글귀·화살표)은 남기고, 틀린 것만 지운다 |
# | 오답 | 안내 없음, 시도 횟수 무제한, 힌트 자동 지급 없음 |
# | 보기 | 정답 글귀만 순서를 섞어서 제시 |
# | 종료 | 하드코딩 마무리 멘트. 힌트 없이 첫 제출에 정답이면 특별 멘트. 이후 훈장님 에이전트로 복귀 |

# %%
import copy
import random
import re
from dataclasses import dataclass

# 도형 5종 (도식구성도.png)
SHAPE_LABEL = {
    "terminal": "단말",
    "rect": "사각형",
    "parallelogram": "평행사변형",
    "hexagon": "육각형",
    "diamond": "마름모",
}
SHAPES = tuple(SHAPE_LABEL)

# 노드 종류 → 도형
NODE_SHAPE = {
    "start": "terminal",      # 문제(시작)
    "end": "terminal",        # 결론(끝)
    "claim": "rect",          # 주장
    "evidence": "parallelogram",  # 근거
    "premise": "hexagon",     # 전제
    "counter": "diamond",     # 반론
}
TERMINALS = ("start", "end")

# 허용되는 화살표 (양 끝 도형이 의미를 정한다)
#   단말과 연결 = 흐름 / 근거·전제 → 주장 = 뒷받침 / 반론 → 주장 = 반박 / 근거 → 반론 = 재반박
#   근거 → 근거 = 근거를 다시 받치는 근거(2단 이상의 사슬). 근거 → 결론은 허용하지 않는다(결론은 주장에서만 이어진다)
ALLOWED_EDGES = {
    ("start", "claim"), ("claim", "end"),
    ("evidence", "claim"), ("premise", "claim"),
    ("counter", "claim"), ("evidence", "counter"),
    ("evidence", "evidence"),
}

# 이이 선생의 하드코딩 문구 (초안: 말투와 내용은 팀에서 다듬을 것)
INSTRUCTIONS = {
    0: "글의 처음과 끝만 보이오. 그 사이를 도형과 글귀로 채워, 이 글의 짜임을 완성해 보시오.",
    1: "도식의 절반을 보여 주었소. 남은 도형과 글귀를 채워 보시오.",
    2: "도식의 모양을 모두 보여 주었소. 빈 도형에 알맞은 글귀를 넣어 보시오.",
    3: "글귀의 절반을 보여 주었소. 남은 글귀를 넣어 보시오.",
}
ENDINGS = {
    "normal": "수업은 여기까지요. 글의 짜임을 눈으로 보았으니, 다음 글을 쓸 때 이 도식을 떠올려 보시오.",
    "perfect": "참으로 훌륭하오! 도움 없이 단번에 글의 짜임을 짚어 냈구려. 글의 뼈대를 보는 눈이 이미 트였소.",
}

# %% [markdown]
# ## 1. 도식정답지 형식과 검증
#
# 훈장님이 넘기는 정답지는 노드 목록과 엣지 목록이다. 화살표의 의미는 양 끝 노드 종류로 정해지므로 엣지에는 방향만 둔다.
#
# ```
# {"topic": str,
#  "nodes": [{"id": str, "type": start|end|claim|evidence|premise|counter, "text": str}],
#  "edges": [{"from": id, "to": id}]}
# ```
#
# 시작(문제) 단말은 정확히 1개, 끝(결론) 단말은 0개 또는 1개다. 결론이 없는 글은 끝 단말 없이 정답지를 만든다.
#
# 글귀(text)는 서로 겹치면 안 된다. 학생이 글귀를 어느 도형에 놓았는지 글귀로 판정하기 때문이다.
# 정답지가 이 검증을 통과하지 못하면 수업을 시작하지 않고 훈장님에게 돌려보낸다.

# %%
class AnswerKeyError(ValueError):
    """훈장님이 넘긴 도식정답지가 규칙에 맞지 않을 때."""


def validate_answer_key(key):
    """정답지를 검사하고, 글귀 앞뒤 공백을 정리한 사본을 돌려준다. 문제가 있으면 AnswerKeyError."""
    nodes, edges = key.get("nodes"), key.get("edges")
    if not isinstance(nodes, list) or not isinstance(edges, list):
        raise AnswerKeyError("정답지에는 nodes 목록과 edges 목록이 있어야 한다")

    problems = []
    by_id, texts = {}, set()
    for n in nodes:
        nid, typ, text = n.get("id"), n.get("type"), n.get("text")
        if not isinstance(nid, str) or not nid:
            problems.append(f"노드 id가 비었다: {n!r}")
            continue
        if nid in by_id:
            problems.append(f"노드 id가 겹친다: {nid}")
            continue
        if re.match(r"^stu\d+$", nid):
            problems.append(f"노드 id는 학생 조각 id(stuN)와 겹치면 안 된다: {nid}")
        if typ not in NODE_SHAPE:
            problems.append(f"알 수 없는 노드 종류: {nid} → {typ!r}")
        if not isinstance(text, str) or not text.strip():
            problems.append(f"글귀가 비었다: {nid}")
        elif text.strip() in texts:
            problems.append(f"글귀가 겹친다: {text.strip()!r}")
        else:
            texts.add(text.strip())
        by_id[nid] = n

    types = [n.get("type") for n in by_id.values()]
    if types.count("start") != 1:
        problems.append(f"시작(문제) 단말은 정확히 1개여야 한다(현재 {types.count('start')}개)")
    if types.count("end") > 1:   # 결론이 없는 글도 있으므로 끝 단말은 없어도 된다
        problems.append(f"끝(결론) 단말은 0개 또는 1개여야 한다(현재 {types.count('end')}개)")
    if types.count("claim") < 1:
        problems.append("주장(사각형)이 1개 이상 있어야 한다")

    touched, seen_edges = set(), set()
    for e in edges:
        a, b = e.get("from"), e.get("to")
        if a not in by_id or b not in by_id:
            problems.append(f"엣지가 없는 노드를 가리킨다: {a!r} → {b!r}")
            continue
        if (a, b) in seen_edges:
            problems.append(f"엣지가 겹친다: {a} → {b}")
        seen_edges.add((a, b))
        pair = (by_id[a].get("type"), by_id[b].get("type"))
        if pair not in ALLOWED_EDGES:
            problems.append(f"허용되지 않는 화살표: {a}({pair[0]}) → {b}({pair[1]})")
        touched.update((a, b))
    for nid in by_id:
        if nid not in touched:
            problems.append(f"어디에도 연결되지 않은 노드: {nid}")

    # 근거 → 근거 사슬: 돌고 돌면 안 되고, 모든 근거·전제·반론은 끝내 주장에 닿아야 한다
    out = {}
    for a, b in seen_edges:
        if a in by_id and b in by_id:
            out.setdefault(a, []).append(b)
    for nid, n in by_id.items():
        if n.get("type") not in ("evidence", "premise", "counter"):
            continue
        stack, seen, hits_claim, cyc = [nid], set(), False, False
        while stack:
            cur = stack.pop()
            for nxt in out.get(cur, []):
                if nxt == nid:
                    cyc = True
                if by_id[nxt].get("type") == "claim":
                    hits_claim = True
                if nxt not in seen:
                    seen.add(nxt)
                    stack.append(nxt)
        if cyc:
            problems.append(f"화살표가 돌고 돈다: {nid}")
        elif not hits_claim:
            problems.append(f"주장에 닿지 않는 노드: {nid}")

    if problems:
        raise AnswerKeyError("\n".join(problems))
    return {
        "topic": key.get("topic", ""),
        "nodes": [{"id": n["id"], "type": n["type"], "text": n["text"].strip()} for n in nodes],
        "edges": [{"from": e["from"], "to": e["to"]} for e in edges],
    }

# %% [markdown]
# ## 2. 가상의 훈장님 출력
#
# 실제로는 훈장님 에이전트(LLM)가 학생 글을 읽고 정답지를 만든다. 여기서는 그 결과를 손으로 만든 가짜로 대신한다.
# 정답지 A는 도식구성도.png의 예시와 같다(중간 노드 5개 → 홀수 내림 확인용).
# 정답지 B는 같은 주장을 받치는 근거가 둘이라 두 근거의 자리가 서로 바뀌어도 정답이 되는 경우를 확인하는 용도다.

# %%
FAKE_ESSAY_A = (
    "중학생의 휴대폰 사용을 제한해야 할까? 나는 밤 시간 사용은 제한해야 한다고 생각한다. "
    "잠은 성장에 중요한데, 밤늦게까지 휴대폰을 쓰면 수면 시간이 줄어들기 때문이다. "
    "물론 휴대폰을 학습에도 쓰니 제한하면 곤란하다는 의견이 있다. "
    "그러나 학습은 낮에도 얼마든지 할 수 있다. "
    "따라서 밤 10시 이후에는 휴대폰 사용을 제한해야 한다."
)


def fake_hunjang_answer_key_a():
    """(가상) 훈장님이 FAKE_ESSAY_A를 변환해 넘긴 정답지."""
    return {
        "topic": "중학생 휴대폰 사용을 제한해야 할까?",
        "nodes": [
            {"id": "q", "type": "start", "text": "문제: 휴대폰 제한?"},
            {"id": "p1", "type": "premise", "text": "전제: 잠이 성장에 중요하다"},
            {"id": "e1", "type": "evidence", "text": "근거: 수면 시간이 줄어든다"},
            {"id": "c", "type": "claim", "text": "주장: 밤 시간 제한이 필요하다"},
            {"id": "k", "type": "counter", "text": "반론: 학습에도 쓴다"},
            {"id": "e2", "type": "evidence", "text": "근거: 학습은 낮에도 가능하다"},
            {"id": "z", "type": "end", "text": "결론: 밤 10시 이후 제한한다"},
        ],
        "edges": [
            {"from": "q", "to": "c"},
            {"from": "p1", "to": "c"},
            {"from": "e1", "to": "c"},
            {"from": "k", "to": "c"},
            {"from": "e2", "to": "k"},
            {"from": "c", "to": "z"},
        ],
    }


def fake_hunjang_answer_key_b():
    """(가상) 같은 주장을 받치는 근거가 둘인 짧은 글의 정답지."""
    return {
        "topic": "교복을 꼭 입어야 할까?",
        "nodes": [
            {"id": "q", "type": "start", "text": "문제: 교복 착용?"},
            {"id": "c", "type": "claim", "text": "주장: 교복은 자율화해야 한다"},
            {"id": "e1", "type": "evidence", "text": "근거: 활동하기 불편하다"},
            {"id": "e2", "type": "evidence", "text": "근거: 개성을 드러내기 어렵다"},
            {"id": "z", "type": "end", "text": "결론: 착용을 자율에 맡긴다"},
        ],
        "edges": [
            {"from": "q", "to": "c"},
            {"from": "e1", "to": "c"},
            {"from": "e2", "to": "c"},
            {"from": "c", "to": "z"},
        ],
    }


def fake_hunjang_answer_key_c():
    """(가상) 결론이 없는 글(주장-근거1-근거2-근거3)의 정답지. 끝 단말이 없다."""
    return {
        "topic": "학교 급식에 채식 메뉴를 늘려야 할까?",
        "nodes": [
            {"id": "q", "type": "start", "text": "문제: 채식 급식?"},
            {"id": "c", "type": "claim", "text": "주장: 채식 메뉴를 늘려야 한다"},
            {"id": "e1", "type": "evidence", "text": "근거: 환경 부담이 줄어든다"},
            {"id": "e2", "type": "evidence", "text": "근거: 채식하는 학생도 먹을 수 있다"},
            {"id": "e3", "type": "evidence", "text": "근거: 영양 균형을 배울 수 있다"},
        ],
        "edges": [
            {"from": "q", "to": "c"},
            {"from": "e1", "to": "c"},
            {"from": "e2", "to": "c"},
            {"from": "e3", "to": "c"},
        ],
    }


KEY_A = validate_answer_key(fake_hunjang_answer_key_a())
KEY_B = validate_answer_key(fake_hunjang_answer_key_b())
KEY_C = validate_answer_key(fake_hunjang_answer_key_c())
print("정답지 A·B·C 검증 통과")

# %% [markdown]
# ## 3. 수업 세션 (구성 스승 본체)
#
# `start_lesson(정답지)`가 세션을 만든다. 이후 학생 조작은 UI가 세션에 직접 전달하고, 수업이 끝나면 `LessonResult`가 훈장님에게 돌아간다.
#
# 판정은 **글귀로 식별한 도식 비교**다. 글귀가 겹치지 않으므로 "(도형 종류, 글귀)" 집합과 "(앞 글귀 → 뒤 글귀)" 화살표 집합이 정답지와 같으면 정답이다.
# 그래서 같은 주장을 받치는 두 근거처럼 구조상 자리가 같은 도형은 서로 바뀌어도 정답이다.
#
# 힌트 단계로 넘어가면 그 단계의 공개 상태가 새로 만들어지고, 학생이 맞게 놓은 조각은 거기에 옮겨진다.
# - 도형: 글귀가 정답지 노드의 글귀이고 도형 종류가 그 노드와 같으면 남긴다. 글귀 없이 놓은 도형은 어느 노드인지 알 수 없어 지운다.
# - 힌트로 주어진 빈 도형에 넣은 글귀: 구조상 같은 자리의 노드 글귀일 때만 남긴다(최종 판정과 같은 기준).
# - 화살표: 학생이 놓은 것 중 양 끝 조각이 남아 있고 정답지와 일치하는 것만 남긴다.

# %%
@dataclass
class Piece:
    pid: str
    shape: str
    text: str | None = None
    shape_locked: bool = False   # 힌트나 시작 단말로 주어진 도형(지울 수 없음)
    text_locked: bool = False    # 힌트로 주어진 글귀(바꿀 수 없음)


@dataclass
class LessonResult:
    """수업이 끝나고 훈장님 에이전트에게 돌려주는 값."""
    ending: str               # "perfect"(힌트 없이 첫 제출 정답) | "normal"
    hints_used: int           # 0~4
    solved_by_student: bool   # 학생이 정답을 맞혀서 끝났는지(False면 힌트4 공개로 끝남)
    attempts: int             # 제출 횟수
    message: str              # 이이 선생의 마무리 멘트


class LessonError(RuntimeError):
    """지금 단계에서 할 수 없는 조작."""


class LessonSession:
    FREE_BUILD_STAGES = (0, 1)   # 이 단계에서만 학생이 도형·화살표를 놓을 수 있다

    def __init__(self, answer_key, seed=None):
        self.key = validate_answer_key(answer_key)
        self._by_id = {n["id"]: n for n in self.key["nodes"]}
        self._node_by_text = {n["text"]: n for n in self.key["nodes"]}
        self._nbrs = {nid: (frozenset(e["from"] for e in self.key["edges"] if e["to"] == nid),
                            frozenset(e["to"] for e in self.key["edges"] if e["from"] == nid))
                      for nid in self._by_id}   # 노드별 (들어오는 이웃, 나가는 이웃)
        self._mid = [n["id"] for n in self.key["nodes"] if n["type"] not in TERMINALS]
        rng = random.Random(seed)
        self._shape_order = rng.sample(self._mid, len(self._mid))   # 힌트1에서 먼저 공개할 도형 순서
        self._text_order = rng.sample(self._mid, len(self._mid))    # 힌트3에서 먼저 공개할 글귀 순서
        self._option_order = rng.sample(self._mid, len(self._mid))  # 보기 표시 순서
        self.hints_used = 0
        self.attempts = 0
        self.result = None
        self._seq = 0
        self._build_state(0)

    # ---- 상태 구성 -------------------------------------------------
    def _build_state(self, stage, carry=None):
        """힌트 단계의 공개 상태를 만든다. carry=(이전 조각, 이전 화살표)가 있으면 학생이 맞게 놓은 것은 남긴다."""
        self.pieces, self.edges = {}, {}
        for n in self.key["nodes"]:
            if n["type"] in TERMINALS:
                self.pieces[n["id"]] = Piece(n["id"], "terminal", n["text"], True, True)
        k = len(self._mid) // 2   # 중간 노드 기준, 홀수면 내림
        if stage >= 1:
            shown = set(self._shape_order[:k]) if stage == 1 else set(self._mid)
            for nid in shown:
                n = self._by_id[nid]
                self.pieces[nid] = Piece(nid, NODE_SHAPE[n["type"]], None, True, False)
            visible = shown | {n["id"] for n in self.key["nodes"] if n["type"] in TERMINALS}
            for e in self.key["edges"]:
                if e["from"] in visible and e["to"] in visible:
                    self.edges[(e["from"], e["to"])] = True   # True = 고정(지울 수 없음)
        if stage >= 3:
            reveal = set(self._text_order[:k]) if stage == 3 else set(self._mid)
            for nid in reveal:
                self.pieces[nid].text = self._by_id[nid]["text"]
                self.pieces[nid].text_locked = True
        if carry:
            self._carry_over(*carry)

    def _equivalent(self, u, v):
        """두 노드가 구조상 같은 자리인지(종류가 같고 들어오고 나가는 이웃이 같다)."""
        return u == v or (self._by_id[u]["type"] == self._by_id[v]["type"] and self._nbrs[u] == self._nbrs[v])

    def _carry_over(self, old_pieces, old_edges):
        """힌트로 상태를 새로 만든 뒤, 이전에 학생이 맞게 놓은 글귀·도형·화살표를 옮겨 온다.

        맞게 놓았다는 기준
          · 학생이 놓은 도형: 글귀가 정답지 노드의 글귀이고 도형 종류가 그 노드와 같다(글귀 없는 도형은 버린다).
          · 힌트로 주어진 빈 도형에 넣은 글귀: 그 자리의 노드와 글귀의 노드가 구조상 같은 자리여야 한다.
          · 화살표: 양 끝 조각이 남아 있고 정답지 화살표와 일치한다. 학생이 놓은 화살표만 옮긴다.
        """
        mapping, filled = {}, set()      # 이전 조각 id → 새 조각 id / 이번에 글귀를 채운 새 조각
        for p in old_pieces.values():
            if p.pid in self._by_id and self._by_id[p.pid]["type"] in TERMINALS:
                mapping[p.pid] = p.pid
        for p in old_pieces.values():
            if p.pid in mapping or p.text is None:
                continue
            v = self._node_by_text.get(p.text)
            if v is None or NODE_SHAPE[v["type"]] != p.shape:
                continue
            shown = self.pieces.get(v["id"])
            if shown is not None and shown.text == p.text:   # 이 글귀는 힌트로 이미 공개되어 있다(중복해서 놓지 않는다)
                mapping[p.pid] = v["id"]
                continue
            if p.pid in self._by_id:     # 힌트로 주어졌던 빈 도형: 자리가 같을 때만 인정
                if not self._equivalent(p.pid, v["id"]):
                    continue
                cands = [p.pid, v["id"]]
            else:                        # 학생이 직접 놓은 도형: 글귀의 노드 자리로 간다
                cands = [v["id"]]
            for t in cands:
                q = self.pieces.get(t)
                if q is None:
                    continue
                if q.text is None and t not in filled:
                    q.text = p.text
                    filled.add(t)
                    mapping[p.pid] = t
                    break
                if q.text == p.text:     # 같은 글귀가 힌트로 이미 공개되어 있다
                    mapping[p.pid] = t
                    break
            else:
                if p.pid not in self._by_id and v["id"] not in self.pieces:
                    # 아직 공개되지 않은 자리(힌트1): 학생이 놓은 조각을 그대로 둔다
                    self.pieces[p.pid] = Piece(p.pid, p.shape, p.text)
                    mapping[p.pid] = p.pid
        node_of = {pid: (self._node_by_text[q.text]["id"] if q.text else pid) for pid, q in self.pieces.items()}
        want = {(e["from"], e["to"]) for e in self.key["edges"]}
        for (a, b), locked in old_edges.items():
            na, nb = mapping.get(a), mapping.get(b)
            if locked or na is None or nb is None or (na, nb) in self.edges:
                continue
            if (node_of[na], node_of[nb]) in want:
                self.edges[(na, nb)] = False

    def _require_open(self):
        if self.result is not None:
            raise LessonError("수업이 이미 끝났다")

    def _new_pid(self):
        self._seq += 1
        return f"stu{self._seq}"

    # ---- 학생 조작 -------------------------------------------------
    def place_shape(self, shape):
        self._require_open()
        if self.hints_used not in self.FREE_BUILD_STAGES:
            raise LessonError("도형이 모두 주어졌다")
        if shape not in SHAPES:
            raise LessonError(f"없는 도형: {shape!r}")
        pid = self._new_pid()
        self.pieces[pid] = Piece(pid, shape)
        return pid

    def remove_piece(self, pid):
        self._require_open()
        p = self._piece(pid)
        if p.shape_locked:
            raise LessonError("주어진 도형은 지울 수 없다")
        del self.pieces[pid]
        for e in [e for e in self.edges if pid in e]:
            del self.edges[e]

    def put_text(self, pid, text):
        """보기에 있는 글귀를 도형에 놓는다. 이미 놓인 글귀가 있으면(고정이 아닐 때) 바꾼다."""
        self._require_open()
        p = self._piece(pid)
        if p.text_locked:
            raise LessonError("주어진 글귀는 바꿀 수 없다")
        if text not in self.options():
            raise LessonError(f"보기에 없는 글귀: {text!r}")
        p.text = text

    def clear_text(self, pid):
        self._require_open()
        p = self._piece(pid)
        if p.text_locked:
            raise LessonError("주어진 글귀는 지울 수 없다")
        p.text = None

    def connect(self, a, b):
        self._require_open()
        if self.hints_used not in self.FREE_BUILD_STAGES:
            raise LessonError("화살표가 모두 주어졌다")
        self._piece(a), self._piece(b)
        if a == b or (a, b) in self.edges:
            raise LessonError("이어질 수 없는 화살표")
        self.edges[(a, b)] = False

    def disconnect(self, a, b):
        self._require_open()
        if (a, b) not in self.edges:
            raise LessonError("없는 화살표")
        if self.edges[(a, b)]:
            raise LessonError("주어진 화살표는 지울 수 없다")
        del self.edges[(a, b)]

    def _piece(self, pid):
        if pid not in self.pieces:
            raise LessonError(f"없는 조각: {pid}")
        return self.pieces[pid]

    # ---- 제출 / 잘 모르겠어요 (학생이 할 수 있는 두 가지 행동) -------------
    def submit(self):
        self._require_open()
        self.attempts += 1
        if not self._is_correct():
            return {"ended": False, "correct": False, "stage": self.hints_used, "instruction": None, "result": None}
        ending = "perfect" if (self.hints_used == 0 and self.attempts == 1) else "normal"
        return self._finish(ending, solved=True)

    def give_up(self):
        """"잘 모르겠어요" 버튼: 힌트를 한 단계 올린다. 4단계에 이르면 정답을 모두 보여 주고 수업을 끝낸다."""
        self._require_open()
        old = (self.pieces, self.edges)
        self.hints_used += 1
        self._build_state(self.hints_used, carry=old if self.hints_used < 4 else None)
        if self.hints_used >= 4:
            return self._finish("normal", solved=False)
        return {"ended": False, "correct": None, "stage": self.hints_used,
                "instruction": INSTRUCTIONS[self.hints_used], "result": None}

    def _finish(self, ending, solved):
        self.result = LessonResult(ending, self.hints_used, solved, self.attempts, ENDINGS[ending])
        return {"ended": True, "correct": solved, "stage": self.hints_used, "instruction": None, "result": self.result}

    # ---- 판정 ----------------------------------------------------
    def _is_correct(self):
        shape_of = {}
        for p in self.pieces.values():
            if p.text is None or p.text in shape_of:
                return False
            shape_of[p.text] = p.shape
        expected = {n["text"]: NODE_SHAPE[n["type"]] for n in self.key["nodes"]}
        if shape_of != expected:
            return False
        got = {(self.pieces[a].text, self.pieces[b].text) for a, b in self.edges}
        want = {(self._by_id[e["from"]]["text"], self._by_id[e["to"]]["text"]) for e in self.key["edges"]}
        return got == want

    # ---- UI에 보여 줄 상태 -------------------------------------------
    def options(self):
        """보기: 아직 도식에 놓이지 않은 중간 노드 글귀(섞인 순서)."""
        used = {p.text for p in self.pieces.values() if p.text}
        return [self._by_id[i]["text"] for i in self._option_order if self._by_id[i]["text"] not in used]

    def view(self):
        return {
            "stage": self.hints_used,
            "instruction": None if self.result else INSTRUCTIONS.get(self.hints_used),
            "pieces": [vars(p).copy() for p in self.pieces.values()],
            "edges": [{"from": a, "to": b, "locked": lk} for (a, b), lk in self.edges.items()],
            "options": self.options(),
        }


def start_lesson(answer_key, seed=None):
    """훈장님 에이전트가 호출하는 진입점. 정답지가 잘못되면 AnswerKeyError."""
    return LessonSession(answer_key, seed)

# %%
def render(session):
    """현재 도식을 글로 보여 준다(화면 대용)."""
    v = session.view()
    print(f"── 힌트 {v['stage']}단계 ──")
    if v["instruction"]:
        print("이이 선생:", v["instruction"])
    name = {p["pid"]: (p["text"] or f"빈 {SHAPE_LABEL[p['shape']]}({p['pid']})") for p in v["pieces"]}
    for p in v["pieces"]:
        lock = "·고정" if p["shape_locked"] else ""
        print(f"  [{p['pid']}] {SHAPE_LABEL[p['shape']]}{lock}: {p['text'] or '(빈 도형)'}")
    for e in v["edges"]:
        print(f"  {name[e['from']]}  →  {name[e['to']]}")
    print("보기:", " / ".join(v["options"]) or "(없음)")


# 시나리오용 도우미: 학생 역할을 대신하는 스크립트
def build_correct(s, key, swap=None):
    """처음부터 정답 도식을 만든다. swap={id: id}이면 해당 노드에 다른 노드의 글귀를 넣는다."""
    by_id = {n["id"]: n for n in key["nodes"]}
    pid_of = {n["id"]: n["id"] for n in key["nodes"] if n["type"] in TERMINALS}
    for n in key["nodes"]:
        if n["type"] in TERMINALS:
            continue
        pid = s.place_shape(NODE_SHAPE[n["type"]])
        s.put_text(pid, by_id[(swap or {}).get(n["id"], n["id"])]["text"])
        pid_of[n["id"]] = pid
    for e in key["edges"]:
        s.connect(pid_of[e["from"]], pid_of[e["to"]])


def fill_blank_texts(s, key, swap=None):
    """힌트 2·3단계: 빈 도형(조각 id = 정답지 노드 id)에 글귀를 넣는다."""
    by_id = {n["id"]: n for n in key["nodes"]}
    for p in s.view()["pieces"]:
        if p["text"] is None:
            s.put_text(p["pid"], by_id[(swap or {}).get(p["pid"], p["pid"])]["text"])

# %% [markdown]
# ## 4. 수업 시연
#
# ### 시연 1 — 힌트 없이 단번에 맞히기 (특별 마무리 멘트)

# %%
s = start_lesson(KEY_A, seed=7)
render(s)
print("\n(학생이 도형·글귀·화살표를 모두 놓고 제출)\n")
build_correct(s, KEY_A)
out = s.submit()
print(out["result"])

# %% [markdown]
# ### 시연 2 — 잘 모르겠어요를 끝까지 누르기 (힌트1 → 4)

# %%
s = start_lesson(KEY_A, seed=7)
for _ in range(4):
    out = s.give_up()
    render(s)
    print()
print(out["result"])

# %% [markdown]
# ## 5. 검증
#
# 규칙마다 확인한다. 하나라도 어긋나면 AssertionError가 난다.

# %%
def raises(exc, fn, *a, **k):
    try:
        fn(*a, **k)
    except exc:
        return True
    return False


def mid_shapes(s):
    return [p for p in s.view()["pieces"] if p["pid"] not in ("q", "z") and p["shape_locked"]]


def mid_texts(s):
    return [p for p in s.view()["pieces"] if p["pid"] not in ("q", "z") and p["text"]]


# 5-1 시작 상태: 시작·끝 단말만 보인다, 보기는 중간 노드 글귀 5개(정답 글귀만)
s = start_lesson(KEY_A, seed=1)
v = s.view()
assert {p["pid"] for p in v["pieces"]} == {"q", "z"} and v["edges"] == []
assert sorted(v["options"]) == sorted(n["text"] for n in KEY_A["nodes"] if n["type"] not in TERMINALS)

# 5-2 힌트 단계별 공개량 (중간 노드 5개 → 50% = 내림 2개)
s = start_lesson(KEY_A, seed=1)
s.give_up(); assert len(mid_shapes(s)) == 2 and not mid_texts(s)
h1 = {p["pid"] for p in mid_shapes(s)}
s.give_up(); assert len(mid_shapes(s)) == 5 and not mid_texts(s) and len(s.view()["edges"]) == 6
assert h1 <= {p["pid"] for p in mid_shapes(s)}               # 힌트1 도형은 힌트2에서도 유지
s.give_up(); assert len(mid_shapes(s)) == 5 and len(mid_texts(s)) == 2
out = s.give_up()
assert out["ended"] and not out["result"].solved_by_student and out["result"].hints_used == 4
assert out["result"].ending == "normal" and len(mid_texts(s)) == 5
assert all(p["text"] for p in s.view()["pieces"])

# 5-3 같은 시드면 같은 공개 순서, 다른 시드면(대체로) 다르다
a, b = start_lesson(KEY_A, seed=3), start_lesson(KEY_A, seed=3)
a.give_up(); b.give_up()
assert a.view() == b.view()
shown = {frozenset(p["pid"] for p in (lambda t: (t.give_up(), mid_shapes(t))[1])(start_lesson(KEY_A, seed=i))) for i in range(30)}
assert len(shown) > 1

# 5-4 첫 제출에 정답, 힌트 없음 → 특별 멘트
s = start_lesson(KEY_A, seed=1); build_correct(s, KEY_A); out = s.submit()
r = out["result"]
assert out["ended"] and r.ending == "perfect" and r.hints_used == 0 and r.attempts == 1 and r.solved_by_student
assert r.message == ENDINGS["perfect"]

# 5-5 오답 제출은 안내 없이 계속 가능(시도 무제한, 힌트 자동 지급 없음). 나중에 맞히면 일반 멘트
s = start_lesson(KEY_A, seed=1)
for _ in range(10):
    out = s.submit()
    assert out == {"ended": False, "correct": False, "stage": 0, "instruction": None, "result": None}
build_correct(s, KEY_A); out = s.submit()
assert out["result"].ending == "normal" and out["result"].attempts == 11 and out["result"].hints_used == 0

# 5-6 힌트를 쓰고 맞히면 일반 멘트 (글귀 없이 놓은 도형은 힌트 때 지워진다)
s = start_lesson(KEY_A, seed=1)
junk = s.place_shape("diamond")
s.give_up()
assert junk not in s.pieces
s.give_up()                       # 힌트2: 도형·화살표 모두 공개
fill_blank_texts(s, KEY_A)
out = s.submit()
assert out["result"].ending == "normal" and out["result"].hints_used == 2 and out["result"].solved_by_student

# 5-7 구조상 자리가 같은 도형은 글귀가 바뀌어도 정답 (B의 두 근거), 자리가 다르면 오답 (A의 두 근거)
s = start_lesson(KEY_B, seed=1); s.give_up(); s.give_up()
fill_blank_texts(s, KEY_B, swap={"e1": "e2", "e2": "e1"})
assert s.submit()["correct"] is True
s = start_lesson(KEY_A, seed=1); s.give_up(); s.give_up()
fill_blank_texts(s, KEY_A, swap={"e1": "e2", "e2": "e1"})
assert s.submit()["correct"] is False

# 5-8 틀린 도식은 오답: 화살표 하나 빠짐 / 방향 반대 / 도형 종류 틀림 / 글귀 하나 빠짐
def attempt(mutate):
    s = start_lesson(KEY_A, seed=1)
    build_correct(s, KEY_A)
    mutate(s)
    return s.submit()["correct"]

pid = lambda s, t: next(p["pid"] for p in s.view()["pieces"] if p["text"] == t)
claim_t = "주장: 밤 시간 제한이 필요하다"
assert attempt(lambda s: s.disconnect(pid(s, "근거: 수면 시간이 줄어든다"), pid(s, claim_t))) is False
def flip(s):
    a, b = pid(s, "근거: 수면 시간이 줄어든다"), pid(s, claim_t)
    s.disconnect(a, b); s.connect(b, a)
assert attempt(flip) is False
def wrong_shape(s):
    p = pid(s, "근거: 수면 시간이 줄어든다"); s.remove_piece(p)
    n = s.place_shape("hexagon"); s.put_text(n, "근거: 수면 시간이 줄어든다"); s.connect(n, pid(s, claim_t))
assert attempt(wrong_shape) is False
assert attempt(lambda s: s.clear_text(pid(s, "반론: 학습에도 쓴다"))) is False
assert attempt(lambda s: None) is True

# 5-9 조작 제한: 도형·화살표는 힌트2부터 못 놓는다, 주어진 도형·글귀·화살표는 못 지운다, 보기 밖 글귀 불가, 종료 후 조작 불가
s = start_lesson(KEY_A, seed=1)
assert raises(LessonError, s.put_text, "q", "아무 글귀")
assert raises(LessonError, s.place_shape, "별모양")
assert raises(LessonError, s.remove_piece, "q")
s.give_up(); s.give_up()
assert raises(LessonError, s.place_shape, "rect")
assert raises(LessonError, s.connect, "p1", "c")
assert raises(LessonError, s.disconnect, "p1", "c")
assert raises(LessonError, s.remove_piece, "p1")
assert raises(LessonError, s.put_text, "p1", "보기에 없는 글귀")
s.give_up(); locked = next(p["pid"] for p in s.view()["pieces"] if p["text_locked"] and p["pid"] not in ("q", "z"))
assert raises(LessonError, s.clear_text, locked)
s.give_up()
assert raises(LessonError, s.submit) and raises(LessonError, s.give_up) and raises(LessonError, s.place_shape, "rect")

# 5-10 잘못된 정답지는 수업을 시작하지 않는다
def broken(mutate):
    k = copy.deepcopy(fake_hunjang_answer_key_a()); mutate(k)
    return raises(AnswerKeyError, start_lesson, k)

assert broken(lambda k: k["nodes"][1].update(text=k["nodes"][2]["text"]))          # 글귀 겹침
assert broken(lambda k: k["nodes"].pop(-1))                                         # 끝 단말만 지우고 화살표가 남음
assert broken(lambda k: k["nodes"].pop(0))                                          # 시작 단말 없음
assert broken(lambda k: (k["nodes"].append({"id": "z2", "type": "end", "text": "결론2"}),
                         k["edges"].append({"from": "c", "to": "z2"})))             # 끝 단말이 둘
assert broken(lambda k: k["nodes"][1].update(type="별"))                            # 알 수 없는 종류
assert broken(lambda k: k["edges"].append({"from": "c", "to": "p1"}))               # 허용되지 않는 화살표
assert broken(lambda k: k["edges"].append({"from": "e1", "to": "없음"}))             # 없는 노드
assert broken(lambda k: k["edges"].pop(1))                                          # 연결 안 된 노드
assert broken(lambda k: k["nodes"].append({"id": "stu1", "type": "evidence", "text": "x"}))
assert broken(lambda k: k.pop("edges"))
assert KEY_A["nodes"][1]["text"] == fake_hunjang_answer_key_a()["nodes"][1]["text"]  # 정규화는 원본을 바꾸지 않는다
# 5-11 힌트로 넘어갈 때 맞게 놓은 조각은 남기고 틀린 것만 지운다
EV1, CL, PR = "근거: 수면 시간이 줄어든다", "주장: 밤 시간 제한이 필요하다", "전제: 잠이 성장에 중요하다"
Q_T, Z_T = KEY_A["nodes"][0]["text"], KEY_A["nodes"][-1]["text"]


def node_ids(s):
    """현재 조각 id → 정답지 노드 id (글귀가 있으면 글귀의 노드, 빈 도형이면 자기 자리의 노드)."""
    return {p["pid"]: (s._node_by_text[p["text"]]["id"] if p["text"] else p["pid"]) for p in s.view()["pieces"]}


def fill_equiv(s):
    """남은 빈 도형마다 보기에서 구조상 같은 자리의 글귀를 골라 넣는다."""
    for p in s.view()["pieces"]:
        if p["text"] is None:
            t = next(t for t in s.options() if s._equivalent(p["pid"], s._node_by_text[t]["id"]))
            s.put_text(p["pid"], t)


def no_dupes(s):
    """같은 글귀가 두 도형에 놓이는 일은 없어야 한다."""
    t = [p["text"] for p in s.view()["pieces"] if p["text"]]
    assert len(t) == len(set(t)), t


key_pairs = {(e["from"], e["to"]) for e in KEY_A["edges"]}
for seed in range(20):                      # 힌트1에서 어떤 도형이 공개되든 결과가 같아야 한다
    s = start_lesson(KEY_A, seed=seed)
    c = s.place_shape("rect"); s.put_text(c, CL)                 # 맞음
    e = s.place_shape("parallelogram"); s.put_text(e, EV1)        # 맞음
    w = s.place_shape("diamond"); s.put_text(w, PR)               # 도형 종류가 틀림(전제는 육각형)
    b = s.place_shape("hexagon")                                  # 글귀 없는 도형
    s.connect(e, c); s.connect("q", c)                            # 맞은 화살표
    s.connect(c, w); s.connect(w, "z")                            # 틀린 화살표(틀린 도형에 붙음)
    s.give_up()                                                   # 힌트1
    v = s.view()
    ids = node_ids(s)
    texts = {p["text"] for p in v["pieces"] if p["text"]} - {Q_T, Z_T}
    assert texts == {CL, EV1}, (seed, texts)                      # 맞은 글귀만 남았다
    assert w not in ids and b not in ids                          # 틀린 도형, 글귀 없는 도형은 지워졌다
    assert PR in s.options() and CL not in s.options() and EV1 not in s.options()
    pairs = {(ids[x["from"]], ids[x["to"]]) for x in v["edges"]}
    assert {("e1", "c"), ("q", "c")} <= pairs                     # 맞은 화살표는 남았다(힌트로 주어진 것과 겹쳐도 한 번만)
    assert pairs <= key_pairs and not any(w in (x["from"], x["to"]) for x in v["edges"])
    s.give_up()                                                 # 힌트2: 도형·화살표 모두 공개
    ids = node_ids(s)
    assert ids["c"] == "c" and next(p for p in s.view()["pieces"] if p["pid"] == "c")["text"] == CL   # 학생 글귀가 주어진 도형에 합쳐졌다
    fill_equiv(s)
    assert s.submit()["correct"] is True

# 힌트2에서 빈 도형에 맞게 넣은 글귀는 힌트3에서도 남고, 틀리게 넣은 글귀는 지워진다
s = start_lesson(KEY_A, seed=1); s.give_up(); s.give_up()
s.put_text("c", CL)                      # 맞음
s.put_text("p1", EV1)                    # 틀림(전제 자리에 근거 글귀)
s.give_up()                              # 힌트3
by_pid = {p["pid"]: p for p in s.view()["pieces"]}
assert by_pid["c"]["text"] == CL
assert by_pid["p1"]["text"] in (None, PR)                         # 틀린 글귀는 없고, 있다면 힌트로 공개된 정답뿐
assert EV1 in s.options() or by_pid["e1"]["text"] == EV1         # 틀리게 넣은 글귀는 보기로 돌아왔다

# 구조상 같은 자리의 맞바꿈(B의 두 근거)은 남고, 자리가 다른 맞바꿈(A의 두 근거)은 지워진다
EVB1, EVB2 = "근거: 활동하기 불편하다", "근거: 개성을 드러내기 어렵다"
for seed in range(20):
    s = start_lesson(KEY_B, seed=seed); s.give_up(); s.give_up()
    s.put_text("e1", EVB2); s.put_text("e2", EVB1)               # 두 근거를 맞바꿔 넣음(둘 다 주장을 받친다)
    s.give_up()                                                   # 힌트3: 일부 글귀가 힌트로 공개된다
    by_pid = {p["pid"]: p for p in s.view()["pieces"]}
    no_dupes(s)
    if not by_pid["e1"]["text_locked"] and not by_pid["e2"]["text_locked"]:   # 힌트가 두 근거를 건드리지 않았다면
        assert by_pid["e1"]["text"] == EVB2 and by_pid["e2"]["text"] == EVB1   # 맞바꿈이 그대로 남아야 한다
    fill_equiv(s)
    assert s.submit()["correct"] is True
for seed in range(20):
    s = start_lesson(KEY_A, seed=seed); s.give_up(); s.give_up()
    s.put_text("e1", "근거: 학습은 낮에도 가능하다"); s.put_text("e2", EV1)   # 자리가 다른 두 근거를 맞바꿔 넣음
    s.give_up()
    by_pid = {p["pid"]: p for p in s.view()["pieces"]}
    own = {n["id"]: n["text"] for n in KEY_A["nodes"]}
    for pid in ("e1", "e2"):
        assert by_pid[pid]["text"] is None or by_pid[pid]["text"] == own[pid], (seed, pid)   # 틀린 자리의 글귀는 지워졌다

# 힌트1·2를 거치면서 학생이 놓은 조각이 쌓여도 끝까지 일관된다(무작위 학생)
rng = random.Random(0)
for seed in range(40):
    s = start_lesson(KEY_A, seed=seed)
    for step in range(3):
        if rng.random() < .8 and s.hints_used < 2:
            build_correct_partial = [n for n in KEY_A["nodes"] if n["type"] not in TERMINALS and rng.random() < .5]
            for n in build_correct_partial:
                if n["text"] in s.options():
                    pid = s.place_shape(NODE_SHAPE[n["type"]]); s.put_text(pid, n["text"])
        s.give_up()
        no_dupes(s)
    # 힌트3까지 온 뒤: 맞게 놓인 글귀를 유지한 채 채워서 제출하면 정답이어야 한다
    fill_equiv(s)
    assert s.submit()["correct"] is True, seed

# 5-12 결론이 없는 글(정답지 C): 끝 단말 없이 수업이 끝까지 돌아간다 (중간 노드 4개 → 50% = 2개)
s = start_lesson(KEY_C, seed=1)
assert {p["pid"] for p in s.view()["pieces"]} == {"q"} and len(s.options()) == 4
s.give_up(); assert len([p for p in s.view()["pieces"] if p["shape_locked"] and p["pid"] != "q"]) == 2
s.give_up(); assert len(s.view()["pieces"]) == 5 and len(s.view()["edges"]) == 4
s.give_up(); assert len([p for p in s.view()["pieces"] if p["text"] and p["pid"] != "q"]) == 2
out = s.give_up()
assert out["ended"] and all(p["text"] for p in s.view()["pieces"]) and out["result"].hints_used == 4

s = start_lesson(KEY_C, seed=2); build_correct(s, KEY_C)          # 처음부터 맞히면 특별 멘트
assert s.submit()["result"].ending == "perfect"

s = start_lesson(KEY_C, seed=2); s.give_up(); s.give_up()         # 세 근거는 서로 자리가 같다 → 맞바꿔도 정답
fill_blank_texts(s, KEY_C, swap={"e1": "e3", "e3": "e1"})
assert s.submit()["correct"] is True

# 결론 없는 글에서도 힌트 때 맞게 놓은 조각이 남는다
for seed in range(20):
    s = start_lesson(KEY_C, seed=seed)
    c = s.place_shape("rect"); s.put_text(c, "주장: 채식 메뉴를 늘려야 한다")
    s.connect("q", c)
    s.give_up(); no_dupes(s)
    assert "주장: 채식 메뉴를 늘려야 한다" in {p["text"] for p in s.view()["pieces"]}
    s.give_up(); fill_equiv(s)
    assert s.submit()["correct"] is True, seed

# 5-13 근거 → 근거 사슬(정답지 D): 주장 ← 근거1 ← 근거2·근거3(사례 둘), 주장 ← 근거4
KEY_D = {"topic": "사슬", "nodes": [
    {"id": "q", "type": "start", "text": "문제: 사슬 시험"},
    {"id": "c", "type": "claim", "text": "주장: 숙제를 줄여야 한다"},
    {"id": "e1", "type": "evidence", "text": "근거: 쉴 시간이 없다"},
    {"id": "e2", "type": "evidence", "text": "근거: 학원까지 다니면 밤 늦게 끝난다"},
    {"id": "e3", "type": "evidence", "text": "근거: 주말에도 과제가 있다"},
    {"id": "e4", "type": "evidence", "text": "근거: 수업 시간에 복습할 수 있다"}],
    "edges": [{"from": "q", "to": "c"}, {"from": "e1", "to": "c"}, {"from": "e2", "to": "e1"},
              {"from": "e3", "to": "e1"}, {"from": "e4", "to": "c"}]}
def broken_d(mutate):
    k = copy.deepcopy(KEY_D); mutate(k)
    return raises(AnswerKeyError, start_lesson, k)

validate_answer_key(KEY_D)                                           # 사슬은 정답지로 인정된다
assert broken_d(lambda k: k["edges"].append({"from": "e1", "to": "e2"}))          # 근거끼리 돌고 돈다
assert broken_d(lambda k: k["edges"].append({"from": "e1", "to": "e1"}))          # 스스로를 가리킨다
assert broken_d(lambda k: k["edges"].remove({"from": "e1", "to": "c"}))           # 사슬이 주장에 닿지 않는다(e1, e2, e3)
assert broken_d(lambda k: (k["nodes"].append({"id": "z", "type": "end", "text": "결론: 끝"}),
                         k["edges"].append({"from": "e4", "to": "z"})))           # 근거 → 결론은 여전히 안 된다
assert broken_d(lambda k: (k["nodes"].append({"id": "z", "type": "end", "text": "결론: 끝"}),
                         k["edges"].extend([{"from": "c", "to": "z"}, {"from": "e2", "to": "z"}])))

# 사슬 정답지로 수업이 끝까지 돌아간다
s = start_lesson(KEY_D, seed=3); build_correct(s, KEY_D)
assert s.submit()["result"].ending == "perfect"
# 구조상 같은 자리(e2·e3: 둘 다 e1을 받침)는 맞바꿔도 정답, 자리가 다른 것(e1·e4: 이웃이 다르다)은 오답
s = start_lesson(KEY_D, seed=3); build_correct(s, KEY_D, swap={"e2": "e3", "e3": "e2"})
assert s.submit()["correct"] is True
s = start_lesson(KEY_D, seed=3); build_correct(s, KEY_D, swap={"e1": "e4", "e4": "e1"})
assert s.submit()["correct"] is False
s = start_lesson(KEY_D, seed=3); build_correct(s, KEY_D, swap={"e1": "e2", "e2": "e1"})   # 사슬의 위아래를 바꾸면 오답
assert s.submit()["correct"] is False
# 화살표를 거꾸로(근거1 → 근거2) 이으면 오답
s = start_lesson(KEY_D, seed=3); build_correct(s, KEY_D)
pid = lambda t: next(p["pid"] for p in s.view()["pieces"] if p["text"] == t)
s.disconnect(pid(KEY_D["nodes"][3]["text"]), pid(KEY_D["nodes"][2]["text"]))
s.connect(pid(KEY_D["nodes"][2]["text"]), pid(KEY_D["nodes"][3]["text"]))
assert s.submit()["correct"] is False
# 힌트를 올려도 맞게 놓은 조각(사슬 화살표 포함)이 남고, 끝까지 맞힐 수 있다
for seed in range(20):
    s = start_lesson(KEY_D, seed=seed)
    c = s.place_shape("rect"); s.put_text(c, KEY_D["nodes"][1]["text"]); s.connect("q", c)
    a = s.place_shape("parallelogram"); s.put_text(a, KEY_D["nodes"][2]["text"]); s.connect(a, c)
    b = s.place_shape("parallelogram"); s.put_text(b, KEY_D["nodes"][3]["text"]); s.connect(b, a)
    s.give_up(); no_dupes(s)
    texts = {p["text"] for p in s.view()["pieces"]}
    assert KEY_D["nodes"][1]["text"] in texts and KEY_D["nodes"][3]["text"] in texts, seed
    s.give_up(); fill_equiv(s)
    assert s.submit()["correct"] is True, seed
print("검증 전부 통과")

# %% [markdown]
# ## 6. 구성 스승 호출 조건 (평가 JSON → 훈장님)
#
# 훈장님은 평가 JSON에서 **"문단 내 구조의 적절성"** 또는 **"글 구조의 완결성"** 점수가 낮을 때 구성 스승을 부른다.
# 평가 JSON 스키마는 바뀔 수 있어서, 스키마에 기대는 이름은 `EVAL_SCHEMA`·`TRIGGER_ITEMS`·`LOW_SCORE_AT_MOST` 한 곳에 모았다. 스키마가 바뀌면 여기만 고친다.
#
# - "낮다"의 기준은 0~3점 척도에서 **1점 이하**로 잡았다(`LOW_SCORE_AT_MOST`, 임시). 측정되지 않은 항목(`measured`가 true가 아님)은 보지 않는다.
# - 호출 조건 항목이 평가 JSON에 없으면 조용히 넘어가지 않고 오류를 낸다. 스키마가 바뀐 것을 놓치지 않기 위해서다.
# - 정답지를 만들 때는 이 판정을 쓰지 않는다. 평가 JSON에서는 **논제 텍스트와 답안 문장 목록만** 읽는다.

# %%
import json
import os
import time
import urllib.error
import urllib.request

EVAL_SCHEMA = {
    "topic": ("논제", "text"),          # 평가 JSON["논제"]["text"]
    "sentences": ("답안", "문장"),       # 평가 JSON["답안"]["문장"] = [{"i": 번호, "text": 문장}, ...]
    "items": "항목",                    # 항목 목록
    "item_name": "이름",
    "item_score": "score",
    "item_measured": "measured",
}
TRIGGER_ITEMS = ("문단 내 구조의 적절성", "글 구조의 완결성")
LOW_SCORE_AT_MOST = 1                   # 0~3점 척도에서 이 점수 이하이면 '낮다'(임시)


class EvalJsonError(ValueError):
    """평가 JSON이 기대한 모양과 다를 때(스키마가 바뀌었을 가능성)."""


def _dig(d, path):
    for k in path:
        if not isinstance(d, dict) or k not in d:
            raise EvalJsonError(f"평가 JSON에 {'/'.join(path)} 가 없다")
        d = d[k]
    return d


def needs_structure_lesson(eval_json):
    """구성 스승을 불러야 하는지. 반환: (호출 여부, [(항목 이름, 점수), ...])"""
    S = EVAL_SCHEMA
    items = {it.get(S["item_name"]): it for it in eval_json.get(S["items"], [])}
    reasons = []
    for name in TRIGGER_ITEMS:
        it = items.get(name)
        if it is None:
            raise EvalJsonError(f"평가 JSON에 '{name}' 항목이 없다(스키마가 바뀌었는지 확인)")
        if it.get(S["item_measured"]) is not True:
            continue
        score = it.get(S["item_score"])
        if isinstance(score, bool) or not isinstance(score, (int, float)):
            raise EvalJsonError(f"'{name}'의 점수가 숫자가 아니다: {score!r}")
        if score <= LOW_SCORE_AT_MOST:
            reasons.append((name, score))
    return bool(reasons), reasons


def read_essay(eval_json):
    """정답지 생성에 쓸 입력만 읽는다: (논제 텍스트, [(문장 번호, 문장), ...]). 항목 판정·점수는 읽지 않는다."""
    topic = _dig(eval_json, EVAL_SCHEMA["topic"])
    raw = _dig(eval_json, EVAL_SCHEMA["sentences"])
    sents = []
    for s in raw:
        if not isinstance(s, dict) or not isinstance(s.get("i"), int) or not isinstance(s.get("text"), str):
            raise EvalJsonError(f"답안 문장 형식이 다르다: {s!r}")
        sents.append((s["i"], s["text"]))
    if not isinstance(topic, str) or not sents or len({i for i, _ in sents}) != len(sents):
        raise EvalJsonError("논제가 문자열이 아니거나, 문장이 없거나, 문장 번호가 겹친다")
    return topic, sents

# %% [markdown]
# ## 7. 정답지 만들기 (훈장님이 부르는 전용 LLM 호출)
#
# 훈장님의 대화 턴과 분리된 전용 호출이다. 같은 A.X 4.0 Light에 전용 프롬프트를 한 번 쓴다.
#
# 1. **추출(LLM)**: 글에서 주장·근거·전제·반론·결론을 노드 단위로 뽑는다. 문장 번호와 짧은 글귀, 향하는 곳을 함께 적게 한다.
# 2. **조립·검증(코드)**: 시작(문제) 단말과 화살표를 코드가 만들고 `validate_answer_key`로 검증한다. 문장 번호가 실제로 있는지도 확인한다.
# 3. **재시도**: 검증에서 나온 문제를 프롬프트에 붙여 다시 묻는다. 끝까지 실패하면 수업을 시작하지 않는다.
#
# **숫자 보정**: 실제 모델(A.X 4.0 Light)이 "10시"를 "1시"로 줄여 쓰는 오류를 반복해서, 글귀의 숫자는 인용한 문장에 있는 숫자여야 한다고 검사한다.
# 원문에 가까운 숫자(앞부분이 같거나 한 글자 차이)가 딱 하나면 코드가 그 숫자로 고치고 `meta["notes"]`에 남긴다. 가까운 숫자가 없거나 여럿이면 재시도로 넘긴다.
# 이 오류는 피드백을 붙여 재시도해도 고쳐지지 않았기 때문에 코드로 처리했다.
#
# 시작 단말의 글귀(논제를 줄인 말)는 코드가 만들 수 없어서 LLM이 같은 호출에서 함께 적는다. 없으면 논제 앞부분을 쓴다.
# 프롬프트의 예시 글은 아래 시험용 글(A·C)과 다른 주제로 썼다. 시험 글이 프롬프트에 섞이지 않게 하기 위해서다.

# %%
import re

ROLE_PREFIX = {"claim": "주장", "evidence": "근거", "premise": "전제", "counter": "반론", "conclusion": "결론"}
ROLE_TO_TYPE = {"claim": "claim", "evidence": "evidence", "premise": "premise", "counter": "counter", "conclusion": "end"}

PROMPT_HEAD = """너는 학생이 쓴 논술 글의 논증 구조를 도식으로 옮기는 도우미다.
글을 읽고 아래 역할에 해당하는 부분을 찾아 JSON으로만 답한다.

[역할]
- claim: 주장. 글쓴이가 내세우는 생각
- evidence: 근거. 주장이나 반론을 받치는 사례, 자료, 경험, 이유
- premise: 전제. 글쓴이가 당연하게 여기는 생각(근거의 바탕이 되는 믿음)
- counter: 반론. 글쓴이와 다른 의견
- conclusion: 결론. 글을 마무리하며 주장을 다시 정리한 부분

[규칙]
1. 글에 실제로 있는 내용만 쓴다. 글에 없는 요소는 만들지 않는다. 결론이 없으면 conclusion을 쓰지 않고, 반론이 없으면 counter를 쓰지 않는다.
2. 글을 고치거나 보충하지 않는다. 글쓴이가 쓴 내용을 그대로 옮긴다.
3. label은 그 부분을 15자 안팎으로 줄인 말이다. 글쓴이의 표현을 최대한 살린다. label은 서로 달라야 한다.
4. sentences에는 그 부분이 나온 문장 번호를 쓴다. 아래 문장 목록에 있는 번호만 쓴다.
5. target에는 그 부분이 받치거나 반박하는 대상의 id를 쓴다.
   - evidence, premise: 주장(claim)의 id. 반론을 다시 반박하는 근거라면 그 반론(counter)의 id.
     다른 근거를 다시 받치는 근거(사례, 풀이)라면 그 근거(evidence)의 id. 근거의 target은 결론(conclusion)이 될 수 없다.
   - counter: 반박하려는 주장(claim)의 id.
   - claim, conclusion: null
6. problem에는 논제를 10자 안팎의 질문으로 줄여 쓴다.
7. 먼저 글쓴이의 입장(주장)이 무엇인지 찾는다. 상황 소개, 인사, 질문만 있는 문장은 주장이 아니다. 이런 문장은 노드로 쓰지 않아도 된다.
8. 노드 하나는 이유·사례·주장 한 덩어리다. 같은 이유를 이어서 풀어 쓴 문장들은 하나의 노드로 묶고(sentences에 번호를 여럿 쓴다), 서로 다른 이유는 다른 노드로 나눈다. 문장마다 노드를 만들지도, 글 전체를 한 노드에 묶지도 않는다.
9. 해결 방안이나 대안이 여러 가지로 나뉘면 방안마다 claim을 하나씩 쓰고, 각 방안의 근거는 그 claim에 붙인다.
10. 근거를 다시 받치는 사례나 풀이는 target을 그 근거(evidence)의 id로 한다.
11. conclusion은 글 끝에서 앞서 한 주장을 다시 정리하는 문장일 때만 쓴다. 바람, 다짐, 맺음 인사, 새로운 제안, 앞서 말한 근거의 되풀이는 결론이 아니다. 확실하지 않으면 쓰지 않는다.
12. 출력 형식: {"problem": "...", "nodes": [{"id": "n1", "role": "...", "sentences": [번호], "label": "...", "target": null 또는 id}, ...]}
"""

PROMPT_EXAMPLES = """
[예시 1]
논제: 학교에서 숙제를 없애야 하는지에 대한 자신의 생각을 쓰시오.
문장 목록:
1. 학교에서 숙제를 없애야 할까?
2. 나는 숙제를 줄여야 한다고 생각한다.
3. 숙제가 많으면 쉬는 시간이 사라지기 때문이다.
4. 어떤 사람들은 숙제가 복습에 도움이 된다고 말한다.
5. 하지만 복습은 수업 시간에도 할 수 있다.
6. 그러므로 숙제는 줄이는 것이 좋다.
답: {"problem": "숙제를 없애야 할까?", "nodes": [{"id": "n1", "role": "claim", "sentences": [2], "label": "숙제를 줄여야 한다", "target": null}, {"id": "n2", "role": "evidence", "sentences": [3], "label": "쉬는 시간이 사라진다", "target": "n1"}, {"id": "n3", "role": "counter", "sentences": [4], "label": "숙제는 복습에 도움이 된다", "target": "n1"}, {"id": "n4", "role": "evidence", "sentences": [5], "label": "복습은 수업 시간에도 가능하다", "target": "n3"}, {"id": "n5", "role": "conclusion", "sentences": [6], "label": "숙제는 줄이는 것이 좋다", "target": null}]}

[예시 2] (결론과 반론이 없는 글)
논제: 급식 시간을 늘려야 하는지에 대한 자신의 생각을 쓰시오.
문장 목록:
1. 급식 시간을 늘려야 할까?
2. 나는 급식 시간을 늘려야 한다고 생각한다.
3. 급식 줄이 길어 밥을 서둘러 먹게 되기 때문이다.
4. 천천히 먹어야 소화가 잘된다.
답: {"problem": "급식 시간을 늘려야 할까?", "nodes": [{"id": "n1", "role": "claim", "sentences": [2], "label": "급식 시간을 늘려야 한다", "target": null}, {"id": "n2", "role": "evidence", "sentences": [3], "label": "서둘러 먹게 된다", "target": "n1"}, {"id": "n3", "role": "evidence", "sentences": [4], "label": "천천히 먹어야 소화가 잘된다", "target": "n1"}]}

[예시 3] (방안이 둘이고 사례가 이어지는 글)
논제: 우리 동네에 도서관을 늘려야 하는지에 대한 자신의 생각을 쓰시오.
문장 목록:
1. 우리 동네에는 도서관이 하나뿐이다.
2. 나는 도서관을 더 지어야 한다고 생각한다.
3. 도서관이 멀면 아이들이 책을 빌리러 가기 어렵기 때문이다.
4. 실제로 우리 반 친구 대부분은 버스를 타야 도서관에 갈 수 있다.
5. 또 도서관이 많아지면 어른들도 공부할 곳이 생긴다.
6. 하지만 도서관을 짓는 데 돈이 많이 든다는 사람도 있다.
7. 그러나 책을 읽는 사람이 늘면 장기적으로 이득이다.
8. 두 번째 방법은 이동 도서관을 운영하는 것이다.
9. 트럭에 책을 싣고 마을을 돌면 먼 곳에 사는 사람도 책을 빌릴 수 있다.
10. 그러므로 도서관을 늘리고 이동 도서관도 운영해야 한다.
답: {"problem": "도서관을 늘려야 할까?", "nodes": [{"id": "n1", "role": "claim", "sentences": [2], "label": "도서관을 더 지어야 한다", "target": null}, {"id": "n2", "role": "evidence", "sentences": [3], "label": "멀면 책을 빌리기 어렵다", "target": "n1"}, {"id": "n3", "role": "evidence", "sentences": [4], "label": "친구들은 버스를 타고 간다", "target": "n2"}, {"id": "n4", "role": "evidence", "sentences": [5], "label": "어른도 공부할 곳이 생긴다", "target": "n1"}, {"id": "n5", "role": "counter", "sentences": [6], "label": "짓는 데 돈이 많이 든다", "target": "n1"}, {"id": "n6", "role": "evidence", "sentences": [7], "label": "독서 인구가 늘면 이득이다", "target": "n5"}, {"id": "n7", "role": "claim", "sentences": [8], "label": "이동 도서관을 운영한다", "target": null}, {"id": "n8", "role": "evidence", "sentences": [9], "label": "먼 곳 사람도 빌릴 수 있다", "target": "n7"}, {"id": "n9", "role": "conclusion", "sentences": [10], "label": "도서관을 늘리고 이동 도서관도 운영한다", "target": null}]}
"""


PROMPT_HEAD_S = """너는 학생이 쓴 논술 글의 논증 구조를 도식으로 옮기는 도우미다.
두 단계로 생각하고, 결과를 JSON으로만 답한다.

[1단계: 요약]
글을 읽고 글쓴이가 말하려는 내용을 덩어리로 나누어 요약한다.
- 같은 내용을 이어서 말하는 문장들은 한 덩어리다. 서로 다른 내용은 다른 덩어리다.
- 덩어리마다 id(s1, s2, ...), 근거가 된 문장 번호(sentences), 15자 안팎의 요약(text)을 쓴다. 요약은 서로 달라야 한다.
- 글에 있는 내용만 쓰고, 글을 고치거나 보충하지 않는다. 글쓴이의 표현을 최대한 살린다.
- 상황 소개, 인사, 질문만 있는 문장은 덩어리로 만들지 않아도 된다.
- 문장마다 덩어리를 만들지도, 글 전체를 한 덩어리로 만들지도 않는다.

[2단계: 도식]
요약 덩어리마다 역할을 붙여 도식을 설계한다. 요약에 없는 내용은 도식에 넣지 않는다.
[역할]
- claim: 주장. 글쓴이가 내세우는 생각
- evidence: 근거. 주장이나 반론을 받치는 사례, 자료, 경험, 이유
- premise: 전제. 글쓴이가 당연하게 여기는 생각(근거의 바탕이 되는 믿음)
- counter: 반론. 글쓴이와 다른 의견
- conclusion: 결론. 글을 마무리하며 주장을 다시 정리한 부분
[규칙]
1. 글에 없는 요소는 만들지 않는다. 결론이 없으면 conclusion을 쓰지 않고, 반론이 없으면 counter를 쓰지 않는다.
2. 먼저 글쓴이의 입장(주장)을 찾는다. 해결 방안이나 대안이 여러 가지면 방안마다 claim을 하나씩 쓴다.
3. target에는 그 덩어리가 받치거나 반박하는 노드의 id를 쓴다.
   - evidence, premise: 주장(claim)의 id. 반론을 다시 반박하는 근거라면 그 반론(counter)의 id.
     다른 근거를 다시 받치는 근거(사례, 풀이)라면 그 근거(evidence)의 id. 근거의 target은 결론(conclusion)이 될 수 없다.
   - counter: 반박하려는 주장(claim)의 id.
   - claim, conclusion: null
4. conclusion은 글 끝에서 앞서 한 주장을 다시 정리하는 내용일 때만 쓴다. 바람, 다짐, 맺음 인사, 새로운 제안, 앞서 말한 근거의 되풀이는 결론이 아니다. 확실하지 않으면 쓰지 않는다.
5. 덩어리 하나에 노드 하나를 만든다. summary에는 그 덩어리의 id를 쓴다.
6. problem에는 논제를 10자 안팎의 질문으로 줄여 쓴다.
7. 출력 형식: {"problem": "...", "summary": [{"id": "s1", "sentences": [번호], "text": "..."}, ...], "nodes": [{"id": "n1", "role": "...", "summary": "s1", "target": null 또는 노드 id}, ...]}
"""


def _summary_examples(text):
    """기존 예시의 답(노드 단위)을 요약 방식 답으로 바꾼다. 노드마다 요약 덩어리 하나."""
    out = []
    for line in text.split("\n"):
        if line.startswith("답: "):
            d = json.loads(line[3:])
            summ = [{"id": f"s{i}", "sentences": n["sentences"], "text": n["label"]} for i, n in enumerate(d["nodes"], 1)]
            nodes = [{"id": n["id"], "role": n["role"], "summary": f"s{i}", "target": n["target"]} for i, n in enumerate(d["nodes"], 1)]
            line = "답: " + json.dumps({"problem": d["problem"], "summary": summ, "nodes": nodes}, ensure_ascii=False)
        out.append(line)
    return "\n".join(out)


def max_chunks(n_sentences):
    """요약 덩어리 상한. 짧은 글(8문장 이하)은 제한이 없고, 그보다 길면 문장 수의 70%까지."""
    return n_sentences if n_sentences <= 8 else int(n_sentences * 0.7)


def build_prompt(topic, sentences, problems=None, style="direct"):
    """정답지 생성 프롬프트. 입력은 논제와 문장 목록뿐이다(평가 판정은 들어가지 않는다).
    style="direct": 노드를 바로 뽑는다. style="summary": 요약 덩어리를 먼저 만들고 덩어리마다 노드를 만든다."""
    head, ex = (PROMPT_HEAD_S, _summary_examples(PROMPT_EXAMPLES)) if style == "summary" else (PROMPT_HEAD, PROMPT_EXAMPLES)
    parts = [head, ex, "\n[이번 글]", f"논제: {topic}", "문장 목록:"]
    parts += [f"{i}. {t}" for i, t in sentences]
    if style == "summary":
        parts += ["", f"(이 글은 {len(sentences)}문장이다. 요약 덩어리는 {max_chunks(len(sentences))}개 이하로 쓴다.)"]
    if problems:
        parts += ["", "[앞선 답의 문제 — 고쳐서 JSON으로 다시 답한다]"] + [f"- {p}" for p in problems]
    parts += ["", "답:"]
    return "\n".join(parts)


def from_summary(data, n_sentences=None):
    """요약 방식 출력을 기존 노드 형식(sentences, label)으로 펴 준다. 반환: (data, 문제 목록)"""
    summ = data.get("summary") if isinstance(data, dict) else None
    nodes = data.get("nodes") if isinstance(data, dict) else None
    if not isinstance(summ, list) or not isinstance(nodes, list):
        return None, ["summary 목록과 nodes 목록이 있어야 한다"]
    by_s, problems = {}, []
    for s in summ:
        if isinstance(s, dict) and isinstance(s.get("id"), str) and s["id"] not in by_s:
            by_s[s["id"]] = s
        else:
            problems.append(f"summary 항목이 잘못되었다: {s!r}")
    out = []
    for n in nodes:
        s = by_s.get(n.get("summary")) if isinstance(n, dict) else None
        if s is None:
            problems.append(f"노드가 없는 요약 덩어리를 가리킨다: {n.get('summary') if isinstance(n, dict) else n!r}")
            continue
        out.append({"id": n.get("id"), "role": n.get("role"), "target": n.get("target"),
                    "sentences": s.get("sentences"), "label": s.get("text")})
    if n_sentences is not None and len(by_s) > max_chunks(n_sentences):
        problems.append(f"요약 덩어리가 {len(by_s)}개로 너무 잘다. {n_sentences}문장인 글은 {max_chunks(n_sentences)}개 이하로, "
                        "같은 내용을 이어 말하는 문장들은 한 덩어리로 묶는다")
    if problems:
        return None, problems
    return {"problem": data.get("problem"), "nodes": out}, []


def parse_json(text):
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
    a, b = t.find("{"), t.rfind("}")
    if a < 0 or b <= a:
        raise ValueError("JSON 객체가 없다")
    try:
        return json.loads(t[a:b + 1])
    except json.JSONDecodeError as e:
        raise ValueError(str(e))


def _as_int(x):
    if isinstance(x, bool):
        return None
    if isinstance(x, int):
        return x
    if isinstance(x, str) and x.strip().isdigit():
        return int(x.strip())
    return None


NUM_RE = r"\d+(?:[.,]\d+)?"


def _near_number(d, c):
    """요약 중에 바뀐 숫자d가 원문 숫자c와 가까운지: 앞부분이 같거나(10→1), 한 글자만 다르다."""
    return d != c and (c.startswith(d) or d.startswith(c)
                       or (len(d) == len(c) and sum(a != b for a, b in zip(d, c)) == 1))


def _check_numbers(nid, label, nums, sentences, notes, problems):
    """label의 숫자는 인용한 문장에 있는 숫자여야 한다(요약하다 10시를 1시로 바꾸는 오류를 막는다).
    원문에 가까운 숫자가 딱 하나면 그 숫자로 고치고 notes에 남긴다. 아니면 problems에 넣는다."""
    cited = {d for i, t in sentences if i in nums for d in re.findall(NUM_RE, t)}
    for d in dict.fromkeys(re.findall(NUM_RE, label)):
        if d in cited:
            continue
        near = [c for c in cited if _near_number(d, c)]
        if len(near) == 1:
            label = re.sub(rf"(?<![\d.,]){re.escape(d)}(?![\d.,])", near[0], label)
            notes.append(f"{nid}: label의 숫자 {d}을(를) 문장에 나온 {near[0]}(으)로 고쳤다")
        else:
            problems.append(f"{nid}: label의 숫자 {d}이(가) 인용한 문장 {nums}에 없다. 글에 나온 숫자를 그대로 써야 한다")
    return label


def assemble_answer_key(topic, sentences, data):
    """추출된 노드를 정답지로 조립한다. 반환: (정답지 또는 None, {노드 id: [문장 번호]}, 문제 목록, 고친 내용 목록)"""
    valid = {i for i, _ in sentences}
    nodes = data.get("nodes") if isinstance(data, dict) else None
    if not isinstance(nodes, list) or not nodes:
        return None, {}, ["nodes 목록이 비어 있거나 없다"], []
    problems, by_id, sources, notes = [], {}, {}, []
    for n in nodes:
        if not isinstance(n, dict):
            problems.append(f"노드 형식이 잘못되었다: {n!r}")
            continue
        nid, role, label = n.get("id"), n.get("role"), n.get("label")
        if not isinstance(nid, str) or not nid or nid in by_id or nid == "q" or re.match(r"^stu\d+$", nid):
            problems.append(f"id가 비었거나 겹치거나 쓸 수 없다: {nid!r}")
            continue
        if role not in ROLE_TO_TYPE:
            problems.append(f"{nid}: role은 {sorted(ROLE_TO_TYPE)} 중 하나여야 한다(받은 값: {role!r})")
        if not isinstance(label, str) or not label.strip():
            problems.append(f"{nid}: label이 비었다")
        nums = [_as_int(x) for x in n.get("sentences") or []] if isinstance(n.get("sentences"), list) else []
        if not nums or any(x is None or x not in valid for x in nums):
            problems.append(f"{nid}: sentences에는 문장 목록에 있는 번호만 써야 한다(받은 값: {n.get('sentences')!r})")
        else:
            sources[nid] = nums
            if isinstance(label, str):
                n = dict(n, label=_check_numbers(nid, label, nums, sentences, notes, problems))
        by_id[nid] = n

    roles = [n.get("role") for n in by_id.values()]
    if roles.count("claim") < 1:
        problems.append("claim(주장)이 하나 이상 있어야 한다")
    if roles.count("conclusion") > 1:
        problems.append("conclusion(결론)은 하나만 쓴다")
    if problems:
        return None, {}, problems, []

    # 근거·전제·반론이 결론을 가리키면 그 글귀가 속한 주장으로 옮긴다(결론은 주장에서만 이어진다).
    # 주장이 여럿이면 글에서 그 글귀 앞쪽에 가장 가까운 주장, 앞에 없으면 뒤쪽에서 가장 가까운 주장.
    claim_at = {nid: min(sources[nid]) for nid, n in by_id.items() if n["role"] == "claim"}
    for nid, n in list(by_id.items()):
        t = n.get("target")
        if n["role"] in ("evidence", "premise", "counter") and t in by_id and by_id[t]["role"] == "conclusion":
            at = min(sources[nid])
            before = [(p, c) for c, p in claim_at.items() if p <= at]
            pick = max(before)[1] if before else min((p, c) for c, p in claim_at.items())[1]
            by_id[nid] = dict(n, target=pick)
            notes.append(f"{nid}({ROLE_PREFIX[n['role']]})이 결론을 가리켜 주장 {pick}으로 옮겼다")

    def text_of(n):
        label = n["label"].strip()
        pre = ROLE_PREFIX[n["role"]]
        return label if re.match(rf"^{pre}\s*:", label) else f"{pre}: {label}"

    problem = data.get("problem") if isinstance(data.get("problem"), str) and data["problem"].strip() else topic[:20]
    problem = re.sub(r"^문제\s*:\s*", "", problem.strip())
    kn = [{"id": "q", "type": "start", "text": f"문제: {problem}"}]
    kn += [{"id": nid, "type": ROLE_TO_TYPE[n["role"]], "text": text_of(n)} for nid, n in by_id.items()]
    claims = [nid for nid, n in by_id.items() if n["role"] == "claim"]
    end = next((nid for nid, n in by_id.items() if n["role"] == "conclusion"), None)
    edges = [{"from": "q", "to": c} for c in claims]
    for nid, n in by_id.items():
        if n["role"] in ("evidence", "premise", "counter"):
            if n.get("target") not in by_id:
                problems.append(f"{nid}: target은 다른 노드의 id여야 한다(받은 값: {n.get('target')!r})")
            else:
                edges.append({"from": nid, "to": n["target"]})
    if end:
        edges += [{"from": c, "to": end} for c in claims]
    if problems:
        return None, {}, problems, []
    try:
        key = validate_answer_key({"topic": topic, "nodes": kn, "edges": edges})
    except AnswerKeyError as e:
        return None, {}, str(e).splitlines(), []
    return key, sources, [], notes


class AnswerKeyGenError(RuntimeError):
    """여러 번 시도해도 올바른 정답지를 만들지 못했을 때. problems에 마지막 문제 목록이 있다."""
    def __init__(self, msg, problems):
        super().__init__(msg)
        self.problems = problems


def make_answer_key(llm, topic, sentences, max_tries=3, style="direct"):
    """학생 글(논제+문장 목록) → 도식정답지. llm(prompt, temperature=, seed=) → 문자열.
    반환: (정답지, {"tries", "sources", "uncovered"}). 끝까지 실패하면 AnswerKeyGenError."""
    problems = None
    for attempt in range(1, max_tries + 1):
        prompt = build_prompt(topic, sentences, problems, style)
        raw = llm(prompt, temperature=0.0 if attempt == 1 else 0.3, seed=attempt)
        try:
            data = parse_json(raw)
        except ValueError as e:
            problems = [f"JSON으로 읽을 수 없다: {e}"]
            continue
        if style == "summary":
            data, problems = from_summary(data, len(sentences))
            if data is None:
                continue
        key, sources, problems, notes = assemble_answer_key(topic, sentences, data)
        if key is not None:
            used = {i for nums in sources.values() for i in nums}
            return key, {"tries": attempt, "sources": sources, "notes": notes,
                         "uncovered": [i for i, _ in sentences if i not in used]}
    raise AnswerKeyGenError("정답지를 만들지 못했다", problems)


# 실제 모델: 이 PC의 Ollama에 올라간 A.X 4.0 Light (eval_test/pipeline.py와 같은 호출 방식)
OLLAMA_URL = "http://127.0.0.1:11434/api/chat"
AX_MODEL = "cookieshake/a.x-4.0-light-imatrix:q4_k_m"


def ollama_llm(model=AX_MODEL, num_ctx=8192, num_predict=1500, timeout=600):
    def call(prompt, *, temperature=0.0, seed=0):
        body = json.dumps({"model": model, "stream": False, "format": "json", "keep_alive": "30m",
                           "options": {"temperature": temperature, "seed": seed, "num_ctx": num_ctx,
                                       "num_predict": num_predict},
                           "messages": [{"role": "user", "content": prompt}]}).encode("utf-8")
        req = urllib.request.Request(OLLAMA_URL, data=body, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read())["message"]["content"]
    return call

# %% [markdown]
# ## 8. 훈장님 단계: 평가 JSON → (호출 판단) → 정답지 → 수업 세션

# %%
def hunjang_structure_lesson(eval_json, llm):
    """평가 JSON을 보고 구성 스승이 필요하면 수업 세션을 만든다.
    반환: (세션 또는 None, {"called", "reasons", "meta"}). 정답지 생성이 끝내 실패하면 AnswerKeyGenError."""
    call, reasons = needs_structure_lesson(eval_json)
    if not call:
        return None, {"called": False, "reasons": reasons, "meta": None}
    topic, sentences = read_essay(eval_json)         # 판정·점수는 읽지 않는다
    key, meta = make_answer_key(llm, topic, sentences)
    return start_lesson(key), {"called": True, "reasons": reasons, "meta": meta}

# %% [markdown]
# ## 9. 정답지 생성 검증 (가짜 LLM)
#
# 가짜 LLM은 미리 정해 둔 출력을 차례로 돌려주고, 받은 프롬프트를 기록한다.
# 글 A·C는 앞의 가상 정답지 A·C의 원문이므로, 추출 결과를 조립하면 정답지와 같은 구조가 나와야 한다.

# %%
import copy

FAKE_ESSAY_C = ("학교 급식에 채식 메뉴를 늘려야 할까? 나는 채식 메뉴를 늘려야 한다고 생각한다. "
                "채식은 환경 부담을 줄여 준다. 채식을 하는 학생도 함께 먹을 수 있다. 영양 균형을 배우는 기회도 된다.")
TOPIC_A = "중학생 휴대폰 사용을 제한해야 하는지에 대한 자신의 생각을 서술하시오."
TOPIC_C = "학교 급식에 채식 메뉴를 늘려야 하는지에 대한 자신의 생각을 서술하시오."


def split_fake(essay):
    parts = re.findall(r".+?[.?!](?:\s|$)", essay)
    return [(i, p.strip()) for i, p in enumerate(parts, 1)]


SENT_A, SENT_C = split_fake(FAKE_ESSAY_A), split_fake(FAKE_ESSAY_C)
assert len(SENT_A) == 6 and len(SENT_C) == 5 and " ".join(t for _, t in SENT_A) == FAKE_ESSAY_A

OUT_A = {"problem": "휴대폰 제한?", "nodes": [
    {"id": "n1", "role": "claim", "sentences": [2], "label": "밤 시간 제한이 필요하다", "target": None},
    {"id": "n2", "role": "premise", "sentences": [3], "label": "잠이 성장에 중요하다", "target": "n1"},
    {"id": "n3", "role": "evidence", "sentences": [3], "label": "수면 시간이 줄어든다", "target": "n1"},
    {"id": "n4", "role": "counter", "sentences": [4], "label": "학습에도 쓴다", "target": "n1"},
    {"id": "n5", "role": "evidence", "sentences": [5], "label": "학습은 낮에도 가능하다", "target": "n4"},
    {"id": "n6", "role": "conclusion", "sentences": [6], "label": "밤 10시 이후 제한한다", "target": None}]}
OUT_C = {"problem": "채식 급식?", "nodes": [
    {"id": "n1", "role": "claim", "sentences": [2], "label": "채식 메뉴를 늘려야 한다", "target": None},
    {"id": "n2", "role": "evidence", "sentences": [3], "label": "환경 부담이 줄어든다", "target": "n1"},
    {"id": "n3", "role": "evidence", "sentences": [4], "label": "채식하는 학생도 먹을 수 있다", "target": "n1"},
    {"id": "n4", "role": "evidence", "sentences": [5], "label": "영양 균형을 배울 수 있다", "target": "n1"}]}


class ScriptedLLM:
    """미리 정한 응답(dict는 JSON 문자열로, 문자열은 그대로)을 차례로 돌려준다."""
    def __init__(self, *responses):
        self.responses, self.prompts, self.temps = list(responses), [], []

    def __call__(self, prompt, *, temperature=0.0, seed=0):
        self.prompts.append(prompt)
        self.temps.append(temperature)
        r = self.responses[min(len(self.prompts), len(self.responses)) - 1]
        return json.dumps(r, ensure_ascii=False) if isinstance(r, dict) else r


def fake_eval_json(sentences, topic, 문단내=3, 완결성=2, measured=True):
    """평가JSON예시.json의 모양을 줄여 만든 가짜 평가 JSON. 판정 문구가 정답지 프롬프트에 새는지 보려고 판정도 넣었다."""
    item = lambda name, score, extra=None: {"이름": name, "영역": "구성", "유형": "A", "score": score,
                                           "measured": measured, "근거": extra or []}
    return {"schema_version": "0.1", "논제": {"id": "T-0001", "text": topic},
            "답안": {"text": "…", "글자수": 0, "문장": [{"i": i, "text": t} for i, t in sentences]},
            "항목": [item("단어 사용의 적절성", 2),
                   item("문단 내 구조의 적절성", 문단내, [{"문장": 2, "판정": "주제문장", "이유": "문단 전체를 대표한다"}]),
                   dict(item("글 구조의 완결성", 완결성, [{"문장": 6, "판정": "마무리: 약함", "이유": "새로운 정리가 없다"}]),
                        판정={"q1": "있음", "q3": "약함"})]}


def same_structure(k1, k2):
    """도형 종류·글귀와 화살표(글귀 기준)가 같은지. id는 비교하지 않는다."""
    def sig(k):
        t = {n["id"]: n["text"] for n in k["nodes"]}
        return ({(n["type"], n["text"]) for n in k["nodes"]}, {(t[e["from"]], t[e["to"]]) for e in k["edges"]})
    return sig(k1) == sig(k2)


# 9-1 호출 조건: 낮은 점수 / 정상 / 측정 안 됨 / 항목 없음 / 이상한 점수
S = lambda **k: fake_eval_json(SENT_A, TOPIC_A, **k)
assert needs_structure_lesson(S(문단내=3, 완결성=2)) == (False, [])
assert needs_structure_lesson(S(문단내=1, 완결성=2)) == (True, [("문단 내 구조의 적절성", 1)])
assert needs_structure_lesson(S(문단내=3, 완결성=0)) == (True, [("글 구조의 완결성", 0)])
assert needs_structure_lesson(S(문단내=0, 완결성=1))[1] == [("문단 내 구조의 적절성", 0), ("글 구조의 완결성", 1)]
assert needs_structure_lesson(S(문단내=0, 완결성=0, measured=False)) == (False, [])
bad = S(); bad["항목"] = [it for it in bad["항목"] if it["이름"] != "글 구조의 완결성"]
assert raises(EvalJsonError, needs_structure_lesson, bad)
bad = S(); bad["항목"][1]["score"] = "낮음"
assert raises(EvalJsonError, needs_structure_lesson, bad)
assert raises(EvalJsonError, read_essay, {"논제": {"text": "x"}})
assert read_essay(S()) == (TOPIC_A, SENT_A)

# 9-2 프롬프트에는 논제·문장만 들어가고, 평가 판정·점수는 들어가지 않는다
prompt = build_prompt(*read_essay(S(문단내=0, 완결성=0)))
for leak in ("약함", "완결성", "판정", "score", "q3", "주제문장", "문단 내 구조"):
    assert leak not in prompt, leak
assert TOPIC_A in prompt and SENT_A[2][1] in prompt

# 9-3 가짜 LLM 출력 조립: 정답지 A·C와 같은 구조가 나온다
llm = ScriptedLLM(OUT_A)
key, meta = make_answer_key(llm, TOPIC_A, SENT_A)
assert same_structure(key, KEY_A) and meta["tries"] == 1 and meta["uncovered"] == [1]
assert meta["sources"]["n3"] == [3] and llm.temps == [0.0]
key, meta = make_answer_key(ScriptedLLM(OUT_C), TOPIC_C, SENT_C)
assert same_structure(key, KEY_C) and not any(n["type"] == "end" for n in key["nodes"])   # 결론 없는 글은 끝 단말이 없다

# 9-4 사소한 변형은 받아 준다: 코드 펜스, 번호가 문자열, 글귀에 이미 붙은 접두어, problem 없음
messy = copy.deepcopy(OUT_A); del messy["problem"]
messy["nodes"][0]["label"] = "주장: 밤 시간 제한이 필요하다"; messy["nodes"][1]["sentences"] = ["3"]
key, _ = make_answer_key(ScriptedLLM("```json\n" + json.dumps(messy, ensure_ascii=False) + "\n```"), TOPIC_A, SENT_A)
assert any(n["text"] == "주장: 밤 시간 제한이 필요하다" for n in key["nodes"])
assert key["nodes"][0]["text"].startswith("문제: ") and len(key["nodes"][0]["text"]) <= len("문제: ") + 20

# 9-5 잘못된 추출은 문제 목록과 함께 거부된다
def mutated(fn):
    d = copy.deepcopy(OUT_A); fn(d); return assemble_answer_key(TOPIC_A, SENT_A, d)

def why(fn):
    k, _, problems, _ = mutated(fn)
    assert k is None and problems
    return " ".join(problems)

assert "문장 목록" in why(lambda d: d["nodes"][0].update(sentences=[99]))                 # 없는 문장 번호
assert "문장 목록" in why(lambda d: d["nodes"][0].update(sentences=[]))
assert "겹친다" in why(lambda d: d["nodes"][2].update(label="잠이 성장에 중요하다", role="premise"))   # 글귀 중복
# 근거·반론이 결론을 가리키면 그 글귀가 속한 주장으로 옮기고 notes에 남긴다(정답지 검증은 근거→결론을 여전히 거부한다)
k, _, p, notes = mutated(lambda d: d["nodes"][2].update(target="n6"))
assert k is not None and not p and len(notes) == 1 and "n1" in notes[0]
assert any(e["from"] == "n3" and e["to"] == "n1" for e in k["edges"]) and not any(e["to"] == "n6" and e["from"] == "n3" for e in k["edges"])
k, _, p, notes = mutated(lambda d: d["nodes"][3].update(target="n6"))                       # 반론 → 결론도 같다
assert k is not None and any(e["from"] == "n4" and e["to"] == "n1" for e in k["edges"])
# 주장이 둘이면 글에서 앞쪽에 가장 가까운 주장으로 간다(없으면 뒤쪽에서 가장 가까운 주장)
two = {"problem": "둘?", "nodes": [
    {"id": "a", "role": "claim", "sentences": [2], "label": "첫째 주장", "target": None},
    {"id": "b", "role": "evidence", "sentences": [3], "label": "첫째 근거", "target": "z"},
    {"id": "c", "role": "claim", "sentences": [4], "label": "둘째 주장", "target": None},
    {"id": "d", "role": "evidence", "sentences": [5], "label": "둘째 근거", "target": "z"},
    {"id": "e", "role": "evidence", "sentences": [1], "label": "앞쪽 근거", "target": "z"},
    {"id": "z", "role": "conclusion", "sentences": [6], "label": "마무리", "target": None}]}
k, _, p, notes = assemble_answer_key(TOPIC_A, SENT_A, two)
got = {(e["from"], e["to"]) for e in k["edges"]}
assert k is not None and ("b", "a") in got and ("d", "c") in got and ("e", "a") in got and len(notes) == 3, (p, got)
assert not any(t == "z" and f not in ("a", "c") for f, t in got)
k, _, p, _ = mutated(lambda d: d["nodes"][4].update(target="n3"))                          # 근거 → 근거 사슬은 받는다
assert k is not None and not p
assert "돌고 돈다" in why(lambda d: (d["nodes"][2].update(target="n5"), d["nodes"][4].update(target="n3")))   # 근거끼리 순환
assert "target" in why(lambda d: d["nodes"][1].update(target="없는id"))
assert "claim" in why(lambda d: d["nodes"][0].update(role="evidence", target="n4"))        # 주장이 하나도 없음
assert "하나만" in why(lambda d: d["nodes"][1].update(role="conclusion", target=None))     # 결론 둘
assert "role" in why(lambda d: d["nodes"][1].update(role="이유"))
assert "id" in why(lambda d: d["nodes"][1].update(id="q"))                                 # 시작 단말 id와 충돌
assert "nodes" in assemble_answer_key(TOPIC_A, SENT_A, {"problem": "x"})[2][0]
assert "숫자" in why(lambda d: d["nodes"][5].update(label="밤 7시 이후 제한한다"))         # 원문(10)과 가깝지 않은 숫자는 거부
assert "숫자" in why(lambda d: d["nodes"][5].update(sentences=[5]))                       # 숫자가 없는 문장을 인용하면 거부
k, _, p, notes = mutated(lambda d: d["nodes"][5].update(label="밤 1시 이후 제한한다"))    # 10시를 1시로 줄인 요약은 고친다
assert k is not None and not p and len(notes) == 1 and "10" in notes[0]
assert any(n["text"] == "결론: 밤 10시 이후 제한한다" for n in k["nodes"])
k, _, p, notes = mutated(lambda d: d["nodes"][5].update(label="밤 10시 이후 제한"))       # 숫자가 맞으면 그대로
assert k is not None and notes == []
k, _, p, notes = mutated(lambda d: d["nodes"][5].update(label="밤 10시를 1시로 착각하지 않는다"))   # 맞는 숫자와 틀린 숫자가 섞이면 틀린 쪽만 고친다
assert k is not None and any(n["text"] == "결론: 밤 10시를 10시로 착각하지 않는다" for n in k["nodes"])

# 9-6 재시도: 첫 응답이 틀리면 문제 목록이 프롬프트에 붙고, 온도를 올려 다시 묻는다
wrong = copy.deepcopy(OUT_A); wrong["nodes"][0]["sentences"] = [99]
llm = ScriptedLLM("이건 JSON이 아니다", wrong, OUT_A)
key, meta = make_answer_key(llm, TOPIC_A, SENT_A)
assert meta["tries"] == 3 and same_structure(key, KEY_A)
assert "JSON으로 읽을 수 없다" in llm.prompts[1] and "문장 목록에 있는 번호" in llm.prompts[2]
assert "[앞선 답의 문제" not in llm.prompts[0] and llm.temps == [0.0, 0.3, 0.3]

# 9-7 끝까지 틀리면 정답지를 만들지 못한 것으로 알린다
llm = ScriptedLLM(wrong)
try:
    make_answer_key(llm, TOPIC_A, SENT_A, max_tries=2)
    raise AssertionError("실패해야 한다")
except AnswerKeyGenError as e:
    assert e.problems and len(llm.prompts) == 2

# 9-8 훈장님 단계: 점수가 낮으면 수업 세션이 만들어지고, 아니면 LLM을 부르지 않는다
llm = ScriptedLLM(OUT_A)
session, info = hunjang_structure_lesson(S(문단내=3, 완결성=1), llm)
assert info["called"] and info["reasons"] == [("글 구조의 완결성", 1)] and info["meta"]["tries"] == 1
assert same_structure(session.key, KEY_A)
build_correct(session, session.key)
assert session.submit()["result"].ending == "perfect"       # 생성한 정답지로 수업이 끝까지 돌아간다

llm = ScriptedLLM(OUT_A)
session, info = hunjang_structure_lesson(S(문단내=3, 완결성=3), llm)
assert session is None and not info["called"] and llm.prompts == []

llm = ScriptedLLM(OUT_C)
session, info = hunjang_structure_lesson(fake_eval_json(SENT_C, TOPIC_C, 문단내=1, 완결성=3), llm)
assert {p["pid"] for p in session.view()["pieces"]} == {"q"}      # 결론 없는 글: 시작 단말만 보인다
# 9-9 요약 방식: 요약 덩어리가 노드로 펴지고(여러 문장 덩어리 포함), 같은 정답지가 나온다. 틀린 참조는 문제로 돌아온다
OUT_A_S = {"problem": "휴대폰 제한?",
           "summary": [{"id": "s1", "sentences": [2], "text": "밤 시간 제한이 필요하다"},
                       {"id": "s2", "sentences": [3], "text": "잠이 성장에 중요하다"},
                       {"id": "s3", "sentences": [3], "text": "수면 시간이 줄어든다"},
                       {"id": "s4", "sentences": [4], "text": "학습에도 쓴다"},
                       {"id": "s5", "sentences": [5], "text": "학습은 낮에도 가능하다"},
                       {"id": "s6", "sentences": [6], "text": "밤 10시 이후 제한한다"}],
           "nodes": [{"id": "n1", "role": "claim", "summary": "s1", "target": None},
                     {"id": "n2", "role": "premise", "summary": "s2", "target": "n1"},
                     {"id": "n3", "role": "evidence", "summary": "s3", "target": "n1"},
                     {"id": "n4", "role": "counter", "summary": "s4", "target": "n1"},
                     {"id": "n5", "role": "evidence", "summary": "s5", "target": "n4"},
                     {"id": "n6", "role": "conclusion", "summary": "s6", "target": None}]}
llm = ScriptedLLM(OUT_A_S)
key, meta = make_answer_key(llm, TOPIC_A, SENT_A, style="summary")
assert same_structure(key, KEY_A) and meta["tries"] == 1 and "요약" in llm.prompts[0] and "summary" in llm.prompts[0]
assert "판정" not in llm.prompts[0] and "완결성" not in llm.prompts[0]
multi = copy.deepcopy(OUT_A_S); multi["summary"][2]["sentences"] = [3, 4]                  # 여러 문장 덩어리
key, meta = make_answer_key(ScriptedLLM(multi), TOPIC_A, SENT_A, style="summary")
assert meta["sources"]["n3"] == [3, 4]
bad = copy.deepcopy(OUT_A_S); bad["nodes"][2]["summary"] = "s99"                            # 없는 덩어리를 가리킴
llm = ScriptedLLM(bad, OUT_A_S)
key, meta = make_answer_key(llm, TOPIC_A, SENT_A, style="summary")
assert meta["tries"] == 2 and "요약 덩어리" in llm.prompts[1]
assert from_summary({"nodes": []})[0] is None
# 요약 방식 프롬프트의 예시 답도 같은 형식이다
ex = _summary_examples(PROMPT_EXAMPLES)
assert '"summary": [{"id": "s1"' in ex and '"label"' not in ex
# 9-10 요약 덩어리 상한: 짧은 글은 제한 없음, 긴 글은 문장 수의 70%까지. 넘으면 문제로 돌아가고 프롬프트에 상한이 적힌다
assert max_chunks(6) == 6 and max_chunks(8) == 8 and max_chunks(10) == 7 and max_chunks(21) == 14
long_s = [(i, f"문장 {i}") for i in range(1, 13)]
fine = {"problem": "?", "summary": [{"id": f"s{i}", "sentences": [i], "text": f"덩어리{i}"} for i in range(1, 13)],
        "nodes": [{"id": "n1", "role": "claim", "summary": "s1", "target": None}] +
                 [{"id": f"n{i}", "role": "evidence", "summary": f"s{i}", "target": "n1"} for i in range(2, 13)]}
assert from_summary(fine, 12)[0] is None and "너무 잘다" in from_summary(fine, 12)[1][0] and "8개 이하" in from_summary(fine, 12)[1][0]
assert from_summary(fine)[0] is not None                                                # 문장 수를 안 주면 검사하지 않는다
ok = {"problem": "?", "summary": [{"id": "s1", "sentences": [1, 2, 3], "text": "주장"}, {"id": "s2", "sentences": [4, 5, 6, 7], "text": "근거"}],
      "nodes": [{"id": "n1", "role": "claim", "summary": "s1", "target": None}, {"id": "n2", "role": "evidence", "summary": "s2", "target": "n1"}]}
assert from_summary(ok, 12)[0] is not None
assert "8개 이하" in build_prompt("논제", long_s, style="summary") and "개 이하" not in build_prompt("논제", long_s)
llm = ScriptedLLM(fine, ok)
key, meta = make_answer_key(llm, "논제", long_s, style="summary")
assert meta["tries"] == 2 and "너무 잘다" in llm.prompts[1] and meta["sources"]["n2"] == [4, 5, 6, 7]
print("정답지 생성 검증 전부 통과")

# %% [markdown]
# ## 10. 실제 모델(A.X 4.0 Light)로 돌려 보기
#
# 이 PC의 Ollama에 올라간 모델을 부른다. 시험 글 A·C는 프롬프트 예시와 다른 글이다.
# 모델 출력은 매번 달라질 수 있어서 정답으로 단언하지 않고, 가상 정답지와 같은 구조인지 눈으로 비교한다.
# 서버가 꺼져 있으면 건너뛴다. 환경변수 `GUSUNG_REAL=0`이면 실행하지 않는다.

# %%
RUN_REAL = os.environ.get("GUSUNG_REAL", "1") == "1"


def show_key(key, sources):
    t = {n["id"]: n["text"] for n in key["nodes"]}
    for n in key["nodes"]:
        src = f" (문장 {sources[n['id']]})" if n["id"] in sources else ""
        print(f"  [{n['id']}] {SHAPE_LABEL[NODE_SHAPE[n['type']]]}: {n['text']}{src}")
    for e in key["edges"]:
        print(f"    {t[e['from']]}  →  {t[e['to']]}")


def source_signature(key, sources):
    """글귀는 요약이라 표현이 달라지므로, (노드 종류, 인용한 문장 번호)와 화살표로 구조를 비교한다."""
    typ = {n["id"]: n["type"] for n in key["nodes"]}
    tag = {nid: (typ[nid], tuple(nums)) for nid, nums in sources.items()}
    tag["q"] = ("start", ())
    return set(tag.values()), {(tag[e["from"]], tag[e["to"]]) for e in key["edges"]}


REAL_RESULTS = {}
if RUN_REAL:
    real = ollama_llm()
    for name, topic, sents, fake_out in (("A", TOPIC_A, SENT_A, OUT_A), ("C", TOPIC_C, SENT_C, OUT_C)):
        exp_key, exp_meta = make_answer_key(ScriptedLLM(fake_out), topic, sents)    # 사람이 기대한 추출 결과
        t0 = time.time()
        try:
            key, meta = make_answer_key(real, topic, sents)
        except urllib.error.URLError as e:
            print("Ollama 서버에 연결할 수 없어 건너뜀:", e)
            break
        except AnswerKeyGenError as e:
            print(f"[글 {name}] 정답지 생성 실패: {e.problems}")
            continue
        REAL_RESULTS[name] = key
        got_n, got_e = source_signature(key, meta["sources"])
        exp_n, exp_e = source_signature(exp_key, exp_meta["sources"])
        print(f"[글 {name}] 시도 {meta['tries']}회, {time.time() - t0:.0f}초, 기대한 구조와 일치: {(got_n, got_e) == (exp_n, exp_e)}")
        print("  빠진 노드:", sorted(exp_n - got_n) or "없음", "/ 더 나온 노드:", sorted(got_n - exp_n) or "없음")
        print("  빠진 화살표:", len(exp_e - got_e), "/ 더 나온 화살표:", len(got_e - exp_e))
        if meta["notes"]:
            print("  코드가 고친 내용:", meta["notes"])
        show_key(key, meta["sources"])
else:
    print("RUN_REAL=0: 실제 모델 호출을 건너뜀")

# %% [markdown]
# ## 11. 훈장님 에이전트와의 계약(안)
#
# ```python
# session = start_lesson(answer_key, seed=None)   # 정답지가 잘못되면 AnswerKeyError → 훈장님이 다시 만들어 넘긴다
# session.view()      # UI가 그릴 상태: stage, instruction, pieces, edges, options
# session.place_shape / put_text / connect / ...  # 학생 조작
# session.submit()    # → {"ended", "correct", "result"}
# session.give_up()   # "잘 모르겠어요" 버튼 → 힌트 한 단계
# session.result      # 종료 후 LessonResult(ending, hints_used, solved_by_student, attempts, message)
# ```
#
# 수업 중에는 훈장님이 개입하지 않고, 종료되면 `LessonResult`를 받아 표현·내용 등 다른 분야 수업이 필요한지 판단한다.
#
# 훈장님 쪽 진입점은 `hunjang_structure_lesson(평가_json, llm)`이다. 평가 JSON에서 호출 조건을 보고, 필요하면 정답지를 만들어 세션을 돌려준다(필요 없으면 None).
#
# ## 남은 결정
# - **마무리·지시 멘트**: `INSTRUCTIONS`, `ENDINGS`는 초안이다. 특히 시작 멘트(입장 인사)는 아직 없다.
# - **정답지 변환 품질**: 정답지가 학생 글의 충실한 변환이므로, 변환 프롬프트와 정답지 검증 규칙(`ALLOWED_EDGES` 등)이 수업 품질을 좌우한다.
#
# ## 정답지 만들기 (훈장님 쪽, 결정된 것)
# - **입력은 학생 글 원문과 논제뿐이다.** 평가 JSON의 판정(완결성 "약함" 등)에 끌려가면 안 된다. 평가 JSON에서는 문장 번호 체계만 빌려 쓴다.
# - **글에 없는 요소는 만들지 않는다.** 결론이 없는 글은 끝 단말 없이 정답지를 만든다(주장-근거1-근거2-근거3 형식도 정상).
# - 시작(문제) 단말은 논제에서 코드가 만들고, 나머지는 LLM이 노드 단위로 추출한 뒤 코드가 엣지를 조립하고 `validate_answer_key`로 검증한다. 실패하면 오류 내용을 넣어 재시도한다.
# - 방식은 프롬프팅으로 시작한다. 파인튜닝은 사람이 만든 정답 도식 테스트셋으로 통과율을 재 본 뒤 필요할 때 검토한다.
# - **평가 JSON 연동**: 평가 JSON 스키마가 확정되면, 훈장님이 어떤 필드를 보고 구성 스승을 부르는지 정한다. 이 노트북은 스키마와 무관하다.
