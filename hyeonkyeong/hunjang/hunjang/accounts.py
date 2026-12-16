"""로그인(아이디·비밀번호)과 다른 사람의 과거시험 답안 보기·추천. 테이블은 history.py SCHEMA에 있다.

로그인한 학생의 student_id 는 usr_<id>. 다른 사람 답안은 과거시험 답안만, 그 회차가 마감된 뒤에만 보인다.
"""
import hashlib
import json
import secrets
from datetime import datetime, timedelta

from .history import KST, nid, sid

# 앱 app/src/data/gwageoWeek.ts 의 GWAGEO_START_DATE 와 같아야 한다(둘 중 하나를 바꾸면 다른 하나도)
GWAGEO_START = datetime(2026, 12, 14, tzinfo=KST)
WEEK = timedelta(days=7)


class AuthError(Exception):
    def __init__(self, status, detail):
        super().__init__(detail)
        self.status, self.detail = status, detail


def week_of(created_at: str) -> int:
    return max(1, int((datetime.fromisoformat(created_at) - GWAGEO_START) // WEEK) + 1)


def is_closed(week: int, now=None) -> bool:
    return (now or datetime.now(KST)) >= GWAGEO_START + week * WEEK


def _hash(password, salt=None):
    salt = salt or secrets.token_hex(16)
    h = hashlib.scrypt(password.encode(), salt=salt.encode(), n=2 ** 14, r=8, p=1).hex()
    return f"{salt}${h}"


def student_id(user_id):
    return f"usr_{user_id}"


class Accounts:
    def __init__(self, history):
        self.h = history  # History 의 db·lock 을 함께 쓴다(시험에서 history 를 새로 만들어도 따라간다)

    def _q(self, sql, args=(), one=False, write=False):
        with self.h.lock:
            cur = self.h.db.execute(sql, args)
            if write:
                self.h.db.commit()
                return cur
            return cur.fetchone() if one else cur.fetchall()

    def _login_result(self, user_id, display_name):
        token = secrets.token_urlsafe(32)
        self._q("INSERT INTO tokens(token, user_id) VALUES (?,?)", (token, user_id), write=True)
        return {"token": token, "student_id": student_id(user_id), "display_name": display_name}

    def signup(self, username, password, display_name):
        username, display_name = username.strip(), display_name.strip()
        if not (3 <= len(username) <= 20) or not username.replace("_", "").isalnum():
            raise AuthError(400, "아이디는 영문·숫자 3~20자로 지어 주세요.")
        if len(password) < 4:
            raise AuthError(400, "비밀번호는 4자 이상으로 해 주세요.")
        if not (1 <= len(display_name) <= 10):
            raise AuthError(400, "이름은 1~10자로 지어 주세요.")
        if self._q("SELECT 1 FROM users WHERE username=?", (username,), one=True):
            raise AuthError(409, "이미 있는 아이디예요.")
        cur = self._q("INSERT INTO users(username, pw_hash, display_name) VALUES (?,?,?)",
                      (username, _hash(password), display_name), write=True)
        return self._login_result(cur.lastrowid, display_name)

    def login(self, username, password):
        r = self._q("SELECT * FROM users WHERE username=?", (username.strip(),), one=True)
        if not r or _hash(password, r["pw_hash"].split("$")[0]) != r["pw_hash"]:
            raise AuthError(401, "아이디 또는 비밀번호가 맞지 않아요.")
        return self._login_result(r["id"], r["display_name"])

    def user_of(self, token):
        """토큰의 사용자 {id, display_name}. 토큰이 없거나 틀리면 None."""
        if not token:
            return None
        r = self._q("SELECT u.id, u.display_name FROM tokens t JOIN users u ON u.id=t.user_id WHERE t.token=?", (token,), one=True)
        return dict(r) if r else None

    # ---------- 다른 사람의 과거시험 답안 ----------
    def _public_rows(self, week):
        """그 회차 과거시험 답안 중 가입한 학생의 것, 한 사람당 마지막 1편."""
        rows = self._q("SELECT s.*, u.id AS uid, u.display_name FROM submissions s JOIN users u ON s.student_id = 'usr_' || u.id"
                       " WHERE s.source='gwageo' ORDER BY s.id DESC")
        seen, out = set(), []
        for r in rows:
            if week_of(r["created_at"]) == week and r["uid"] not in seen:
                seen.add(r["uid"])
                out.append(r)
        return out

    def _card(self, r, me):
        ev = json.loads(r["eval_json"])
        items = ev.get("항목") or []
        likes = self._q("SELECT user_id FROM likes WHERE submission_id=?", (r["id"],))
        return {"submission_id": sid(r["id"]), "display_name": r["display_name"], "text_preview": r["text"][:80],
                "avg": round(sum(i["score"] for i in items) / len(items), 2) if items else 0,
                "area_avg": {k: v.get("평균") for k, v in (ev.get("영역") or {}).items()},
                "likes": len(likes), "liked": bool(me) and any(x["user_id"] == me["id"] for x in likes),
                "mine": bool(me) and r["uid"] == me["id"]}

    def answers(self, week, me):
        if not is_closed(week):
            return {"week": week, "closed": False, "answers": []}
        cards = [self._card(r, me) for r in self._public_rows(week)]
        cards.sort(key=lambda c: (-c["likes"], -c["avg"]))  # 추천 많은 순, 같으면 점수 순
        return {"week": week, "closed": True, "answers": cards}

    def _public_row(self, submission_id):
        try:
            n = nid(submission_id)
        except KeyError:
            raise AuthError(404, "없는 답안입니다.")
        r = self._q("SELECT s.*, u.id AS uid, u.display_name FROM submissions s JOIN users u ON s.student_id = 'usr_' || u.id"
                    " WHERE s.id=? AND s.source='gwageo'", (n,), one=True)
        if not r or not is_closed(week_of(r["created_at"])):
            raise AuthError(404, "없는 답안입니다.")
        return r

    def answer(self, submission_id, me):
        r = self._public_row(submission_id)
        ev = json.loads(r["eval_json"])
        return {**self._card(r, me), "week": week_of(r["created_at"]), "topic_text": r["topic_text"], "text": r["text"],
                "comments": ev.get("한줄평") or {}}

    def toggle_like(self, submission_id, me):
        if not me:
            raise AuthError(401, "로그인이 필요해요.")
        r = self._public_row(submission_id)
        if r["uid"] == me["id"]:
            raise AuthError(400, "내 글에는 추천할 수 없어요.")
        if self._q("SELECT 1 FROM likes WHERE submission_id=? AND user_id=?", (r["id"], me["id"]), one=True):
            self._q("DELETE FROM likes WHERE submission_id=? AND user_id=?", (r["id"], me["id"]), write=True)
        else:
            self._q("INSERT INTO likes(submission_id, user_id) VALUES (?,?)", (r["id"], me["id"]), write=True)
        c = self._card(r, me)
        return {"likes": c["likes"], "liked": c["liked"]}
