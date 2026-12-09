"""A.X 4.0 Light QLoRA 학습 (설정: data_finetune/학습설정_main150.md).

사용: python train_lora.py --samples DIR --split ft_split_main150.json --out runs/main150 [--max_steps N] [--smoke]
--smoke: 가장 긴 샘플로 몇 스텝만 돌려 메모리·속도만 잰다(저장 안 함).
"""
import argparse, json, os, time, glob
import torch
from torch.utils.data import Dataset
from transformers import (AutoTokenizer, AutoModelForCausalLM, BitsAndBytesConfig, Trainer,
                          TrainingArguments, EarlyStoppingCallback, TrainerCallback)
from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training

BASE = "skt/A.X-4.0-Light"
SEED = 20261216
MAX_LEN = 2048
EXCLUDE = {"3-3", "3-10"}


def load(samples_dir, split_path, tok):
    split = json.load(open(split_path, encoding="utf-8"))["split"]
    data = {"train": [], "val": []}
    for f in sorted(glob.glob(os.path.join(samples_dir, "*.jsonl"))):
        item = os.path.basename(f)[:-6]
        if item in EXCLUDE:
            continue
        lines = open(f, encoding="utf-8").read().splitlines()
        assert len(lines) == len(split[item]), (item, len(lines), len(split[item]))
        for line, side in zip(lines, split[item]):
            r = json.loads(line)
            u, a = r["messages"][0], r["messages"][1]
            assert u["role"] == "user" and a["role"] == "assistant" and len(r["messages"]) == 2
            prompt = tok.apply_chat_template([u], tokenize=False, add_generation_prompt=True)
            full = tok.apply_chat_template([u, a], tokenize=False)
            assert full.startswith(prompt), "템플릿 앞부분 불일치"
            p_ids = tok(prompt, add_special_tokens=False)["input_ids"]
            f_ids = tok(full, add_special_tokens=False)["input_ids"]
            assert f_ids[:len(p_ids)] == p_ids, "토큰 경계 불일치"
            assert len(f_ids) <= MAX_LEN, len(f_ids)
            labels = [-100] * len(p_ids) + f_ids[len(p_ids):]
            data[side].append({"input_ids": f_ids, "labels": labels, "item": item})
    return data


class DS(Dataset):
    def __init__(self, rows): self.rows = rows
    def __len__(self): return len(self.rows)
    def __getitem__(self, i): return self.rows[i]


def collate(pad_id):
    def f(batch):
        n = max(len(b["input_ids"]) for b in batch)
        ids = torch.full((len(batch), n), pad_id); lab = torch.full((len(batch), n), -100); att = torch.zeros((len(batch), n), dtype=torch.long)
        for i, b in enumerate(batch):
            L = len(b["input_ids"])
            ids[i, :L] = torch.tensor(b["input_ids"]); lab[i, :L] = torch.tensor(b["labels"]); att[i, :L] = 1
        return {"input_ids": ids, "labels": lab, "attention_mask": att}
    return f


class SuffixLossTrainer(Trainer):
    """손실이 걸리는 답 부분의 로짓만 계산한다(배치 1 전용, 메모리 절약). 손실 값은 전체 로짓으로 계산할 때와 같다."""
    def compute_loss(self, model, inputs, return_outputs=False, num_items_in_batch=None):
        ids, labels = inputs["input_ids"], inputs["labels"]
        assert ids.shape[0] == 1, "배치 1 전용"
        n = ids.shape[1]
        first = int((labels[0] != -100).nonzero()[0])  # 첫 답 토큰 위치
        keep = n - first + 1                           # 위치 first-1 ~ n-1 의 로짓
        out = model(input_ids=ids, attention_mask=inputs["attention_mask"], logits_to_keep=keep)
        logits = out.logits[0, :-1].float()            # 위치 first-1 ~ n-2 → 토큰 first ~ n-1 예측
        tgt = labels[0, first:]
        loss_sum = torch.nn.functional.cross_entropy(logits, tgt, ignore_index=-100, reduction="sum")
        cnt = (tgt != -100).sum()
        loss = loss_sum / (num_items_in_batch if num_items_in_batch is not None else cnt)
        return (loss, out) if return_outputs else loss


class LogCB(TrainerCallback):
    def __init__(self, path): self.path = path; self.t0 = time.time()
    def on_log(self, args, state, control, logs=None, **kw):
        with open(self.path, "a", encoding="utf-8") as fp:
            fp.write(json.dumps({"step": state.global_step, "t": round(time.time() - self.t0, 1),
                                 "mem_gb": round(torch.cuda.max_memory_allocated() / 2**30, 2), **(logs or {})}) + "\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--samples", required=True); ap.add_argument("--split", required=True)
    ap.add_argument("--out", required=True); ap.add_argument("--smoke", action="store_true")
    ap.add_argument("--max_steps", type=int, default=-1)
    a = ap.parse_args()
    torch.manual_seed(SEED)
    tok = AutoTokenizer.from_pretrained(BASE)
    data = load(a.samples, a.split, tok)
    print({k: len(v) for k, v in data.items()}, flush=True)
    if a.smoke:  # 가장 긴 샘플 위주로
        data["train"] = sorted(data["train"], key=lambda r: -len(r["input_ids"]))[:32]
        data["val"] = sorted(data["val"], key=lambda r: -len(r["input_ids"]))[:8]

    bnb = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_use_double_quant=True,
                             bnb_4bit_compute_dtype=torch.bfloat16)
    model = AutoModelForCausalLM.from_pretrained(BASE, quantization_config=bnb, torch_dtype=torch.bfloat16,
                                                 device_map={"": 0}, attn_implementation="sdpa")
    model = prepare_model_for_kbit_training(model, use_gradient_checkpointing=True)
    model = get_peft_model(model, LoraConfig(r=16, lora_alpha=32, lora_dropout=0.05, bias="none", task_type="CAUSAL_LM",
                                             target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"]))
    model.print_trainable_parameters()

    os.makedirs(a.out, exist_ok=True)
    args = TrainingArguments(
        output_dir=a.out, seed=SEED, data_seed=SEED,
        per_device_train_batch_size=1, per_device_eval_batch_size=1, gradient_accumulation_steps=16,
        num_train_epochs=3, max_steps=(4 if a.smoke else a.max_steps),
        learning_rate=2e-4, lr_scheduler_type="cosine", warmup_ratio=0.05, weight_decay=0.0, max_grad_norm=1.0,
        optim="paged_adamw_8bit", bf16=True, gradient_checkpointing=True,
        gradient_checkpointing_kwargs={"use_reentrant": False}, group_by_length=True,
        logging_steps=1 if a.smoke else 5, eval_strategy="steps", eval_steps=2 if a.smoke else 20,
        save_strategy="no" if a.smoke else "steps", save_steps=20, save_total_limit=4,
        load_best_model_at_end=not a.smoke, metric_for_best_model="eval_loss", greater_is_better=False,
        report_to="none", remove_unused_columns=False, dataloader_num_workers=0,
    )
    tr = SuffixLossTrainer(model=model, args=args, train_dataset=DS(data["train"]), eval_dataset=DS(data["val"]),
                 data_collator=collate(tok.pad_token_id),
                 callbacks=[LogCB(os.path.join(a.out, "log.jsonl"))] + ([] if a.smoke else [EarlyStoppingCallback(3)]))
    m0 = tr.evaluate()
    print("step0", m0, flush=True)
    with open(os.path.join(a.out, "log.jsonl"), "a", encoding="utf-8") as fp:
        fp.write(json.dumps({"step": 0, **m0}) + "\n")
    t = time.time(); tr.train(); dt = time.time() - t
    print("train_sec", round(dt, 1), "peak_mem_gb", round(torch.cuda.max_memory_allocated() / 2**30, 2), flush=True)
    if not a.smoke:
        best = tr.state.best_model_checkpoint; bl = tr.state.best_metric
        json.dump({"best_checkpoint": best, "best_eval_loss": bl, "step0_eval_loss": m0["eval_loss"],
                   "failed": not (bl < m0["eval_loss"]), "train_sec": dt, "log_history": tr.state.log_history},
                  open(os.path.join(a.out, "summary.json"), "w"), indent=1, ensure_ascii=False)
        tr.model.save_pretrained(os.path.join(a.out, "best_adapter"))


if __name__ == "__main__":
    main()
