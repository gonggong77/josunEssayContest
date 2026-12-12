import json

from fastapi.testclient import TestClient

from hunjang import config


def client():
    import api.app as A
    A.rt.history.__init__(":memory:")
    return TestClient(A.app)


ESSAY = ("학교에서 숙제를 없애야 할까? 나는 숙제를 줄여야 한다고 생각한다. 숙제가 많으면 쉬는 시간이 사라진다. "
         "어떤 사람들은 숙제가 복습에 도움이 된다고 한다. 하지만 복습은 수업 시간에도 할수 있다. 따라서 숙제는 줄여야 한다.")


def test_gwageo_cannot_go_to_seodang():
    c = client()
    r = c.post("/submissions", json={"student_id": "a", "source": "gwageo", "topic": {"text": "논제 600자"}, "text": ESSAY})
    assert r.status_code == 201
    r = c.post("/seodang/sessions", json={"submission_id": r.json()["submission_id"]})
    assert r.status_code == 403


def test_full_flow_with_structure_lesson_and_revision():
    c = client()
    ev = json.load(open(config.EXAMPLE_EVAL, encoding="utf-8"))
    ev["답안"]["문장"] = [{"i": i, "text": t} for i, t in enumerate(
        ["학교에서 숙제를 없애야 할까?", "나는 숙제를 줄여야 한다고 생각한다.", "숙제가 많으면 쉬는 시간이 사라진다.",
         "하지만 복습은 수업 시간에도 할수 있다.", "따라서 숙제는 줄여야 한다."], 1)]
    for it in ev["항목"]:
        it["score"] = {"글 구조의 완결성": 1, "문법의 정확성": 1}.get(it["이름"], 3)
    sub = c.post("/submissions", json={"student_id": "b", "topic": ev["논제"], "text": ESSAY, "eval_json": ev}).json()
    t = c.post("/seodang/sessions", json={"submission_id": sub["submission_id"]}).json()
    sid = t["session_id"]
    assert t["messages"][0]["speaker"] == "hunjang"
    assert t["phase"] == "ready" and t["ui"]["mode"] == "confirm_start"     # 수업 계획을 알리고 학생의 '네'를 기다린다
    assert all(l["status"] == "pending" for l in t["lesson_plan"]["lessons"])
    assert not any(m["speaker"] == "expression" for m in t["messages"])
    t = c.post(f"/seodang/sessions/{sid}/messages", json={"text": "네"}).json()
    assert any(m["speaker"] == "expression" for m in t["messages"])          # 그제야 표현 스승이 말한다
    t = c.post(f"/seodang/sessions/{sid}/messages", json={"text": "복습은 수업 시간에도 할 수 있다."}).json()
    assert t["phase"] == "structure_lesson" and t["ui"]["mode"] == "structure_lesson"
    assert c.post(f"/seodang/sessions/{sid}/messages", json={"text": "안녕"}).status_code == 409
    gid = t["ui"]["lesson_id"]
    v = c.get(f"/lessons/{gid}").json()
    assert v["view"]["stage"] == 0 and v["view"]["can_build"]
    bad = c.post(f"/lessons/{gid}/actions", json={"op": "remove_piece", "args": {"pid": "q"}}).json()
    assert bad["ok"] is False and bad["error"]
    for _ in range(4):
        o = c.post(f"/lessons/{gid}/actions", json={"op": "give_up"}).json()
    assert o["ended"] and o["turn"]["messages"][0]["speaker"] == "structure"   # 이이 선생 마무리 멘트
    t = o["turn"]
    assert t["phase"] == "revision_offered" and t["ui"]["mode"] == "revision_offer"
    t = c.post(f"/seodang/sessions/{sid}/revision", json={"text": ESSAY.replace("할수", "할 수")}).json()
    assert t["phase"] == "ended" and t["ui"]["mode"] == "reevaluated"
    hist = c.get("/students/b/submissions").json()["submissions"]
    assert [h["kind"] for h in hist] == ["revision", "original"] and hist[0]["parent_id"] == sub["submission_id"]
    full = c.get(f"/seodang/sessions/{sid}").json()
    assert len(full["messages"]) > len(t["messages"])


def test_choice_flow_and_leave():
    c = client()
    ev = json.load(open(config.EXAMPLE_EVAL, encoding="utf-8"))
    for it in ev["항목"]:
        it["score"] = {"사고의 창의성": 2, "분량의 적절성": 2}.get(it["이름"], 3)
    sub = c.post("/submissions", json={"student_id": "c", "topic": ev["논제"], "text": "글", "eval_json": ev}).json()
    t = c.post("/seodang/sessions", json={"submission_id": sub["submission_id"]}).json()
    assert t["ui"]["mode"] == "choose_items" and {x["item"] for x in t["ui"]["candidates"]} == {"사고의 창의성", "분량의 적절성"}
    t = c.post(f"/seodang/sessions/{t['session_id']}/messages", json={"selected_items": []}).json()
    assert t["ui"]["mode"] == "revision_offer"
    t = c.post(f"/seodang/sessions/{t['session_id']}/leave").json()
    assert t["phase"] == "ended" and t["ui"]["mode"] == "ended"


def test_version_and_bad_eval_json():
    c = client()
    assert c.get("/version").json()["prompt_version"] == "v5"
    r = c.post("/submissions", json={"student_id": "d", "topic": {"text": "x"}, "text": "글", "eval_json": {"항목": []}})
    assert r.status_code == 422
