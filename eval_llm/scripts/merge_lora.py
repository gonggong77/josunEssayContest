"""LoRA 어댑터를 bf16 원본 가중치에 합쳐 HF 폴더로 저장 (CPU에서).
사용: python merge_lora.py ADAPTER_DIR OUT_DIR
"""
import sys, torch
from transformers import AutoModelForCausalLM, AutoTokenizer
from peft import PeftModel

BASE = "skt/A.X-4.0-Light"
adapter, out = sys.argv[1], sys.argv[2]
model = AutoModelForCausalLM.from_pretrained(BASE, torch_dtype=torch.bfloat16, device_map={"": "cpu"})
model = PeftModel.from_pretrained(model, adapter).merge_and_unload()
model.save_pretrained(out, safe_serialization=True, max_shard_size="5GB")
AutoTokenizer.from_pretrained(BASE).save_pretrained(out)
print("merged ->", out)
