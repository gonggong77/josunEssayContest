# 학생 PC 기본 이미지: mlops-base
# 빌드(강사, Apple Silicon에서 학생 x86용): docker buildx build --platform linux/amd64 -t localhost:5005/mlops-base:2026.10 -f docker/base/Dockerfile docker/base
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 LANG=C.UTF-8 TZ=Asia/Seoul
RUN apt-get update && apt-get install -y --no-install-recommends git curl make nano g++ libgomp1 tini \
    && rm -rf /var/lib/apt/lists/*
COPY requirements.txt /tmp/requirements.txt
RUN pip install -r /tmp/requirements.txt
# 둘째 날 실습 8(내 이미지 만들기)의 패키지 묶음. 바탕에는 설치하지 않고 설치 파일만 둔다.
# 학생 Dockerfile의 RUN pip install이 여기서 실제로 설치해, 줄 순서에 따라 빌드 시간이 달라지는 것이 보인다(강사 Mac 0.5초 대 9초).
# 과제/demand-api/requirements.txt가 --no-index --find-links /휠 로 이 폴더만 본다(인터넷 없이). 2026-11-09 강사 결정
RUN pip download --no-deps --dest /휠 catboost==1.2.10 plotly==7.1.0 graphviz==0.21
WORKDIR /작업
ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["bash"]
