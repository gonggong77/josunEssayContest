# 사진 → 텍스트 OCR (빈 종이 손글씨 답안 + 인쇄 논제)

서당 "밖에서 쓴 글" 경로: 논제·답안 사진 → OCR → 확인·수정 화면 → 평가 LLM. 원고지 규칙 검사는 이 경로에서 하지 않음.
기존 원고지 칸 분류기는 `../wongoji_cell/`에 보관(원고지 스승용).

**기능 코드: `ocr_service.py`** (A.X 4.0 VL Light nf4, 서버 `.venv_tf4`) — 사용법·결과·남은 작업은 `PLAN.md`.

## 1단계: 공개 모델 후보 비교 (2026-12-09)
서버 166 `~/josun/ocr/page`에서 실행. 로컬과 같은 코드.

| 파일 | 하는 일 |
|---|---|
| `bench.py` | 후보 모델 비교: CER(줄바꿈·띄어쓰기 포함 / 공백 제외), 속도, GPU 최대 메모리, bf16 vs 4비트(nf4) |
| `typo_check.py` | T5에서 일부러 틀린 맞춤법을 그대로 옮겼는지/몰래 고쳤는지 셈 |
| `run_all.sh`, `run_rest.sh`, `run_prompt.sh` | (서버) 실행 묶음: 1차 비교 / T5·T3 / 프롬프트 비교 |
| `analyze.py`, `compare.py` | 결과 표(`results/report.md`), 설정끼리 비교 |
| `data/make_t3.py` | T3: 빈 A4 실제 사진 5장 + 사용자 정답(틀린 맞춤법 포함) |
| `data/make_aihub_sets.py` | AI Hub 문장 손글씨(02 zip, 38명)에서 T1 300줄, T2용 50쪽 줄 묶음 추출 |
| `data/synth_page.py` | T2(손글씨 줄 쌓기 → 사진 효과), T4(인쇄 논제 → 사진 효과) 합성 |
| `data/make_t3w.py` | T3': 원고지 실제 사진 12장 + 검수 라벨 → 줄글 정답 |
| `data/make_t5.py` | T5: 맞춤법 오류 5개씩 넣은 인쇄 글 20쪽 |

시험셋(시험 전용, 학습 금지): T1 손글씨 한 줄 300 · T2 손글씨 한 쪽 합성 50 · T3' 원고지 실제 사진 12 · T4 인쇄 논제 합성 30 · T5 일부러 틀린 인쇄 20 · (예정) T3 빈 종이 실제 사진 5장.

### 후보
- `axvl` skt/A.X-4.0-VL-Light — 원격 코드가 transformers 5.x와 안 맞아 `.venv_tf4`(4.53.3 + flash-attn 2.7.4, 공용 환경은 그대로) 사용.
  저장소 이름의 '.' 때문에 `models/ax4vl_light` 링크로 불러옴. generation_config가 use_cache=False라 생성 시 켬(13배 빨라짐, 결과 같음).
  주의: 모델 카드의 K-Handwriting 벤치가 AI Hub 제공 → T1·T2와 같은 출처일 수 있음(학습 데이터 오염 가능). T3'·T3로 판단할 것.
- `qwen3vl8` Qwen/Qwen3-VL-8B-Instruct — 공용 llm-torch(transformers 5.20).
- `varco` NCSOFT/VARCO-VISION-2.0-1.7B-OCR — 프롬프트 `<ocr>`, 단어별 bbox 출력을 줄로 다시 묶음. 카드 권장대로 긴 변 2304로 키움.
- `easyocr` 기준선.
- 공통: 이미지 긴 변 2048(VARCO 2304), 탐욕 생성, 배치 1. 4비트 = bitsandbytes nf4 + 이중 양자화, 비전 인코더·프로젝터·lm_head는 bf16.
