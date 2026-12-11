#!/usr/bin/env bash
# Embed an export folder on the CPU of the GPU machine (docs/rag.md): the model server keeps the GPU.
# Usage: docker/embed/run.sh user@host <export dir> <out dir> --model Qwen/Qwen3-Embedding-0.6B --revision <sha> [args]
set -euo pipefail
host="${1:?usage: docker/embed/run.sh user@host <export dir> <out dir> [embed args]}"
data="${2:?export dir (deceptron.training.export --view diff)}"
out="${3:?local folder for the embeddings}"
shift 3
root="$(cd "$(dirname "$0")/../.." && pwd)"
name="embed-$(date +%Y%m%d-%H%M%S)"
# GPU=1 uses the GPU (a little free memory next to the model server); the default is the CPU
gpu="-e CUDA_VISIBLE_DEVICES="; [ "${GPU:-0}" = 1 ] && gpu="--gpus all"
ssh "$host" "mkdir -p ~/deceptron-train/src ~/deceptron-train/embed-$name/out"
rsync -a --delete --exclude __pycache__ "$root/src/" "$host:deceptron-train/src/"
rsync -a --delete "$data/" "$host:deceptron-train/embed-$name/data/"
ssh "$host" "docker run --rm --name $name --entrypoint python3 -v ~/hf-cache:/root/.cache/huggingface \
  -v ~/deceptron-train/src:/work/src:ro -v ~/deceptron-train/embed-$name:/job -e PYTHONPATH=/work/src $gpu \
  deceptron-train -m deceptron.retrieval.embed --data /job/data --out /job/out $*"
mkdir -p "$out" && rsync -a "$host:deceptron-train/embed-$name/out/" "$out/"
echo "embeddings in $out"
