# AI 서버(8001): 문제생성·메모봇·OCR. QG_MODE=vllm이라 언어 모델은 vLLM(8002)을 HTTP로 부르고, GPU는 OCR(KoHandOCR)만 쓴다.
# 서버 166의 꼴(~/josun/{server,question_gen,memo})을 /srv/josun 에 그대로 둔다. 패키지 판은 서버 .venv·.venv_ocr(2026-12-15)와 같게.
# 키(.env)·캐시·사용량 기록은 이미지에 넣지 않고 Compose가 서버 파일을 붙인다.
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 libgomp1 && rm -rf /var/lib/apt/lists/*

# OCR 작업 프로세스용 가상 환경(서버의 .venv_ocr와 같음). paddle이 CUDA 라이브러리를 pip로 같이 받는다.
RUN python -m venv /opt/ocr \
 && /opt/ocr/bin/pip install paddlepaddle-gpu==3.2.0 -i https://www.paddlepaddle.org.cn/packages/stable/cu126/ \
 && /opt/ocr/bin/pip install setuptools paddleocr==3.8.0 paddlex==3.8.0 huggingface_hub==2.6.0 opencv-contrib-python==4.10.0.84

# 서버 본체. torch는 맨 위에서 import만 하고(vllm 모드) 쓰지 않으므로 CPU판.
RUN pip install torch==2.6.0 --index-url https://download.pytorch.org/whl/cpu \
 && pip install transformers==5.20.2 peft==0.21.2 fastapi==0.162.5 uvicorn==0.54.0 pydantic==2.14.4 \
      anthropic==2.20.0 pillow==12.3.0 mcp==2.3.0 requests==2.34.2 numpy==2.2.6

COPY hayoung/server /srv/josun/server
COPY hayoung/question_gen /srv/josun/question_gen
COPY hayoung/memo /srv/josun/memo

ARG IMAGE_TAG=dev
ARG GIT_SHA=unknown
ENV IMAGE_TAG=${IMAGE_TAG} GIT_SHA=${GIT_SHA} HOME=/tmp HF_HOME=/srv/josun/server/.cache/hf \
    QG_MODE=vllm VLLM_URL=http://127.0.0.1:8002/v1 OCR_ENGINE=kohand OCR_PYTHON=/opt/ocr/bin/python PORT=8001 \
    KOREAN_TOOLS_DIR=/state/memo/team_tools MEMO_CLAUDE_USAGE=/state/memo/claude_usage.json \
    MEMO_WIKI_CACHE=/state/memo/wiki_cache.json MEMO_WIKI_PAGES=/state/memo/wiki_pages \
    NEWS_CACHE=/state/news/news_cache.json
WORKDIR /srv/josun/server
CMD ["python", "app.py"]
