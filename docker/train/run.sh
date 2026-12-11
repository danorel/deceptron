#!/usr/bin/env bash
# Train the SFT monitor on the GPU machine (docs/sft.md, section 4).
# Needs: the model server stopped there (one job per GPU) and monitoring/tunnel.sh running
# (MLflow on the Mac is reached as localhost:5050 through -R 5050).
# Usage: docker/train/run.sh user@host <export dir> --base Qwen/Qwen3-8B --revision <sha> --lr 1e-4
set -euo pipefail
host="${1:?usage: docker/train/run.sh user@host <export dir> [train args]}"
data="${2:?export dir from deceptron.training.export}"
shift 2
root="$(cd "$(dirname "$0")/../.." && pwd)"
commit="$(git -C "$root" rev-parse --short HEAD)"
name="sft-$(date +%Y%m%d-%H%M%S)"

ssh "$host" "mkdir -p ~/deceptron-train/src ~/deceptron-train/data-$name"
rsync -a --delete --exclude __pycache__ "$root/src/" "$host:deceptron-train/src/"
rsync -a --delete "$data/" "$host:deceptron-train/data-$name/"
scp -q "$root/docker/train/Dockerfile" "$host:deceptron-train/"
ssh "$host" "cd ~/deceptron-train && docker build -q -t deceptron-train . >/dev/null && \
  docker run -d --name $name --gpus all --net=host --ipc=host \
    -v ~/hf-cache:/root/.cache/huggingface -v ~/deceptron-train/src:/work/src:ro -v ~/deceptron-train/data-$name:/data:ro \
    -e PYTHONPATH=/work/src -e MLFLOW_TRACKING_URI=http://localhost:5050 -e GIT_COMMIT=$commit \
    deceptron-train -m deceptron.training.train --data /data $*"
echo "started $name on $host; follow with: ssh $host docker logs -f $name"
