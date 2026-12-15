# 예측 API 이미지. 빌드: make 빌드 (= docker build -t localhost:5005/bike-api:v1-<이니셜> -f api/Dockerfile .)
ARG BASE_IMAGE=localhost:5005/mlops-base:2026.10
FROM ${BASE_IMAGE}
WORKDIR /앱
COPY src/ ./src/
COPY 스키마/ ./스키마/
COPY api/app.py ./api/app.py
ENV MLFLOW_TRACKING_URI=http://host.docker.internal:5000 \
    MLFLOW_S3_ENDPOINT_URL=http://host.docker.internal:9000 \
    AWS_ACCESS_KEY_ID=mlops AWS_SECRET_ACCESS_KEY=mlops2026 \
    APP_VERSION=v1
ARG APP_VERSION=v1
ARG BUG=
ARG CRASH_ON_START=0
ENV APP_VERSION=${APP_VERSION} BUG=${BUG} CRASH_ON_START=${CRASH_ON_START}
EXPOSE 8000
CMD ["uvicorn", "api.app:app", "--host", "0.0.0.0", "--port", "8000"]
