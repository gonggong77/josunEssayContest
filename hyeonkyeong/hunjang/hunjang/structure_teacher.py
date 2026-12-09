"""구성 스승(이이 선생): 6유형 도식 정답지로 하는 퍼즐 수업. LLM 없이 규칙으로 돈다.

옛 노트북(구성스승_도식수업.ipynb)의 수업 방식은 그대로 두고, 도형 5종 대신 유형별 칸(role)을 쓴다.
  - 시작: 정답지의 유형과, 그 유형의 '처음 주어지는 칸'(anchors: 입장·문제 상황 등)만 글귀와 함께 보인다.
          답안에 없는 필수 칸(missing)은 퍼즐에서 빼고 '자네 글에 없는 자리'로 따로 보여 준다.
  - 학생 조작: 칸 놓기(place_slot), 글귀 놓기(보기에서 고름), 칸 잇기(connect). 제출 또는 "잘 모르겠어요".
  - 힌트1: 남은 칸의 50%(내림) 공개 / 힌트2: 칸·연결 100% 공개(글귀는 빔) / 힌트3: 글귀 50% / 힌트4: 전부 공개 → 끝.
  - 힌트로 넘어갈 때 맞게 놓은 조각(칸·글귀·연결)은 남기고 틀린 것만 지운다. 오답 안내는 하지 않는다.
  - 판정: (칸 종류, 글귀) 집합과 (글귀 → 글귀) 연결 집합이 정답지와 같으면 정답.
"""
import random
from dataclasses import dataclass, field

from . import diagram_templates as dt

INSTRUCTIONS = {
    0: "이 글은 '{type_label}'의 짜임이오. 처음 주어진 칸을 실마리로, 남은 칸을 놓고 글귀를 채운 뒤 칸끼리 이어 글의 짜임을 완성해 보시오.",
    1: "칸의 절반을 보여 주었소. 남은 칸과 글귀를 채워 보시오.",
    2: "칸과 이음을 모두 보여 주었소. 빈 칸에 알맞은 글귀를 넣어 보시오.",
    3: "글귀의 절반을 보여 주었소. 남은 글귀를 넣어 보시오.",
}
MISSING_NOTE = "흐리게 보이는 칸은 자네 글에 없는 자리요. 이번 퍼즐에서는 채우지 않아도 되오."
ENDINGS = {
    "normal": "수업은 여기까지요. 글의 짜임을 눈으로 보았으니, 다음 글을 쓸 때 이 도식을 떠올려 보시오.",
    "perfect": "참으로 훌륭하오! 도움 없이 단번에 글의 짜임을 짚어 냈구려. 글의 뼈대를 보는 눈이 이미 트였소.",
}
MISSING_ENDING = " 그리고 자네 글에 비어 있던 자리({labels})도 다음 글에서는 채워 보시오."


class LessonError(RuntimeError):
    """지금 단계에서 할 수 없는 조작."""


@dataclass
class Piece:
    pid: str
    role: str
    text: str | None = None
    role_locked: bool = False    # 처음부터 주어졌거나 힌트로 주어진 칸(지울 수 없음)
    text_locked: bool = False    # 주어진 글귀(바꿀 수 없음)


@dataclass
class LessonResult:
    """수업이 끝나고 훈장님에게 돌려주는 값."""
    ending: str               # perfect(힌트 없이 첫 제출 정답) | normal
    hints_used: int           # 0~4
    solved_by_student: bool   # 학생이 맞혀서 끝났는지(False면 힌트4 공개로 끝남)
    attempts: int             # 제출 횟수
    message: str              # 이이 선생의 마무리 멘트
    type: str = ""
    missing_roles: list = field(default_factory=list)


class LessonSession:
    FREE_BUILD_STAGES = (0, 1)   # 이 단계에서만 학생이 칸을 놓고 이을 수 있다

    def __init__(self, key, seed=None):
        if key.get("version") != dt.VERSION:
            raise dt.AnswerKeyError([f"정답지 판이 다르다: {key.get('version')!r} (기대 {dt.VERSION})"])
        if key.get("type") == dt.UNDECIDABLE:
            raise dt.AnswerKeyError(["판정 불가 정답지로는 도식 수업을 할 수 없다"])
        self.key = key
        self.type = key["type"]
        self.tpl = dt.TEMPLATES[self.type]
        self._by_id = {n["id"]: n for n in key["nodes"]}
        self._missing = [n for n in key["nodes"] if n["missing"]]
        live = [n for n in key["nodes"] if not n["missing"]]
        self._node_by_text = {n["text"]: n for n in live}
        self._edges = {(e["from"], e["to"]) for e in key["edges"]
                       if not self._by_id[e["from"]]["missing"] and not self._by_id[e["to"]]["missing"]}
        self._nbrs = {n["id"]: (frozenset(a for a, b in self._edges if b == n["id"]),
                                frozenset(b for a, b in self._edges if a == n["id"])) for n in live}
        self._anchors = [n["id"] for n in live if n["role"] in self.tpl["anchors"]]
        self._mid = [n["id"] for n in live if n["role"] not in self.tpl["anchors"]]
        if not self._mid:
            raise dt.AnswerKeyError(["학생이 채울 칸이 없다"])
        rng = random.Random(seed)
        self._slot_order = rng.sample(self._mid, len(self._mid))     # 힌트1에서 먼저 공개할 칸
        self._text_order = rng.sample(self._mid, len(self._mid))     # 힌트3에서 먼저 공개할 글귀
        self._option_order = rng.sample(self._mid, len(self._mid))   # 보기 순서
        self.hints_used = 0
        self.attempts = 0
        self.result = None
        self._seq = 0
        self._build_state(0)

    # ---- 상태 구성 -------------------------------------------------
    def _build_state(self, stage, carry=None):
        self.pieces, self.edges = {}, {}
        for nid in self._anchors:
            n = self._by_id[nid]
            self.pieces[nid] = Piece(nid, n["role"], n["text"], True, True)
        k = len(self._mid) // 2
        if stage >= 1:
            shown = set(self._slot_order[:k]) if stage == 1 else set(self._mid)
            for nid in shown:
                self.pieces[nid] = Piece(nid, self._by_id[nid]["role"], None, True, False)
        visible = set(self.pieces)
        for a, b in self._edges:
            if a in visible and b in visible:
                self.edges[(a, b)] = True    # True = 주어진 이음(지울 수 없음)
        if stage >= 3:
            reveal = set(self._text_order[:k]) if stage == 3 else set(self._mid)
            for nid in reveal:
                self.pieces[nid].text = self._by_id[nid]["text"]
                self.pieces[nid].text_locked = True
        if carry:
            self._carry_over(*carry)

    def _equivalent(self, u, v):
        """두 칸이 구조상 같은 자리인지(종류가 같고 들어오고 나가는 이웃이 같다)."""
        return u == v or (self._by_id[u]["role"] == self._by_id[v]["role"] and self._nbrs[u] == self._nbrs[v])

    def _carry_over(self, old_pieces, old_edges):
        """힌트로 상태를 새로 만든 뒤, 학생이 맞게 놓은 칸·글귀·이음을 옮겨 온다(구성 스승 노트북과 같은 기준)."""
        mapping, filled = {}, set()
        for p in old_pieces.values():
            if p.pid in self._anchors:
                mapping[p.pid] = p.pid
        for p in old_pieces.values():
            if p.pid in mapping or p.text is None:
                continue
            v = self._node_by_text.get(p.text)
            if v is None or v["role"] != p.role:
                continue
            shown = self.pieces.get(v["id"])
            if shown is not None and shown.text == p.text:
                mapping[p.pid] = v["id"]
                continue
            if p.pid in self._by_id:          # 힌트로 주어졌던 빈 칸: 자리가 같을 때만 인정
                if not self._equivalent(p.pid, v["id"]):
                    continue
                cands = [p.pid, v["id"]]
            else:                             # 학생이 직접 놓은 칸: 글귀의 자리로 간다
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
                if q.text == p.text:
                    mapping[p.pid] = t
                    break
            else:
                if p.pid not in self._by_id and v["id"] not in self.pieces:
                    self.pieces[p.pid] = Piece(p.pid, p.role, p.text)   # 아직 공개되지 않은 자리: 그대로 둔다
                    mapping[p.pid] = p.pid
        node_of = {pid: (self._node_by_text[q.text]["id"] if q.text else pid) for pid, q in self.pieces.items()}
        for (a, b), locked in old_edges.items():
            na, nb = mapping.get(a), mapping.get(b)
            if locked or na is None or nb is None or (na, nb) in self.edges:
                continue
            if (node_of[na], node_of[nb]) in self._edges:
                self.edges[(na, nb)] = False

    def _require_open(self):
        if self.result is not None:
            raise LessonError("수업이 이미 끝났다")

    def _piece(self, pid):
        if pid not in self.pieces:
            raise LessonError(f"없는 조각: {pid}")
        return self.pieces[pid]

    # ---- 학생 조작 -------------------------------------------------
    def place_slot(self, role):
        self._require_open()
        if self.hints_used not in self.FREE_BUILD_STAGES:
            raise LessonError("칸이 모두 주어졌다")
        if role not in self.tpl["roles"]:
            raise LessonError(f"이 유형에 없는 칸: {role!r}")
        self._seq += 1
        pid = f"stu{self._seq}"
        self.pieces[pid] = Piece(pid, role)
        return pid

    def remove_piece(self, pid):
        self._require_open()
        if self._piece(pid).role_locked:
            raise LessonError("주어진 칸은 지울 수 없다")
        del self.pieces[pid]
        for e in [e for e in self.edges if pid in e]:
            del self.edges[e]

    def put_text(self, pid, text):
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
        """a 칸을 b 칸에 잇는다(a가 b에 딸리거나 b를 겨냥한다). 템플릿이 허용하지 않는 칸끼리는 이을 수 없다."""
        self._require_open()
        if self.hints_used not in self.FREE_BUILD_STAGES:
            raise LessonError("이음이 모두 주어졌다")
        pa, pb = self._piece(a), self._piece(b)
        if a == b or (a, b) in self.edges:
            raise LessonError("이어질 수 없는 이음")
        allowed = self.tpl["roles"][pa.role]["out"]
        if pb.role not in allowed:
            ra, rb = dt.role_label(self.type, pa.role), dt.role_label(self.type, pb.role)
            raise LessonError(f"'{ra}' 칸은 '{rb}' 칸에 이을 수 없다")
        self.edges[(a, b)] = False

    def disconnect(self, a, b):
        self._require_open()
        if (a, b) not in self.edges:
            raise LessonError("없는 이음")
        if self.edges[(a, b)]:
            raise LessonError("주어진 이음은 지울 수 없다")
        del self.edges[(a, b)]

    # ---- 제출 / 잘 모르겠어요 ----------------------------------------
    def submit(self):
        self._require_open()
        self.attempts += 1
        if not self._is_correct():
            return {"ended": False, "correct": False, "stage": self.hints_used, "instruction": None, "result": None}
        ending = "perfect" if (self.hints_used == 0 and self.attempts == 1) else "normal"
        return self._finish(ending, solved=True)

    def give_up(self):
        self._require_open()
        old = (self.pieces, self.edges)
        self.hints_used += 1
        self._build_state(self.hints_used, carry=old if self.hints_used < 4 else None)
        if self.hints_used >= 4:
            return self._finish("normal", solved=False)
        return {"ended": False, "correct": None, "stage": self.hints_used, "instruction": self.instruction(), "result": None}

    def _finish(self, ending, solved):
        miss = self.missing_labels()
        msg = ENDINGS[ending] + (MISSING_ENDING.format(labels=", ".join(miss)) if miss else "")
        self.result = LessonResult(ending, self.hints_used, solved, self.attempts, msg, self.type, miss)
        return {"ended": True, "correct": solved, "stage": self.hints_used, "instruction": None, "result": self.result}

    # ---- 판정 ----------------------------------------------------
    def _is_correct(self):
        seen = set()
        for p in self.pieces.values():
            if p.text is None or p.text in seen:
                return False
            n = self._node_by_text.get(p.text)
            if n is None or n["role"] != p.role:
                return False
            seen.add(p.text)
        if seen != set(self._node_by_text):
            return False
        got = {(self._node_by_text[self.pieces[a].text]["id"], self._node_by_text[self.pieces[b].text]["id"]) for a, b in self.edges}
        return got == self._edges

    # ---- 화면 상태 ------------------------------------------------
    def missing_labels(self):
        out = []
        for n in self._missing:
            if n["role_label"] not in out:
                out.append(n["role_label"])
        return out

    def instruction(self):
        if self.result:
            return None
        s = INSTRUCTIONS[self.hints_used].format(type_label=self.key["type_label"])
        if self.hints_used == 0 and self._missing:
            s += " " + MISSING_NOTE
        return s

    def options(self):
        """보기: 아직 놓이지 않은 글귀(섞인 순서)."""
        used = {p.text for p in self.pieces.values() if p.text}
        return [self._by_id[i]["text"] for i in self._option_order if self._by_id[i]["text"] not in used]

    def view(self):
        tags = {n["text"]: n["tag"] for n in self._node_by_text.values() if n["tag"]}
        return {
            "stage": self.hints_used,
            "type": self.type,
            "type_label": self.key["type_label"],
            "relation": self.key.get("relation"),
            "instruction": self.instruction(),
            "slots": dt.roles_of(self.type),      # 이 유형의 칸 목록(놓을 수 있는 칸 + 이을 수 있는 칸)
            "pieces": [dict(vars(p), role_label=dt.role_label(self.type, p.role),
                            tag=(tags.get(p.text) if p.text else None)) for p in self.pieces.values()],
            "edges": [{"from": a, "to": b, "locked": lk} for (a, b), lk in self.edges.items()],
            "options": self.options(),
            "missing": [{"role": n["role"], "role_label": n["role_label"]} for n in self._missing],
        }


def start_lesson(key, seed=None):
    """훈장님이 부르는 진입점. 정답지로 수업할 수 없으면 diagram_templates.AnswerKeyError."""
    return LessonSession(key, seed)


def result_json(r):
    if r is None:
        return None
    return {"ending": r.ending, "hints_used": r.hints_used, "solved_by_student": r.solved_by_student,
            "attempts": r.attempts, "message": r.message, "type": r.type, "missing_roles": r.missing_roles}
