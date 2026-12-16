"""로그인과 다른 사람의 과거시험 답안 보기·추천."""
from fastapi.testclient import TestClient

from hunjang import accounts as acc

ESSAY = "나는 숙제를 줄여야 한다고 생각한다. 숙제가 많으면 쉬는 시간이 사라진다. 따라서 숙제는 줄여야 한다."


def client():
    import api.app as A
    A.rt.history.__init__(":memory:")
    return TestClient(A.app)


def signup(c, name):
    r = c.post("/auth/signup", json={"username": name, "password": "pass1234", "display_name": name.upper()})
    assert r.status_code == 201
    return r.json()


def submit(c, who, source="gwageo"):
    r = c.post("/submissions", json={"student_id": who["student_id"], "source": source, "topic": {"text": "숙제 논제"}, "text": ESSAY})
    assert r.status_code == 201
    return r.json()["submission_id"]


def h(who):
    return {"Authorization": f"Bearer {who['token']}"}


def test_signup_login():
    c = client()
    a = signup(c, "alice")
    assert a["student_id"].startswith("usr_") and a["display_name"] == "ALICE"
    assert c.post("/auth/signup", json={"username": "alice", "password": "pass1234", "display_name": "x"}).status_code == 409
    assert c.post("/auth/login", json={"username": "alice", "password": "wrong"}).status_code == 401
    r = c.post("/auth/login", json={"username": "alice", "password": "pass1234"})
    assert r.status_code == 200 and r.json()["student_id"] == a["student_id"]


def test_answers_only_after_deadline(monkeypatch):
    c = client()
    a, b = signup(c, "alice"), signup(c, "bob")
    sa = submit(c, a)
    submit(c, b)
    submit(c, b, source="seodang")                       # 서당 글은 빠진다
    c.post("/submissions", json={"student_id": "stu_001", "source": "gwageo", "topic": {"text": "숙제 논제"}, "text": ESSAY})  # 가입 안 한 글도 빠진다
    week = acc.week_of(c.get(f"/submissions/{sa}").json()["created_at"])

    r = c.get("/gwageo/answers", params={"week": week}, headers=h(a)).json()
    assert r["closed"] is False and r["answers"] == []  # 마감 전엔 비어 있다
    assert c.get(f"/gwageo/answers/{sa}").status_code == 404

    monkeypatch.setattr(acc, "is_closed", lambda w, now=None: True)
    r = c.get("/gwageo/answers", params={"week": week}, headers=h(a)).json()
    assert r["closed"] is True
    assert sorted(x["display_name"] for x in r["answers"]) == ["ALICE", "BOB"]
    assert [x["mine"] for x in r["answers"] if x["display_name"] == "ALICE"] == [True]
    d = c.get(f"/gwageo/answers/{sa}").json()
    assert d["text"] == ESSAY and d["topic_text"] == "숙제 논제"


def test_like_toggle(monkeypatch):
    c = client()
    a, b = signup(c, "alice"), signup(c, "bob")
    sa = submit(c, a)
    monkeypatch.setattr(acc, "is_closed", lambda w, now=None: True)
    assert c.post(f"/gwageo/answers/{sa}/like").status_code == 401        # 로그인 필요
    assert c.post(f"/gwageo/answers/{sa}/like", headers=h(a)).status_code == 400  # 내 글
    assert c.post(f"/gwageo/answers/{sa}/like", headers=h(b)).json() == {"likes": 1, "liked": True}
    assert c.post(f"/gwageo/answers/{sa}/like", headers=h(b)).json() == {"likes": 0, "liked": False}


def test_order_by_likes(monkeypatch):
    c = client()
    a, b, d = signup(c, "alice"), signup(c, "bob"), signup(c, "dan")
    sa, sb, sd = submit(c, a), submit(c, b), submit(c, d)
    week = acc.week_of(c.get(f"/submissions/{sa}").json()["created_at"])
    monkeypatch.setattr(acc, "is_closed", lambda w, now=None: True)
    card = acc.Accounts._card                                  # 점수는 ALICE가 가장 높게: 그래도 추천이 먼저
    monkeypatch.setattr(acc.Accounts, "_card", lambda self, r, me: {**card(self, r, me), "avg": 3.0} if r["display_name"] == "ALICE" else card(self, r, me))
    c.post(f"/gwageo/answers/{sb}/like", headers=h(a))
    c.post(f"/gwageo/answers/{sb}/like", headers=h(d))
    c.post(f"/gwageo/answers/{sd}/like", headers=h(a))
    r = c.get("/gwageo/answers", params={"week": week}).json()
    assert [x["display_name"] for x in r["answers"]] == ["BOB", "DAN", "ALICE"]  # 추천 2 · 1 · 0
