"""앱 화면(Vite 빌드 결과)을 내보내는 작은 정적 서버. 표준 라이브러리만.

- 없는 경로는 index.html로(화면 안 길찾기 react-router가 새로고침에도 살게)
- /health 는 200(배포 도구가 기다릴 때 씀)
- assets/ 아래(파일 이름에 해시가 붙음)는 오래 캐시, index.html은 캐시 안 함(새 판이 바로 보이게)
"""
import os
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.environ.get("WEB_ROOT", "/srv/web")


class 처리(SimpleHTTPRequestHandler):
    def do_GET(self):
        길 = self.path.split("?", 1)[0]
        if 길 == "/health":
            body = b'{"ok": true}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if not os.path.isfile(os.path.join(ROOT, 길.lstrip("/"))):
            self.path = "/index.html"
        super().do_GET()

    def end_headers(self):
        self.send_header("Cache-Control", "public, max-age=31536000, immutable" if self.path.startswith("/assets/") else "no-cache")
        super().end_headers()

    def log_message(self, fmt, *args):   # 접속 줄은 남기되 학생 IP는 남기지 않는다
        print(f"{self.log_date_time_string()} {fmt % args}", flush=True)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8080"))
    print(f"앱 화면 {ROOT} → :{port}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", port), partial(처리, directory=ROOT)).serve_forever()
