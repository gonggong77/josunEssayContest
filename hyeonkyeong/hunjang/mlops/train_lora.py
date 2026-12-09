"""훈장님 LoRA 학습(4090 24GB 서버에서). 도구 호출 데이터(make_sft_data.py)로 A.X 4.0 Light에 LoRA를 붙인다.

학습 기록은 수업 노트북 MLflow에 실시간으로 남긴다(노트북에서 4090으로 접속할 때 역방향 터널):
    노트북$ ssh -R 5000:localhost:5000 <4090 서버>
    4090$   export MLFLOW_TRACKING_URI=http://localhost:5000
    4090$   pip install -r requirements-train.txt
    4090$   python mlops/train_lora.py --data data/sft/hunjang_tools_v2.jsonl --out out/hunjang-lora-v1
수업 노트북(RTX 4060 8GB) 같은 작은 GPU에서는 4bit QLoRA로:
    python mlops/train_lora.py --qlora --max_len 3072 --grad_accum 16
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
    ap.add_argument("--data", default="data/sft/hunjang_tools_v2.jsonl")
    ap.add_argument("--out", default="out/hunjang-lora-v1")
    ap.add_argument("--epochs", type=float, default=2)
    ap.add_argument("--lr", type=float, default=1e-4)
    ap.add_argument("--rank", type=int, default=16)
    ap.add_argument("--alpha", type=int, default=32)
    ap.add_argument("--max_len", type=int, default=4096)
    ap.add_argument("--batch", type=int, default=1)
    ap.add_argument("--grad_accum", type=int, default=8)
    ap.add_argument("--qlora", action="store_true", help="4bit로 올려 12GB 이하 GPU에서 학습(3060·4060용)")
    ap.add_argument("--max_steps", type=int, default=-1, help="처음 확인용으로 20 정도")
    ap.add_argument("--val_ratio", type=float, default=0.05)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--실험", default=os.environ.get("MLFLOW_EXPERIMENT_NAME", "hunjang-훈장님"))
    a = ap.parse_args()

    import torch
    from datasets import Dataset
    from peft import LoraConfig
    from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig
    from trl import SFTConfig, SFTTrainer
    import mlflow

    data_sha = hashlib.sha256(Path(a.data).read_bytes()).hexdigest()[:12]
    os.environ.setdefault("MLFLOW_EXPERIMENT_NAME", a.실험)
    mlflow.set_experiment(a.실험)

    # 대화를 미리 글자로 펼친다(datasets가 도구 인자 dict를 한 꼴로 합치며 빈 키를 끼워 넣지 않게).
    # max_len보다 긴 예시는 자르면 정답(마지막 훈장님 말)이 잘려 나가므로 아예 뺀다.
    tok = AutoTokenizer.from_pretrained(a.base)
    rows, dropped = [], 0
    for line in open(a.data, encoding="utf-8"):
        ex = json.loads(line)
        text = tok.apply_chat_template(ex["messages"], tools=ex["tools"], tokenize=False)
        if len(tok(text)["input_ids"]) > a.max_len:
            dropped += 1
            continue
        rows.append({"text": text})
    print(f"학습 예시 {len(rows)}개 (max_len {a.max_len} 넘어 뺀 것 {dropped}개)")
    ds = Dataset.from_list(rows).train_test_split(test_size=a.val_ratio, seed=a.seed)

    quant = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_compute_dtype=torch.bfloat16,
                               bnb_4bit_use_double_quant=True) if a.qlora else None
    model = AutoModelForCausalLM.from_pretrained(a.base, torch_dtype=torch.bfloat16, device_map="auto", quantization_config=quant)
    peft_cfg = LoraConfig(r=a.rank, lora_alpha=a.alpha, lora_dropout=0.05, task_type="CAUSAL_LM",
                          target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"])
    cfg = SFTConfig(output_dir=a.out, num_train_epochs=a.epochs, learning_rate=a.lr, per_device_train_batch_size=a.batch,
                    gradient_accumulation_steps=a.grad_accum, max_length=a.max_len, bf16=True, gradient_checkpointing=True,
                    logging_steps=5, eval_strategy="steps", eval_steps=50, save_strategy="epoch", max_steps=a.max_steps,
                    lr_scheduler_type="cosine", warmup_ratio=0.03, report_to=["mlflow"], run_name=f"{'QLoRA' if a.qlora else 'LoRA'} r{a.rank} {data_sha}",
                    optim="paged_adamw_8bit" if a.qlora else "adamw_torch", seed=a.seed)
    trainer = SFTTrainer(model=model, args=cfg, train_dataset=ds["train"], eval_dataset=ds["test"],
                         processing_class=tok, peft_config=peft_cfg)
    trainer.train()
    trainer.save_model(a.out)
    tok.save_pretrained(a.out)
    run = mlflow.active_run() or mlflow.last_active_run()
    with mlflow.start_run(run_id=run.info.run_id):
        mlflow.log_params({"base_model": a.base, "train_data": a.data, "train_data_sha": data_sha, "lora_rank": a.rank,
                           "lora_alpha": a.alpha, "n_train": len(ds["train"]), "n_val": len(ds["test"]),
                           "qlora": a.qlora, "max_len": a.max_len, "n_dropped": dropped})
        mlflow.set_tags({"종류": "LoRA학습", "역할": "훈장님"})
        (Path(a.out) / "학습정보.json").write_text(json.dumps({"run_id": run.info.run_id, "train_data_sha": data_sha, "base": a.base},
                                                          ensure_ascii=False, indent=1), encoding="utf-8")
        mlflow.log_artifact(str(Path(a.out) / "학습정보.json"))
    print(f"어댑터 저장: {a.out}  (MLflow 실행 {run.info.run_id[:8]}, 데이터 sha {data_sha})")


if __name__ == "__main__":
    main()
