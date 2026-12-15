"""make 빌드 가 방금 만든 이미지 이름을 설계도의 image 줄에 채운다. 설계도를 손으로 고치지 않게 하려는 것이다.

  python 도구/설계도채우기.py localhost:5005/bike-api:v1-gm                      k8s/qa/bike-api.yaml 의 image 줄을 채운다
  python 도구/설계도채우기.py localhost:5005/bike-api:v1-gm k8s/qa/bike-api.yaml   설계도 파일을 직접 정한다

이미지 이름의 저장소 부분(localhost:5005/bike-api)이 같은 image 줄만 고친다. 줄 끝의 주석과 다른 줄은 그대로 둔다. 표준 라이브러리만 쓴다."""
import pathlib
import re
import subprocess
import sys


def 게이트웨이():
    """클러스터 네트워크(kind)에서 본 이 PC의 주소(IPv4). 설계도에 hostAliases 줄이 있을 때만 쓴다."""
    r = subprocess.run(["docker", "network", "inspect", "kind", "-f", "{{range .IPAM.Config}}{{.Gateway}} {{end}}"], capture_output=True, text=True)
    return next((x for x in r.stdout.split() if re.fullmatch(r"\d+\.\d+\.\d+\.\d+", x)), None)


def main():
    if len(sys.argv) < 2:
        sys.exit("이미지 이름이 필요합니다. 예: python 도구/설계도채우기.py localhost:5005/bike-api:v1-gm")
    이미지 = sys.argv[1]
    파일 = pathlib.Path(sys.argv[2] if len(sys.argv) > 2 else "k8s/qa/bike-api.yaml")
    저장소 = 이미지.rsplit(":", 1)[0]
    if not 파일.exists():
        print(f"설계도 {파일} 이(가) 없어 image 줄을 채우지 못했습니다.")
        return
    줄들 = 파일.read_text(encoding="utf-8").split("\n")
    찾음 = 바뀜 = 0
    for i, 줄 in enumerate(줄들):
        m = re.match(r"^(\s*(?:-\s*)?image:\s*)(\S+)(.*)$", 줄)
        if m and m.group(2).rsplit(":", 1)[0] == 저장소:
            찾음 += 1
            if m.group(2) != 이미지:
                줄들[i] = f"{m.group(1)}{이미지}{m.group(3)}"
                바뀜 += 1
        m = re.match(r"^(\s*-\s*\{\s*ip:\s*\")([^\"]*)(\".*host\.docker\.internal.*)$", 줄)      # 대안 설계도(hostAliases)를 쓸 때만 있는 줄
        if m:
            주소 = 게이트웨이()
            if 주소 and 주소 != m.group(2):
                줄들[i] = f"{m.group(1)}{주소}{m.group(3)}"
                바뀜 += 1
                print(f"설계도 {파일} 의 host.docker.internal 주소: {주소}")
    if not 찾음:
        print(f"설계도 {파일} 에 {저장소} 이미지를 쓰는 image 줄이 없습니다. 채우지 않았습니다.")
        return
    if 바뀜:
        파일.write_text("\n".join(줄들), encoding="utf-8")
    print(f"설계도 {파일} 의 image 줄: {이미지}" + ("" if 바뀜 else "  (이미 이 이름입니다)"))


if __name__ == "__main__":
    main()
