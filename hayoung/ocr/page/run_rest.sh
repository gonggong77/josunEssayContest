#!/bin/bash
# 12.09 사용자 지시: VARCO 4비트 건너뜀. A.X 4비트(실행 중)가 끝나면 T5·T3를 A.X·Qwen(bf16·nf4)만 돌림
cd ~/josun/ocr/page
while kill -0 849571 2>/dev/null; do sleep 30; done
echo "=== $(date +%T) ALL DONE (varco nf4 skipped by user)" >> logs/run_all.log
P5=~/miniconda3/envs/llm-torch/bin/python; P4=.venv_tf4/bin/python
run() { echo "=== $(date +%T) $*"; "$@" 2>&1 | grep -E "^\[|Error|Traceback"; }
for s in t5 t3; do
  for q in bf16 nf4; do
    run $P5 bench.py --model qwen3vl8 --quant $q --sets $s --tag _$s
    run $P4 bench.py --model axvl --quant $q --sets $s --tag _$s
  done
  [ $s = t5 ] && echo "=== $(date +%T) T5 DONE"
done
$P5 analyze.py > /dev/null
echo "=== $(date +%T) T3 DONE"
