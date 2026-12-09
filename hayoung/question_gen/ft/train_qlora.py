"""A.X 4.0 Light 4비트 QLoRA 학습 — 논제 2개 생성 (학습/검증 9:1).

- 데이터: 학습용_논제_통합_1100.csv (사람이 검수함 → 내용은 거르거나 고치지 않고 형식만 검사)
- 형식 검사: topic_filters.format_issue / language_issue / duplicates — 결과는 data_check.json에 기록만
- 손실은 assistant 답("1. …\\n2. …<|im_end|>")에만 건다.
- 검증 손실을 일정 간격으로 재고, 가장 낮았던 시점(체크포인트)을 최종 어댑터로 쓴다
  (검증 손실이 다시 오르면 그 전 시점이 남음).

사용(서버, llm-torch):
    cd ~/josun/question_gen && python ft/train_qlora.py --csv 학습용_논제_통합_1100.csv --out runs/ax_qg_v1
"""
import argparse, csv, json, random, sys, time
from pathlib import Path

import torch
from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training
from transformers import (AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig, Trainer, TrainingArguments,
                          TrainerCallback)

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import qg_format as F  # noqa: E402
import topic_filters as tf  # noqa: E402

MODEL = "skt/A.X-4.0-Light"


def load_rows(path):
    rows = list(csv.DictReader(open(path, encoding="utf-8-sig")))
    for r in rows:
        for k in r:
            r[k] = (r[k] or "").strip()
    return rows


def check_rows(rows):
    """형식만 검사(데이터는 바꾸지 않음)."""
    fmt, qs = [], []
    for i, r in enumerate(rows):
        for c in ("논제1", "논제2"):
            e = tf.format_issue(r[c]) or tf.language_issue(r[c])
            if e:
                fmt.append({"row": i, "col": c, "issue": e, "q": r[c]})
            qs.append(r[c])
    dup = [{"rows": [a // 2, b // 2], "a": qs[a], "b": qs[b]} for a, b in tf.duplicates(qs)]
    exact = [d for d in dup if d["a"].replace(" ", "") == d["b"].replace(" ", "")]
    return {"rows": len(rows), "article_rows": sum(bool(r["기사 제목"]) for r in rows),
            "empty_keyword_rows": sum(not r["키워드"] for r in rows),
            "format_issues": fmt, "duplicate_pairs": len(dup), "exact_duplicates": exact, "duplicates": dup}


def split(rows, seed=42, val_ratio=0.1):
    """카테고리 × (기사/일반) 층마다 9:1로 나눈다."""
    rnd = random.Random(seed)
    groups = {}
    for i, r in enumerate(rows):
        groups.setdefault((r["카테고리"], bool(r["기사 제목"])), []).append(i)
    tr, va = [], []
    for key in sorted(groups):
        idx = groups[key][:]
        rnd.shuffle(idx)
        n = max(1, round(len(idx) * val_ratio))
        va += idx[:n]; tr += idx[n:]
    return sorted(tr), sorted(va)


def encode(tok, r, max_len):
    prompt = tok.apply_chat_template(F.messages(r["카테고리"], r["키워드"], r["기사 제목"], r["기사 요약"]),
                                     tokenize=False, add_generation_prompt=True)
    answer = F.build_answer(r["논제1"], r["논제2"]) + tok.eos_token  # eos = <|im_end|>
    p = tok(prompt, add_special_tokens=False)["input_ids"]
    a = tok(answer, add_special_tokens=False)["input_ids"]
    ids = (p + a)[:max_len]
    labels = ([-100] * len(p) + a)[:max_len]
    return {"input_ids": ids, "labels": labels}


class Collate:
    def __init__(self, pad):
        self.pad = pad

    def __call__(self, batch):
        n = max(len(b["input_ids"]) for b in batch)
        ids = torch.full((len(batch), n), self.pad)
        lab = torch.full((len(batch), n), -100)
        att = torch.zeros((len(batch), n), dtype=torch.long)
        for i, b in enumerate(batch):
            L = len(b["input_ids"])
            ids[i, :L] = torch.tensor(b["input_ids"]); lab[i, :L] = torch.tensor(b["labels"]); att[i, :L] = 1
        return {"input_ids": ids, "labels": lab, "attention_mask": att}


class LossLog(TrainerCallback):
    def __init__(self, path):
        self.path = path

    def on_log(self, args, state, control, logs=None, **kw):
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(json.dumps({"step": state.global_step, "epoch": round(state.epoch or 0, 3), **(logs or {})},
                               ensure_ascii=False) + "\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--epochs", type=float, default=3)
    ap.add_argument("--lr", type=float, default=2e-4)
    ap.add_argument("--r", type=int, default=16)
    ap.add_argument("--bs", type=int, default=4)
    ap.add_argument("--accum", type=int, default=4)
    ap.add_argument("--eval_steps", type=int, default=15)
    ap.add_argument("--max_len", type=int, default=768)
    ap.add_argument("--seed", type=int, default=42)
    a = ap.parse_args()
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)

    rows = load_rows(a.csv)
    chk = check_rows(rows)
    (out / "data_check.json").write_text(json.dumps(chk, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"형식 검사: 행 {chk['rows']}, 기사 행 {chk['article_rows']}, 키워드 빈 행 {chk['empty_keyword_rows']}, "
          f"형식 문제 {len(chk['format_issues'])}, 유사 쌍 {chk['duplicate_pairs']}, 완전 중복 {len(chk['exact_duplicates'])}",
          flush=True)

    tr, va = split(rows, a.seed)
    for name, idx in (("train", tr), ("val", va)):
        with open(out / f"{name}.jsonl", "w", encoding="utf-8") as f:
            for i in idx:
                f.write(json.dumps({"row": i, **rows[i]}, ensure_ascii=False) + "\n")
    print(f"학습 {len(tr)} / 검증 {len(va)} (기사 행: 학습 {sum(bool(rows[i]['기사 제목']) for i in tr)}, "
          f"검증 {sum(bool(rows[i]['기사 제목']) for i in va)})", flush=True)

    tok = AutoTokenizer.from_pretrained(MODEL)
    tok.padding_side = "right"
    train_ds = [encode(tok, rows[i], a.max_len) for i in tr]
    val_ds = [encode(tok, rows[i], a.max_len) for i in va]
    lens = [len(x["input_ids"]) for x in train_ds]
    print(f"토큰 길이: 평균 {sum(lens) / len(lens):.0f}, 최대 {max(lens)} (자름 {sum(l >= a.max_len for l in lens)}개)", flush=True)

    bnb = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_compute_dtype=torch.bfloat16,
                             bnb_4bit_use_double_quant=True)
    model = AutoModelForCausalLM.from_pretrained(MODEL, quantization_config=bnb, dtype=torch.bfloat16, device_map={"": 0})
    model = prepare_model_for_kbit_training(model, use_gradient_checkpointing=True)
    lcfg = LoraConfig(r=a.r, lora_alpha=a.r * 2, lora_dropout=0.05, bias="none", task_type="CAUSAL_LM",
                      target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"])
    model = get_peft_model(model, lcfg)
    model.print_trainable_parameters()

    args = TrainingArguments(
        output_dir=str(out / "ckpt"), num_train_epochs=a.epochs, learning_rate=a.lr,
        per_device_train_batch_size=a.bs, per_device_eval_batch_size=8, gradient_accumulation_steps=a.accum,
        lr_scheduler_type="cosine", warmup_steps=0.05, weight_decay=0.0, bf16=True,
        logging_steps=5, eval_strategy="steps", eval_steps=a.eval_steps, save_strategy="steps", save_steps=a.eval_steps,
        save_total_limit=4, load_best_model_at_end=True, metric_for_best_model="eval_loss", greater_is_better=False,
        gradient_checkpointing=True, gradient_checkpointing_kwargs={"use_reentrant": False},
        optim="paged_adamw_8bit", report_to=[], seed=a.seed, remove_unused_columns=False)
    (out / "loss_log.jsonl").unlink(missing_ok=True)
    trainer = Trainer(model=model, args=args, train_dataset=train_ds, eval_dataset=val_ds,
                      data_collator=Collate(tok.pad_token_id), callbacks=[LossLog(out / "loss_log.jsonl")])
    t0 = time.time()
    trainer.train()
    best = trainer.state.best_model_checkpoint
    final = trainer.evaluate()
    trainer.model.save_pretrained(out / "adapter")
    tok.save_pretrained(out / "adapter")
    evals = [(h["step"], h["epoch"], h["eval_loss"]) for h in trainer.state.log_history if "eval_loss" in h]
    info = {"best_checkpoint": best, "best_eval_loss": trainer.state.best_metric, "final_eval_loss_of_saved": final["eval_loss"],
            "evals": evals, "train_minutes": round((time.time() - t0) / 60, 1), "args": vars(a),
            "train_rows": len(tr), "val_rows": len(va), "lora": {"r": a.r, "alpha": a.r * 2, "dropout": 0.05}}
    (out / "train_info.json").write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
    print("검증 손실:", *[f"step{s}(ep{e:.2f})={l:.4f}" for s, e, l in evals], sep="\n  ")
    print(f"최저 검증 손실 시점: {best} ({trainer.state.best_metric:.4f}) → {out / 'adapter'}")


if __name__ == "__main__":
    main()
