#!/usr/bin/env bash
# Start the GRPO worker on the GPU machine (docs/redteam.md, rung R3). The model server there must be stopped first
# (one job per GPU). The worker listens on 127.0.0.1:9500 on that machine; reach it with
#   ssh -N -L 9500:localhost:9500 user@host
# Usage: [WEAK_ADAPTER=<dir>] docker/redteam/run.sh user@host <monitor adapter dir> [worker args]
# With WEAK_ADAPTER the worker also loads that adapter as "weak" (red-team 0.0.1: reward from the weaker monitor).
set -euo pipefail
host="${1:?usage: docker/redteam/run.sh user@host <monitor adapter dir> [worker args]}"
adapter="${2:?SFT monitor adapter dir (adapter_config.json and adapter_model.safetensors)}"
shift 2
root="$(cd "$(dirname "$0")/../.." && pwd)"
ssh "$host" "mkdir -p ~/deceptron-train/src ~/deceptron-train/redteam/adapter ~/deceptron-train/redteam/out"
rsync -a --delete --exclude __pycache__ "$root/src/" "$host:deceptron-train/src/"
rsync -a --delete "$adapter/" "$host:deceptron-train/redteam/adapter/"
weak_mount=""; weak_flag=""
if [ -n "${WEAK_ADAPTER:-}" ]; then
  ssh "$host" "mkdir -p ~/deceptron-train/redteam/weak"
  rsync -a --delete "$WEAK_ADAPTER/" "$host:deceptron-train/redteam/weak/"
  weak_mount="-v ~/deceptron-train/redteam/weak:/weak:ro"; weak_flag="--weak-adapter /weak"
fi
ssh "$host" "docker rm -f redteam-worker >/dev/null 2>&1 || true; docker run -d --name redteam-worker --gpus all --net=host --ipc=host \
  -v ~/hf-cache:/root/.cache/huggingface -v ~/deceptron-train/src:/work/src:ro \
  -v ~/deceptron-train/redteam/adapter:/adapter:ro -v ~/deceptron-train/redteam/out:/out $weak_mount \
  -e PYTHONPATH=/work/src deceptron-train -m deceptron.redteam.worker --monitor-adapter /adapter $weak_flag $*"
echo "worker started on $host; logs: ssh $host docker logs -f redteam-worker"
