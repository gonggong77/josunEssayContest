"""어댑터를 A.X 4.0 Light(bf16)에 합친 뒤 4비트(NF4, bitsandbytes)로 저장 — RTX 4060(8GB)용.

출력:
    {run}/merged_bf16   양자화 전(비교용, 약 15GB)
    {run}/merged_nf4    양자화 후(서비스·4060용, 약 5GB)
사용: python ft/merge_quant.py --run runs/ax_qg_v1
"""
import argparse, shutil
from pathlib import Path

import torch
from peft import PeftModel
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig

MODEL = "skt/A.X-4.0-Light"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True)
    a = ap.parse_args()
    run = Path(a.run)
    tok = AutoTokenizer.from_pretrained(MODEL)

    base = AutoModelForCausalLM.from_pretrained(MODEL, dtype=torch.bfloat16, device_map={"": "cpu"})
    merged = PeftModel.from_pretrained(base, run / "adapter").merge_and_unload()
    merged.save_pretrained(run / "merged_bf16", safe_serialization=True)
    tok.save_pretrained(run / "merged_bf16")
    del base, merged
    print("저장:", run / "merged_bf16", flush=True)

    bnb = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_compute_dtype=torch.bfloat16,
                             bnb_4bit_use_double_quant=True)
    q = AutoModelForCausalLM.from_pretrained(run / "merged_bf16", quantization_config=bnb, dtype=torch.bfloat16,
                                             device_map={"": 0})
    out = run / "merged_nf4"
    if out.exists():
        shutil.rmtree(out)
    q.save_pretrained(out, safe_serialization=True)
    tok.save_pretrained(out)
    size = sum(f.stat().st_size for f in out.glob("*.safetensors")) / 2**30
    print(f"저장: {out} ({size:.2f} GiB), GPU 메모리 {torch.cuda.memory_allocated() / 2**30:.2f} GiB")


if __name__ == "__main__":
    main()
