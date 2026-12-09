#!/bin/bash
# 후보 비교 전체 실행. A.X·EasyOCR는 .venv_tf4(transformers 4.53+flash-attn), 나머지는 공용 llm-torch(5.20)
cd ~/josun/ocr/page
P5=~/miniconda3/envs/llm-torch/bin/python
P4=.venv_tf4/bin/python
run() { echo "=== $(date +%T) $*"; "$@" 2>&1 | grep -E "^\[|Error|Traceback"; }
run $P4 bench.py --model easyocr --quant bf16
for q in bf16 nf4; do
  run $P5 bench.py --model qwen3vl8 --quant $q
  run $P4 bench.py --model axvl --quant $q
  run $P5 bench.py --model varco --quant $q
done
echo "=== $(date +%T) ALL DONE"
