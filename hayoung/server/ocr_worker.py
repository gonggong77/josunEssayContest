"""OCR 작업 프로세스: app.py가 OCR 엔진에 맞는 파이썬으로 띄운다. 엔진은 환경 변수 OCR_ENGINE으로 고른다.
  kohand(기본): kohand_ocr.py KoHandOCR — server/.venv_ocr(paddlepaddle-gpu + paddleocr)
  axvl        : ocr/page/ocr_service.py PhotoOCR(quant="nf4") — ocr/page/.venv_tf4(A.X VL 원격 코드가 transformers 4.53에서만 돎)

주고받기(표준 입출력, JSON 한 줄씩)
  시작: 모델을 올린 뒤 {"ready": true, "engine": .., "quant": .., "load_sec": .., "gpu_gib": ..} 한 줄
  요청: {"answer": 답안 사진 경로, "topic": 논제 사진 경로 또는 null, "topic_text": 문자열 또는 null, "answer_id": 선택}
  응답: build_result(...) JSON 한 줄 (두 엔진 모두 같은 모양, 처리 중 예외는 {"worker_error": "..."})
ocr_service.py는 그대로 불러 쓰기만 한다.
"""
import json, os, sys, traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
OCR_DIR = HERE.parent / "ocr" / "page"
ENGINE = os.environ.get("OCR_ENGINE", "kohand").strip().lower()
sys.path.insert(0, str(OCR_DIR if ENGINE == "axvl" else HERE))

# 모델·라이브러리가 표준 출력에 찍는 글이 응답 줄에 섞이지 않게: 응답 전용 통로를 따로 두고, 표준 출력은 오류 출력으로 돌린다.
_out = os.fdopen(os.dup(1), "w", encoding="utf-8", buffering=1)
os.dup2(2, 1)
sys.stdout = sys.stderr


def send(obj):
    _out.write(json.dumps(obj, ensure_ascii=False) + "\n")
    _out.flush()


def main():
    try:
        if ENGINE == "axvl":
            import torch
            from ocr_service import PhotoOCR, build_result
            ocr = PhotoOCR(quant="nf4")
            gpu = round(torch.cuda.memory_allocated() / 2**30, 2)
        elif ENGINE == "kohand":
            from kohand_ocr import KoHandOCR, build_result, gpu_gib
            ocr = KoHandOCR()
            gpu = gpu_gib()
        else:
            raise ValueError(f"OCR_ENGINE은 kohand 또는 axvl이어야 함: {ENGINE!r}")
    except Exception as e:
        traceback.print_exc()
        send({"ready": False, "error": f"{type(e).__name__}: {e}"})
        return
    send({"ready": True, "engine": ENGINE, "quant": ocr.quant, "load_sec": ocr.load_sec, "gpu_gib": gpu})
    for line in sys.stdin:
        if not line.strip():
            continue
        try:
            req = json.loads(line)
            topic = ocr.read_topic(req["topic"]) if req.get("topic") else None
            answer = ocr.read_answer(req["answer"])
            send(build_result(answer, topic=topic, topic_text=req.get("topic_text"), answer_id=req.get("answer_id")))
        except Exception as e:
            traceback.print_exc()
            send({"worker_error": f"{type(e).__name__}: {e}"})


if __name__ == "__main__":
    main()
