"""답안 제출 이력(SQLite). 처음 낸 답안(작성·촬영)과 서당에서 고쳐 재평가받은 답안을 모두 남긴다."""
import json
import sqlite3
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

KST = timezone(timedelta(hours=9))
SOURCES = ("seodang", "gwageo")
INPUTS = ("typed", "ocr")

SCHEMA = """
CREATE TABLE IF NOT EXISTS submissions (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  student_id TEXT NOT NULL,
  source TEXT NOT NULL,
  input_method TEXT NOT NULL,
  parent_id INTEGER,
  topic_id TEXT,
  topic_text TEXT,
  text TEXT NOT NULL,
  eval_json TEXT NOT NULL,
  evaluator TEXT,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_sub_student ON submissions(student_id, id);
-- 로그인·다른 사람 답안 추천(accounts.py)
CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  username TEXT NOT NULL UNIQUE,
  pw_hash TEXT NOT NULL,
  display_name TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tokens (token TEXT PRIMARY KEY, user_id INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS likes (submission_id INTEGER NOT NULL, user_id INTEGER NOT NULL, PRIMARY KEY (submission_id, user_id));
"""


def sid(n):
    return f"sub_{int(n):06d}"


def nid(s):
    if isinstance(s, int):
        return s
    if isinstance(s, str) and s.startswith("sub_") and s[4:].isdigit():
        return int(s[4:])
    raise KeyError(s)


class History:
    def __init__(self, path):
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.lock = threading.Lock()
        with self.lock:
            self.db.executescript(SCHEMA)

    def add(self, student_id, source, input_method, topic, text, eval_json, evaluator, parent_id=None):
        if source not in SOURCES:
            raise ValueError(f"source는 {SOURCES} 중 하나")
        if input_method not in INPUTS:
            raise ValueError(f"input_method는 {INPUTS} 중 하나")
        now = datetime.now(KST).isoformat(timespec="seconds")
        with self.lock:
            cur = self.db.execute(
                "INSERT INTO submissions(student_id, source, input_method, parent_id, topic_id, topic_text, text, eval_json, evaluator, created_at)"
                " VALUES (?,?,?,?,?,?,?,?,?,?)",
                (student_id, source, input_method, nid(parent_id) if parent_id else None, topic.get("id"), topic.get("text", ""),
                 text, json.dumps(eval_json, ensure_ascii=False), evaluator, now))
            self.db.commit()
            return sid(cur.lastrowid), now

    def get(self, submission_id):
        with self.lock:
            r = self.db.execute("SELECT * FROM submissions WHERE id=?", (nid(submission_id),)).fetchone()
        if r is None:
            raise KeyError(submission_id)
        return self._row(r, full=True)

    def list(self, student_id):
        with self.lock:
            rows = self.db.execute("SELECT * FROM submissions WHERE student_id=? ORDER BY id DESC", (student_id,)).fetchall()
        return [self._row(r) for r in rows]

    @staticmethod
    def _row(r, full=False):
        ev = json.loads(r["eval_json"])
        d = {"submission_id": sid(r["id"]), "parent_id": sid(r["parent_id"]) if r["parent_id"] else None,
             "kind": "revision" if r["parent_id"] else "original", "student_id": r["student_id"],
             "source": r["source"], "input_method": r["input_method"], "topic_id": r["topic_id"], "topic_text": r["topic_text"],
             "created_at": r["created_at"], "evaluator": r["evaluator"],
             "area_avg": {k: v.get("평균") for k, v in (ev.get("영역") or {}).items()},
             "can_take_to_seodang": r["source"] == "seodang"}
        if full:
            d["text"], d["eval_json"] = r["text"], ev
        else:
            d["text_preview"] = r["text"][:80]
        return d
