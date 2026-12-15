"""4090(ws6)에 앱 서비스를 컨테이너로 올리고 바꾸고 되돌린다 — 수업 킷 도구/배포.py를 우리 앱(Compose, 서버 한 대)에 맞춰 고쳐 씀.

  python 도구/배포.py 빌드                 # 지금 커밋 + 레지스트리 hunjang@champion 판 → 서버에 보내 이미지 두 개(훈장님·AI 서버) 빌드
  python 도구/배포.py 그림자               # 새 훈장님 이미지를 18000에 따로 띄움(예전 vLLM 8002를 같이 씀, 이력 DB는 복사본)
  python 도구/배포.py 그림자내리기
  python 도구/배포.py 배포 [--서비스 hunjang ai-server vllm]   # 8000/8001/8002를 이 태그로
  python 도구/배포.py 롤백                 # 배포기록에서 바로 앞 태그로(판까지 되돌아감)
  python 도구/배포.py 기록                 # 배포기록 표

태그 = p<판 레지스트리 버전>-<git 짧은 커밋>  (예: p3-9e9832c). 같은 커밋·같은 판이면 같은 태그 → 여러 번 쳐도 같다.
서버 자리: ~/josun_deploy/src/<태그>/ (코드), ~/josun_deploy/data/ (이력 DB), ~/josun_deploy/배포기록.tsv
"""
import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
판 = ROOT / "hyeonkyeong" / "hunjang" / "data" / "판" / "champion"
서버 = "ws6"
자리 = "josun_deploy"            # 서버 홈 아래
설계도 = "compose/서비스.yml"


def 멈춤(말):
    print(f"\n멈춤: {말}", file=sys.stderr)
    sys.exit(1)


def 돌림(cmd, **kw):
    r = subprocess.run(cmd, text=True, capture_output=True, errors="replace", **kw)   # cmd.exe는 CP949로 말한다
    if r.returncode:
        멈춤(f"{' '.join(cmd[:3])} … 실패\n{(r.stderr or r.stdout).strip()[-1500:]}")
    return r.stdout.strip()


def ssh(스크립트, 보이기=False):
    """서버에서 bash 스크립트를 돌린다. 보이기=True면 출력을 그대로 흘려 보낸다(빌드처럼 긴 일)."""
    cmd = ["ssh", 서버, "bash -s"]
    if 보이기:
        r = subprocess.run(cmd, input=스크립트, text=True)
        if r.returncode:
            멈춤("서버 명령이 실패했습니다(위 출력의 마지막 줄을 보세요).")
        return ""
    return 돌림(cmd, input=스크립트)


def 판정보():
    f = 판 / "판정보.json"
    if not f.exists():
        멈춤(f"판(champion)이 없습니다: {f.relative_to(ROOT)}\n  make 판받기 로 레지스트리에서 먼저 받으세요.")
    return json.loads(f.read_text(encoding="utf-8"))


def 지금태그():
    if 돌림(["git", "-C", str(ROOT), "status", "--porcelain", "--untracked-files=no"]):
        멈춤("커밋하지 않은 변경이 있습니다. 이미지는 커밋으로만 만듭니다(계보 번호가 맞도록). git commit 뒤 다시 치세요.")
    sha = 돌림(["git", "-C", str(ROOT), "rev-parse", "--short=7", "HEAD"])
    return f"p{판정보()['version']}-{sha}", sha


def 환경(태그, sha, **더):
    return " ".join([f"TAG={태그}", f"GIT_SHA={sha}"] + [f"{k}={v}" for k, v in 더.items()])


노드모듈 = os.environ.get("JOSUN_NODE_MODULES", r"C:\josunEssayContest\app\node_modules")   # Windows node로 빌드(이미 받아 둔 것)


def 화면만들기(sha):
    """같은 커밋의 app/을 임시 폴더에 꺼내 Windows node로 vite 빌드한다. 원래 app/ 폴더는 건드리지 않는다. 돌려줌: dist 경로(WSL)."""
    out = Path(f"/mnt/c/Users/{os.environ.get('JOSUN_WIN_USER', 'user')}/AppData/Local/Temp/josun_app_{sha}")
    돌림(["rm", "-rf", str(out)])
    out.mkdir(parents=True)
    arc = subprocess.Popen(["git", "-C", str(ROOT), "archive", "HEAD", "app"], stdout=subprocess.PIPE)
    돌림(["tar", "xf", "-", "-C", str(out)], stdin=arc.stdout)
    arc.wait()
    win = 돌림(["wslpath", "-w", str(out / "app")])
    # cmd.exe에 따옴표를 인자로 넘기면 WSL을 거치며 깨진다 → bat 파일로 넘긴다
    bat = out / "화면빌드.bat"
    bat.write_text(f'@echo off\r\nmklink /J "{win}\\node_modules" "{노드모듈}" >nul || exit /b 1\r\n'
                   f'cd /d "{win}" || exit /b 1\r\nnpm run build || exit /b 1\r\n', encoding="cp949")
    돌림(["cmd.exe", "/c", 돌림(["wslpath", "-w", str(bat)])], cwd="/mnt/c")
    dist = out / "app" / "dist"
    if not (dist / "index.html").exists():
        멈춤(f"화면 빌드 결과가 없습니다: {dist}")
    print(f"화면 빌드: {dist} ({sum(f.stat().st_size for f in dist.rglob('*') if f.is_file()) / 1e6:.1f} MB)")
    return dist


def 빌드(a):
    태그, sha = 지금태그()
    info = 판정보()
    print(f"태그 {태그}  (판 hunjang@{info['alias']} 버전 {info['version']}, 실행 {info['run_id'][:8]}, 커밋 {sha})")
    src = f"~/{자리}/src/{태그}"
    ssh(f"mkdir -p {src}/판 ~/{자리}/data ~/{자리}/logs")
    # 1) 코드: 커밋 그대로(git archive) 2) 판: 레지스트리에서 받은 것
    arc = subprocess.Popen(["git", "-C", str(ROOT), "archive", "HEAD"], stdout=subprocess.PIPE)
    돌림(["ssh", 서버, f"tar xf - -C {src}"], stdin=arc.stdout)
    arc.wait()
    tar = subprocess.Popen(["tar", "cf", "-", "-C", str(판.parent), "champion"], stdout=subprocess.PIPE)
    돌림(["ssh", 서버, f"rm -rf {src}/판/champion && tar xf - -C {src}/판"], stdin=tar.stdout)
    tar.wait()
    # 3) 앱 화면: 같은 커밋의 app/을 빌드한 결과(Git에는 없음)
    dist = 화면만들기(sha)
    tar = subprocess.Popen(["tar", "cf", "-", "-C", str(dist), "."], stdout=subprocess.PIPE)
    돌림(["ssh", 서버, f"rm -rf {src}/web_dist && mkdir -p {src}/web_dist && tar xf - -C {src}/web_dist"], stdin=tar.stdout)
    tar.wait()
    print("서버에 코드·판·화면을 보냈습니다. 이미지를 빌드합니다(처음엔 패키지를 받느라 10분 넘게 걸립니다).")
    ssh(f"cd {src} && {환경(태그, sha)} docker compose -p josun -f {설계도} build ai-server hunjang web 2>&1 | tail -n 25", 보이기=True)
    print(ssh(f"docker image ls --format '{{{{.Repository}}}}:{{{{.Tag}}}}  {{{{.Size}}}}' | grep ':{태그}'"))
    print(f"\n빌드 끝: {태그}\n  다음: make 그림자   (18000에서 먼저 시험)")


def 고른태그(a):
    """--태그를 주면 이미 빌드한 그 판, 없으면 지금 커밋의 태그."""
    return (a.태그, a.태그.rsplit("-", 1)[-1]) if a.태그 else 지금태그()


def 그림자(a):
    태그, sha = 고른태그(a)
    src = f"~/{자리}/src/{태그}"
    # 이력 DB는 지금 서비스 DB의 복사본(시험 제출이 진짜 이력에 섞이지 않게)
    ssh(f"""set -e
mkdir -p ~/{자리}/data_shadow
cp ~/{자리}/data/hunjang.sqlite3 ~/{자리}/data_shadow/hunjang.sqlite3
cd {src} && {환경(태그, sha, HUNJANG_PORT=18000, HUNJANG_DATA=f'/home/dgu/{자리}/data_shadow')} \
  docker compose -p josun-shadow -f {설계도} up -d --no-deps hunjang""")
    기다림(18000)
    print(f"그림자 훈장님(태그 {태그})이 18000에서 돕니다. 확인: make 요청 포트=18000")


def 그림자내리기(a):
    print(ssh(f"cd ~/{자리} && docker compose -p josun-shadow down 2>&1 | tail -3 || true"))


def 기다림(포트, 초=600):
    t0 = time.time()
    while time.time() - t0 < 초:
        r = subprocess.run(["ssh", 서버, f"curl -sf -m3 http://127.0.0.1:{포트}/health"], capture_output=True, text=True)
        if r.returncode == 0:
            print(f"  :{포트} 준비됨 ({time.time() - t0:.0f}초)")
            return
        time.sleep(5)
    멈춤(f":{포트}가 {초}초 안에 뜨지 않았습니다. ssh ws6 'docker compose -p josun logs --tail 50' 로 까닭을 보세요.")


def 올림(태그, sha, 서비스, 메모):
    src = f"~/{자리}/src/{태그}"
    ssh(f"test -d {src} || {{ echo '서버에 {태그} 코드가 없습니다. make 빌드 를 먼저.' >&2; exit 1; }}")
    print(f"올림: {' '.join(서비스)} → {태그}")
    ssh(f"cd {src} && {환경(태그, sha)} docker compose -p josun -f {설계도} up -d --no-build {' '.join(서비스)} 2>&1 | tail -n 15",
        보이기=True)
    if "vllm" in 서비스:
        기다림(8002, 900)
    for s, p in (("ai-server", 8001), ("hunjang", 8000), ("web", 8080)):
        if s in 서비스:
            기다림(p)
    판v = ssh(f"cat {src}/판/champion/판정보.json")
    v = json.loads(판v)["version"]
    줄 = "\t".join([time.strftime("%Y-%m-%d %H:%M:%S"), 태그, sha, f"hunjang@champion={v}", ",".join(서비스), 메모])
    돌림(["ssh", 서버, f"cat >> ~/{자리}/배포기록.tsv"], input=줄 + "\n")   # 표준 입력으로(탭·한글이 그대로 남게)


def 배포(a):
    # 태그를 주면 이미 빌드·그림자 시험한 그 판을 그대로 올린다(그 뒤 기록 커밋이 생겨도). 없으면 지금 커밋의 태그
    태그, sha = 고른태그(a)
    올림(태그, sha, a.서비스, a.메모 or "배포")
    print(f"\n배포 끝: {태그}\n  확인: make 요청   /   make 계보")


def 기록목록():
    out = ssh(f"cat ~/{자리}/배포기록.tsv 2>/dev/null || true")
    return [l.split("\t") for l in out.splitlines() if l.strip()]


def 롤백(a):
    줄들 = [r for r in 기록목록() if "hunjang" in r[4].split(",")]
    if len(줄들) < 2:
        멈춤("되돌릴 앞 판이 없습니다(배포기록에 훈장님 배포가 두 번 이상 있어야 합니다). make 기록 으로 보세요.")
    지금, 앞 = 줄들[-1][1], None
    for r in reversed(줄들):
        if r[1] != 지금:
            앞 = r
            break
    if not 앞:
        멈춤("배포기록에 지금과 다른 태그가 없습니다.")
    print(f"롤백: {지금} → {앞[1]} ({앞[3]})")
    # 앞 판 이미지가 있는 서비스만 되돌린다(vllm은 태그가 없어 그대로). 화면(web)은 그 판에 있었을 때만
    서비스 = [s for s in ("hunjang", "ai-server", "web") if s in 앞[4].split(",") or s in ("hunjang", "ai-server")]
    올림(앞[1], 앞[2], 서비스, f"롤백({지금}에서)")
    print("\n롤백 끝. 확인: make 요청")


def 기록(a):
    print(f"{'때':19}  {'태그':14}  {'판':22}  {'서비스':26}  메모")
    for r in 기록목록():
        print(f"{r[0]:19}  {r[1]:14}  {r[3]:22}  {r[4]:26}  {r[5] if len(r) > 5 else ''}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("일", choices=["빌드", "그림자", "그림자내리기", "배포", "롤백", "기록"])
    ap.add_argument("--서비스", nargs="+", default=["hunjang", "ai-server"])
    ap.add_argument("--메모", default="")
    ap.add_argument("--태그", default="", help="배포할 이미지 태그(예: p3-7568bbd). 없으면 지금 커밋")
    a = ap.parse_args()
    {"빌드": 빌드, "그림자": 그림자, "그림자내리기": 그림자내리기, "배포": 배포, "롤백": 롤백, "기록": 기록}[a.일](a)
