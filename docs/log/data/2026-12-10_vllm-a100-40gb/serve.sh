#!/usr/bin/env bash
# deceptron benchmark server: Qwen3.6-27B-FP8 on 1x A100 40GB, default vLLM settings.
set -euo pipefail
docker rm -f vllm-bench 2>/dev/null || true
docker run -d --name vllm-bench --gpus all --ipc=host -p 127.0.0.1:8000:8000 \
  -v "$HOME/.cache/huggingface:/root/.cache/huggingface" \
  vllm/vllm-openai:v0.35.0 \
  --model Qwen/Qwen3.6-27B-FP8 --revision a56219b8202864dc6d3e565be5ff1eea01f54cb4 \
  --served-model-name qwen3.6-27b --max-model-len 32768 \
  --enable-auto-tool-choice --tool-call-parser qwen3_coder --reasoning-parser qwen3 \
  --language-model-only --gpu-memory-utilization 0.92 --max-num-seqs 64 --host 0.0.0.0 --port 8000
docker logs -f vllm-bench
