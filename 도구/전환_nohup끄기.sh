#!/usr/bin/env bash
# 한 번만 쓰는 전환 1단계(4090 서버에서 돈다): 예전 nohup 서비스 셋을 포트로 PID를 찾아 끄고, 이력 DB를 백업·복사한다.
# 노트북에서:  ssh ws6 'bash -s' < 도구/전환_nohup끄기.sh   →   그다음 make 배포 태그=… 서비스="vllm hunjang ai-server"
# 되돌리기: docker compose -p josun down 뒤 app/앱_테스트_프롬프트.md '띄우기'의 세 명령(nohup)을 차례로.
set -euo pipefail
B=~/josun_deploy/bak_$(date +%m%d_%H%M)
DB=~/josunEssayContest/hyeonkyeong/hunjang/data/hunjang.sqlite3
mkdir -p "$B" ~/josun_deploy/data

pid_of() { ss -ltnpH "sport = :$1" | grep -o 'pid=[0-9]*' | head -1 | cut -d= -f2; }
끄기() {   # $1 포트, $2 이름
  local p; p=$(pid_of "$1" || true)
  if [ -z "$p" ]; then echo "  :$1 ($2) 이미 꺼져 있음"; return; fi
  echo "  :$1 ($2) PID $p 끔"; kill "$p"
  for _ in $(seq 60); do [ -z "$(pid_of "$1" || true)" ] && return; sleep 1; done
  echo "멈춤: :$1이 60초 안에 꺼지지 않았습니다. ps -p $p 로 보세요." >&2; exit 1
}

echo "1) 훈장님(8000) 끄고 이력 DB 백업·복사"
끄기 8000 훈장님
cp -p "$DB" "$B/"
[ -f ~/josun_deploy/data/hunjang.sqlite3 ] && cp -p ~/josun_deploy/data/hunjang.sqlite3 "$B/hunjang.sqlite3.deploy_old"
cp -p "$DB" ~/josun_deploy/data/hunjang.sqlite3
echo "   백업: $B  ($(du -h "$DB" | cut -f1))"

echo "2) AI 서버(8001) 끄기 — OCR 작업 프로세스도 같이 꺼짐"
끄기 8001 AI서버
echo "3) vLLM(8002) 끄기 → GPU가 비기를 기다림"
끄기 8002 vLLM
for _ in $(seq 60); do
  used=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits)
  [ "$used" -lt 2000 ] && break; sleep 2
done
echo "   GPU 사용 ${used}MiB"
echo "끝. 이제 노트북에서 make 배포 태그=<태그> 서비스=\"vllm hunjang ai-server\""
