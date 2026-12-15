# 앱 화면(웹). 빌드 결과 web_dist/는 make 빌드가 같은 커밋의 app/에서 만들어 함께 보낸다(Git에는 없음)
FROM python:3.12-slim
ARG IMAGE_TAG=dev
ARG GIT_SHA=dev
ENV IMAGE_TAG=${IMAGE_TAG} GIT_SHA=${GIT_SHA} PORT=8080 WEB_ROOT=/srv/web PYTHONUNBUFFERED=1
COPY docker/web/serve.py /srv/serve.py
COPY web_dist/ /srv/web/
RUN printf '{"image_tag": "%s", "git_sha": "%s"}\n' "$IMAGE_TAG" "$GIT_SHA" > /srv/web/version.json
USER 1000:1000
CMD ["python", "/srv/serve.py"]
