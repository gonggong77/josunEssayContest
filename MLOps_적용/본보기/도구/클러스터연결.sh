#!/usr/bin/env bash
# 이미지 저장소(kind-registry) 컨테이너가 클러스터 네트워크(kind)에 이어져 있는지 보고, 풀려 있으면 다시 잇는다(다섯째 날 오후, 예측 API 배포).
#   노드는 이미지를 kind-registry 라는 이름으로 받는다. make 클러스터 가 처음에 이어 두지만, 공용 스택을 내렸다 켜면 컨테이너가 새로 생겨 연결이 풀린다.
#   실험 기록 서버(mlflow)와 저장소(storage)는 잇지 않는다: 이으면 localhost:5000 이 브라우저에서 열리지 않는다(2026-11-14 검증 PC. IPv6 쪽으로 들어온 연결을 받지 못함).
#   파드는 그 둘을 이 PC의 주소로 부른다(k8s/qa/bike-api.yaml 의 hostAliases. 주소는 make 빌드 가 채운다).
# 여러 번 실행해도 된다. 이미 이어져 있으면 아무것도 하지 않는다.
# make 시작(공용 스택을 켤 때), make 빌드, 다섯째 날 준비 스크립트가 부른다.
#   bash 도구/클러스터연결.sh            잇고, 한 줄로 알린다
#   bash 도구/클러스터연결.sh --조용히    새로 이은 것과 문제만 알린다. 늘 종료 코드 0(make 빌드 가 부른다)
#   bash 도구/클러스터연결.sh --확인      잇지 않고 상태만 본다(이어져 있으면 종료 코드 0)
set -uo pipefail
MODE="${1:-}"
NET=kind
TARGETS="kind-registry"

say() { [ "$MODE" = "--조용히" ] || echo "$1"; }
finish() { if [ "$MODE" = "--조용히" ]; then exit 0; else exit "$1"; fi; }

if ! docker network inspect "$NET" >/dev/null 2>&1; then
    say "클러스터 네트워크($NET)가 없습니다. make 클러스터 를 먼저 칩니다."
    finish 2
fi
rc=0
for c in $TARGETS; do
    if ! docker inspect "$c" >/dev/null 2>&1; then
        echo "$c 컨테이너가 없습니다. make 시작 스택=공용 을 먼저 칩니다."
        rc=2
    elif [ "$(docker inspect -f '{{json .NetworkSettings.Networks.kind}}' "$c")" != "null" ]; then
        say "$c: 클러스터 네트워크($NET)에 이미 이어져 있습니다."
    elif [ "$MODE" = "--확인" ]; then
        echo "$c: 클러스터 네트워크($NET)에 이어져 있지 않습니다."
        rc=1
    elif docker network connect "$NET" "$c"; then
        echo "$c: 클러스터 네트워크($NET)에 이었습니다."
    else
        echo "$c: 클러스터 네트워크($NET)에 잇지 못했습니다."
        rc=2
    fi
done
finish "$rc"
