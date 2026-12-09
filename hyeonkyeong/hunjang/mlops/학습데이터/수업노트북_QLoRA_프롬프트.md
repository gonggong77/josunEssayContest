# 수업 노트북 Claude Code에게 줄 프롬프트 (훈장님 QLoRA, RTX 4060 8GB)

아래 '---' 사이를 그대로 붙여 넣는다.

---
훈장님 에이전트의 도구 호출 LoRA를 이 노트북(RTX 4060 8GB)에서 4bit QLoRA로 학습하고 골든셋으로 확인해 줘. 한국어로 보고해 줘.
한 단계씩 진행하고, 각 단계를 실행하기 전에 무엇을 할지 설명하고 내 확인을 받아 줘.

배경
- 실모델(A.X 4.0 Light, Ollama 4bit)은 학생이 "네"라고 대답한 뒤 첫 수업 도구(call_expression_teacher, teach_content 등)를 스스로 부르지 못하고, 말투 점수도 기준에 못 미친다.
- 그래서 도구 호출 데이터로 LoRA를 붙인다.
- 기반 모델 `skt/A.X-4.0-Light`, 4bit nf4로 올림, rank 16 / alpha 32 / 2 epoch.
- 기록은 이 노트북 MLflow(`http://localhost:5000`), 실험 이름 `hunjang-훈장님`.

순서
1. 저장소 루트에서 `git fetch origin hunjang` → `git checkout hunjang` → `git pull`.
2. MLflow가 5000번에 떠 있는지 확인하고, `nvidia-smi`로 GPU와 남은 메모리를 확인한다.
3. `hyeonkyeong/hunjang`에서 가상환경을 만들고
   - `pip install -r requirements.txt -r requirements-train.txt`
   - `export MLFLOW_TRACKING_URI=http://localhost:5000` (PowerShell이면 `$env:MLFLOW_TRACKING_URI="http://localhost:5000"`)
4. `mlops/학습데이터/hunjang_tools_v1.zip`을 `data/sft/`에 풀고 sha256을 확인한다(앞 12자리 `8aafbd785a5a`, 다르면 멈추고 보고).
5. 시험 학습:
   `python mlops/train_lora.py --qlora --max_len 3072 --grad_accum 16 --max_steps 20 --out out/hunjang-qlora-test`
   - 처음에 찍히는 '학습 예시 N개 (… 뺀 것 M개)'를 보고한다.
   - 뺀 것이 절반을 넘으면 `--max_len 4096`으로 시험해 본다.
   - 메모리 부족(OOM)이면 `--max_len 2560`, 그래도 안 되면 `--rank 8`.
   - 걸음당 시간과 본 학습 전체 예상 시간을 보고한다.
   - 에러가 나면 고치기 전에 에러 전문과 원인 추정을 먼저 보고한다.
6. 본 학습: 5에서 정한 옵션으로 `--out out/hunjang-qlora-v1`. MLflow run id, train/eval loss, 걸린 시간을 보고한다.
7. 실모델 점검(Ollama):
   - llama.cpp의 `convert_lora_to_gguf.py`로 어댑터를 GGUF로 바꾼다(`--base`는 HF 캐시의 `skt/A.X-4.0-Light` 폴더).
   - Modelfile: `FROM cookieshake/a.x-4.0-light-imatrix:q4_k_m` + `ADAPTER <gguf 어댑터>`. `hyeonkyeong/hunjang/ollama/Modelfile`이 있으면 그 TEMPLATE을 그대로 쓴다.
   - `ollama create hunjang-lora -f <Modelfile>`
   - `params.yaml`의 `모델.ollama.model`을 `hunjang-lora`로 바꾼다(이 노트북에서만, 커밋하지 않음).
   - `python mlops/eval_golden.py --backend ollama --adapter <run id> --이름표 qlora-v1 --ids G20,G01,G06`
   - 괜찮으면 24건 전체를 돌려 체크 6종 통과율과 말투 점수를 표로 보고한다.
   - 막히면 멈추고 보고한다.

지킬 것
- git commit / push 하지 않는다.
- `data/`, `out/`은 저장소에 넣지 않는다.
- `.py` 파일을 고쳐야 하면 고치기 전에 묻는다.
- 다른 팀원 폴더는 건드리지 않는다.
- `register.py`로 승인 등록은 내가 승인한 뒤에만 한다.
- 결과는 `hyeonkyeong/hunjang/data/평가/QLoRA_학습_보고_<날짜>.md`에 정리한다.
---
