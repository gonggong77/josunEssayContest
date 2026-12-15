"""훈장님 API에 요청 몇 개를 보내 판·상태를 본다 (주제 20의 make 요청을 우리 앱에 맞춤). 돈 드는 호출(평가·Claude)은 보내지 않는다.

  python 도구/요청.py --포트 8000          # 서비스
  python 도구/요청.py --포트 18000         # 그림자
"""
import argparse
import json
import sys
import time
import urllib.error
import urllib.request


def 부름(주소, 방법="GET", 몸=None):
    data = json.dumps(몸).encode() if 몸 is not None else None
    req = urllib.request.Request(주소, data=data, method=방법, headers={"Content-Type": "application/json"})
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status, json.loads(r.read() or b"null"), (time.time() - t0) * 1000
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"null"), (time.time() - t0) * 1000
    except Exception as e:  # 연결 실패
        print(f"멈춤: {주소}에 닿지 않습니다({type(e).__name__}). make 서버상태 로 서비스가 떠 있는지 보세요.")
        sys.exit(1)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--주소", default="210.94.172.166")
    ap.add_argument("--포트", default="8000")
    a = ap.parse_args()
    base = f"http://{a.주소}:{a.포트}"
    s, v, ms = 부름(base + "/version")
    r = v.get("registry") or {}
    print(f"GET  /version   {s}  {ms:5.0f}ms")
    print(f"     판 {v.get('hunjang_version')} | 레지스트리 {r.get('name')}@{r.get('alias')} 버전 {r.get('version')} (실행 {str(r.get('run_id'))[:8]})")
    print(f"     모델 {v.get('model')} ({v.get('llm_backend')}) | 프롬프트 {v.get('prompt_version')} | 이미지 {v.get('image_tag') or '(없음: nohup)'} | 커밋 {v.get('git_sha') or '-'}")
    s, h, ms = 부름(base + "/health")
    print(f"GET  /health    {s}  {ms:5.0f}ms  {h}")
    # 형식 검사: 필수 칸(text) 빠진 제출 → 422 여야 한다(주제 20)
    s, e, ms = 부름(base + "/submissions", "POST", {"student_id": "stu_req_check", "topic": {"text": "형식 검사"}})
    빠짐 = [".".join(map(str, d.get("loc", [])[1:])) for d in (e or {}).get("detail", [])] if isinstance(e, dict) else []
    print(f"POST /submissions (text 빠짐)  {s}  {'← 422면 된 것' if s == 422 else '← 422가 아님!'}  빠진 칸: {빠짐}")
    s, m, ms = 부름(base + "/metrics")
    print(f"GET  /metrics   {s}  요청 {m.get('requests')} · 대화 {m.get('turns')}턴 · p50 {m.get('turn_latency_p50_ms')}ms · p95 {m.get('turn_latency_p95_ms')}ms")
