"""API 서버 연기 시험: 엔드포인트를 한 번씩 불러 결과와 걸린 시간을 출력한다. 하나라도 틀리면 종료 코드 1.

사용: python smoke_test.py [--base http://127.0.0.1:8001] [--image ../ocr/page/data/t3/T3_2.jpg]
표준 라이브러리만 쓴다(서버가 이미 떠 있어야 함).
"""
import argparse, base64, json, sys, time, urllib.error, urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ap = argparse.ArgumentParser()
ap.add_argument("--base", default="http://127.0.0.1:8001")
ap.add_argument("--image", default=str(HERE.parent / "ocr" / "page" / "data" / "t3" / "T3_2.jpg"))
a = ap.parse_args()

PROBLEM = "[문제] 저작권 보호 기간을 늘리는 것은 창작을 북돋우는가, 가로막는가? 자신의 입장을 정하여 논술하시오."
results = []


def call(method, path, body=None, timeout=600):
    data = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(a.base + path, data=data, method=method,
                                 headers={"Content-Type": "application/json", "Origin": "http://localhost"})
    t = time.time()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            code, text, cors = r.status, r.read().decode("utf-8"), r.headers.get("access-control-allow-origin")
    except urllib.error.HTTPError as e:
        code, text, cors = e.code, e.read().decode("utf-8"), e.headers.get("access-control-allow-origin")
    sec = time.time() - t
    try:
        js = json.loads(text)
    except ValueError:
        js = {"_raw": text[:500]}
    return code, js, sec, cors


def check(name, method, path, body, ok, show=None, expect=200):
    code, js, sec, cors = call(method, path, body)
    try:
        passed = code == expect and bool(ok(js))
    except Exception as e:
        passed = False
        js = {**js, "_check_error": repr(e)}
    results.append((name, passed, sec))
    print(f"\n=== {'통과' if passed else '실패'} | {name} | {method} {path} | HTTP {code} | {sec:.2f}초 | CORS {cors}")
    out = show(js) if (show and passed) else js
    print(json.dumps(out, ensure_ascii=False, indent=1)[:2500])
    return js


# 1) 상태
check("상태", "GET", "/health", None,
      lambda j: j["ok"] and all(m["loaded"] for m in j["models"].values()))

# 2) 문제생성 — 영어 id(society) → 한글 카테고리로 바뀌는지도 본다
sid = f"smoke_{int(time.time())}"
check("문제생성 추천", "POST", "/qg/recommend",
      {"student_id": sid, "category": "society", "text": "청소년 아르바이트 최저임금에 대한 논제 추천해 줘"},
      lambda j: j["category"] in {"자유주제", "사회", "과학", "철학", "예체능"} and len(j["topics"]) == 2
      and all(t["question"] for t in j["topics"]) and "seconds" in j["meta"])
check("문제생성 기억 지우기", "POST", "/qg/reset", {"student_id": sid}, lambda j: j["ok"] is True)
check("문제생성 잘못된 카테고리 → 400", "POST", "/qg/recommend",
      {"student_id": sid, "category": "수학", "text": "논제 줘"}, lambda j: j["detail"], expect=400)

# 3) 메모봇 — 과거시험 세션(5회 제한)
mid = f"memo_{sid}"
check("메모봇 세션 시작", "POST", "/memo/sessions", {"session_id": mid, "mode": "gwageo", "problem": PROBLEM},
      lambda j: j["ok"] and j["remaining"] == 5 and not j["resumed"])
check("메모봇 질문(배경지식)", "POST", f"/memo/sessions/{mid}/ask", {"question": "베른 협약이 뭐야?"},
      lambda j: j["type"] in {"answer", "refuse", "not_found"} and j["text"] and j["remaining"] == 4)
check("메모봇 질문(거절돼야 함)", "POST", f"/memo/sessions/{mid}/ask", {"question": "서론을 어떻게 시작하면 좋을까?"},
      lambda j: j["type"] == "refuse" and j["remaining"] == 3)
check("메모봇 메모 목록", "GET", f"/memo/sessions/{mid}/memos", None, lambda j: j["exists"] and j["remaining"] == 3)
check("메모봇 같은 세션 두 번 시작해도 횟수 유지", "POST", "/memo/sessions",
      {"session_id": mid, "mode": "gwageo", "problem": PROBLEM}, lambda j: j["ok"] and j["remaining"] == 3 and j["resumed"])
check("메모봇 다시 시작 뒤에도 메모 그대로", "GET", f"/memo/sessions/{mid}/memos", None,
      lambda j: j["exists"] and j["remaining"] == 3 and len(j["memos"]) == 1)
check("메모봇 제출(메모 삭제)", "POST", f"/memo/sessions/{mid}/submit", None, lambda j: j["ok"] and j["deleted"])
check("메모봇 제출 뒤 메모 없음", "GET", f"/memo/sessions/{mid}/memos", None, lambda j: not j["exists"] and j["memos"] == [])
check("메모봇 제출 뒤에는 새로 시작(5번)", "POST", "/memo/sessions",
      {"session_id": mid, "mode": "gwageo", "problem": PROBLEM}, lambda j: j["ok"] and j["remaining"] == 5 and not j["resumed"])
call("POST", f"/memo/sessions/{mid}/submit")
auto = f"auto_{sid}"
check("메모봇 세션 없이 질문(서당 자동 시작)", "POST", f"/memo/sessions/{auto}/ask", {"question": "정약용은 누구야?"},
      lambda j: j["text"] and j["remaining"] is None)
call("POST", f"/memo/sessions/{auto}/submit")

# 4) OCR — 답안 사진(data:URL 앞부분 붙여서) + 논제 직접 입력
img = Path(a.image)
b64 = "data:image/jpeg;base64," + base64.b64encode(img.read_bytes()).decode()
check(f"OCR({img.name})", "POST", "/ocr", {"image_b64": b64, "topic_text": PROBLEM},
      lambda j: j["status"] == "ok" and len(j["text"]) > 50 and j["topic"]["source"] == "typed",
      show=lambda j: {**j, "ocr": {**j["ocr"], "answer": {**j["ocr"]["answer"], "lines": f"{len(j['ocr']['answer']['lines'])}줄"}}})
check("OCR 잘못된 base64 → 400", "POST", "/ocr", {"image_b64": "%%%"}, lambda j: j["detail"], expect=400)

print("\n================ 요약")
for name, passed, sec in results:
    print(f"{'통과' if passed else '실패'}  {sec:7.2f}초  {name}")
bad = [r for r in results if not r[1]]
print(f"\n{len(results) - len(bad)}/{len(results)} 통과")
sys.exit(1 if bad else 0)
