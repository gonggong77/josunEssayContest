"""훈장님 LoRA 학습(4090 24GB 서버에서). 도구 호출 데이터(make_sft_data.py)로 A.X 4.0 Light에 LoRA를 붙인다.

학습 기록은 수업 노트북 MLflow에 실시간으로 남긴다(노트북에서 4090으로 접속할 때 역방향 터널):
    노트북$ ssh -R 5000:localhost:5000 <4090 서버>
    4090$   export MLFLOW_TRACKING_URI=http://localhost:5000
    4090$   pip install -r requirements-train.txt
    4090$   python mlops/train_lora.py --data data/sft/hunjang_tools_v1.jsonl --out out/hunjang-lora-v1
학습이 끝나면 서빙(4090, OpenAI 호환):
    4090$   vllm serve skt/A.X-4.0-Light --enable-lora --lora-modules hunjang-lora=out/hunjang-lora-v1 \\
              --enable-auto-tool-choice --tool-call-parser hermes --port 8001
    params.yaml: 모델.backend=openai, 모델.openai.model=hunjang-lora, 모델.adapter=<이 실행 id>
그다음 python mlops/eval_golden.py --backend openai --adapter <실행 id> 로 골든게이트 → register.py 로 등록.
(이 스크립트는 클라우드 컨테이너에서 GPU 없이 작성되어 아직 4090에서 돌려 보지 않았다. 처음 돌릴 때 작은 --max_steps 로 먼저 확인할 것.)
"""
import argparse
import hashlib
import json
import os
from pathlib import Path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="skt/A.X-4.0-Light")
    ap.add_argument("--data", default="data/sft/hunjang_tools_v1.jsonl")
    ap.add_argument("--out", default="out/hunjang-lora-v1")
    ap.add_argument("--epochs", type=float, default=2)
    ap.add_argument("--lr", type=float, default=1e-4)
    ap.add_argument("--rank", type=int, default=16)
    ap.add_argument("--alpha", type=int, default=32)
    ap.add_argument("--max_len", type=int, default=4096)
    ap.add_argument("--batch", type=int, default=1)
    ap.add_argument("--grad_accum", type=int, default=8)
    ap.add_argument("--max_steps", type=int, default=-1, help="처음 확인용으로 20 정도")
    ap.add_argument("--val_ratio", type=float, default=0.05)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--실험", default=os.environ.get("MLFLOW_EXPERIMENT_NAME", "hunjang-훈장님"))
    a = ap.parse_args()

    import torch
    from datasets import load_dataset
    from peft import LoraConfig
    from transformers import AutoModelForCausalLM, AutoTokenizer
    from trl import SFTConfig, SFTTrainer
    import mlflow

    data_sha = hashlib.sha256(Path(a.data).read_bytes()).hexdigest()[:12]
    os.environ.setdefault("MLFLOW_EXPERIMENT_NAME", a.실험)
    mlflow.set_experiment(a.실험)

    ds = load_dataset("json", data_files=a.data, split="train").remove_columns(["meta"])
    # 도구 결과(content) 안의 JSON 문자열과 tools 명세는 그대로 둔다. arguments 는 dict(HF tools 꼴)
    ds = ds.train_test_split(test_size=a.val_ratio, seed=a.seed)

    tok = AutoTokenizer.from_pretrained(a.base)
    model = AutoModelForCausalLM.from_pretrained(a.base, torch_dtype=torch.bfloat16, device_map="auto")
    peft_cfg = LoraConfig(r=a.rank, lora_alpha=a.alpha, lora_dropout=0.05, task_type="CAUSAL_LM",
                          target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"])
    cfg = SFTConfig(output_dir=a.out, num_train_epochs=a.epochs, learning_rate=a.lr, per_device_train_batch_size=a.batch,
                    gradient_accumulation_steps=a.grad_accum, max_length=a.max_len, bf16=True, gradient_checkpointing=True,
                    logging_steps=5, eval_strategy="steps", eval_steps=50, save_strategy="epoch", max_steps=a.max_steps,
                    lr_scheduler_type="cosine", warmup_ratio=0.03, report_to=["mlflow"], run_name=f"LoRA r{a.rank} {data_sha}",
                    seed=a.seed)
    trainer = SFTTrainer(model=model, args=cfg, train_dataset=ds["train"], eval_dataset=ds["test"],
                         processing_class=tok, peft_config=peft_cfg)
    trainer.train()
    trainer.save_model(a.out)
    tok.save_pretrained(a.out)
    run = mlflow.active_run() or mlflow.last_active_run()
    with mlflow.start_run(run_id=run.info.run_id):
        mlflow.log_params({"base_model": a.base, "train_data": a.data, "train_data_sha": data_sha, "lora_rank": a.rank,
                           "lora_alpha": a.alpha, "n_train": len(ds["train"]), "n_val": len(ds["test"])})
        mlflow.set_tags({"종류": "LoRA학습", "역할": "훈장님"})
        (Path(a.out) / "학습정보.json").write_text(json.dumps({"run_id": run.info.run_id, "train_data_sha": data_sha, "base": a.base},
                                                          ensure_ascii=False, indent=1), encoding="utf-8")
        mlflow.log_artifact(str(Path(a.out) / "학습정보.json"))
    print(f"어댑터 저장: {a.out}  (MLflow 실행 {run.info.run_id[:8]}, 데이터 sha {data_sha})")


if __name__ == "__main__":
    main()
