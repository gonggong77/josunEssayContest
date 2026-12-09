#!/bin/bash
# 메모봇 시험 네 가지를 차례로 실행(위키백과 요청 제한 때문에 사이에 60초 쉼)
cd ~/josun/memo
P=~/miniconda3/envs/llm-torch/bin/python
for s in testset testset_holdout testset_holdout2 testset_forms; do
  tag=${s#testset}; $P run_test.py --set $s > run_nf4${tag}.log 2>&1; sleep 60
done
echo ALL_DONE > run_all.done
