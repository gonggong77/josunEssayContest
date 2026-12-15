# 매뉴얼 안내 데스크(llm-api) 이미지: mlops-base + chroma 클라이언트
ARG BASE_IMAGE=localhost:5005/mlops-base:2026.10
FROM ${BASE_IMAGE}
RUN pip install "chromadb==1.5.*"
WORKDIR /작업
COPY llm/app.py /작업/llm/app.py
EXPOSE 8001
CMD ["uvicorn", "llm.app:app", "--host", "0.0.0.0", "--port", "8001"]
