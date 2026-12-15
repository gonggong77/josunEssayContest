# 훈장님 API(8000) — 평가기(eval_llm/direct545)를 같은 이미지에서 다른 프로세스로 부른다.
# 판(레지스트리 hunjang@champion의 params+프롬프트+판정보.json)은 make 빌드가 레지스트리에서 받아 빌드 자리의 판/champion에 두고,
# 여기서 이미지에 굽는다 → 롤백(이전 이미지 태그)하면 판까지 되돌아간다.
# 키(.env)·이력 DB(data/)·사전 캐시는 이미지에 넣지 않고 Compose가 서버 파일을 붙인다.
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
COPY docker/hunjang-api/requirements.txt /tmp/requirements.txt
RUN pip install -r /tmp/requirements.txt

WORKDIR /app
COPY tools/*.py /app/tools/
COPY eval_llm/direct545 /app/eval_llm/direct545
COPY hyeonkyeong/평가JSON예시.json /app/hyeonkyeong/
COPY hyeonkyeong/hunjang /app/hyeonkyeong/hunjang
COPY 판/champion /app/판/champion
RUN test -f /app/판/champion/params.yaml -a -f /app/판/champion/판정보.json \
 || (echo "판(champion)이 없습니다. make 빌드가 레지스트리에서 받아 넣어야 합니다." && exit 1)

ARG IMAGE_TAG=dev
ARG GIT_SHA=unknown
ENV IMAGE_TAG=${IMAGE_TAG} GIT_SHA=${GIT_SHA} HOME=/tmp \
    HUNJANG_PARAMS=/app/판/champion/params.yaml HUNJANG_OVERRIDES=serving_4090.yaml HUNJANG_EVALUATOR=llm \
    EVAL_LLM_URL=http://127.0.0.1:8002/v1 PORT=8000
WORKDIR /app/hyeonkyeong/hunjang
CMD ["sh", "-c", "exec python -m uvicorn api.app:app --host 0.0.0.0 --port ${PORT}"]
