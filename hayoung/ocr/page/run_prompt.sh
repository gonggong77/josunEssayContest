#!/bin/bash
# (가) 프롬프트·반복 억제 비교: A.X 4비트, T3·T5·T3'
cd ~/josun/ocr/page; P4=.venv_tf4/bin/python
run() { echo "=== $(date +%T) $*"; "$@" 2>&1 | grep -E "^\[|Error|Traceback"; }
run $P4 bench.py --model axvl --quant nf4 --sets t3,t5,t3w --prompt p0 --nrng 15 --tag _p0nr15
run $P4 bench.py --model axvl --quant nf4 --sets t3,t5,t3w --prompt p1 --tag _p1
run $P4 bench.py --model axvl --quant nf4 --sets t3,t5,t3w --prompt p1 --nrng 15 --tag _p1nr15
run $P4 bench.py --model axvl --quant nf4 --sets t3,t5,t3w --prompt p2 --nrng 15 --tag _p2nr15
echo "=== $(date +%T) PROMPT DONE"
