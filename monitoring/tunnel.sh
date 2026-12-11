#!/usr/bin/env bash
# Connect the Mac to the GPU machine: start its monitoring containers, then hold
# one SSH session with every tunnel the pipeline and the dashboards need.
#   -L 8000  vLLM API and /metrics       (pipeline, Prometheus)
#   -L 9400  dcgm-exporter GPU metrics   (Prometheus)
#   -R 3100  Loki on the Mac             (Alloy on the GPU machine pushes vllm logs)
#   -R 5050  MLflow on the Mac           (SFT training logs runs and adapters, docs/sft.md)
# Usage: monitoring/tunnel.sh sesterce@216.81.248.162     (Ctrl-C closes the tunnels)
set -euo pipefail
host="${1:?usage: monitoring/tunnel.sh user@host}"
here="$(cd "$(dirname "$0")" && pwd)"

ssh "$host" 'mkdir -p ~/deceptron-monitoring'
scp -q "$here/gpu/docker-compose.yml" "$here/gpu/gpu.alloy" "$host:deceptron-monitoring/"
ssh "$host" 'cd ~/deceptron-monitoring && docker compose up -d --quiet-pull'

echo "tunnels open to $host (Ctrl-C to close)"
exec ssh -N -o ExitOnForwardFailure=yes -o ServerAliveInterval=30 \
  -L 8000:localhost:8000 -L 9400:localhost:9400 -R 3100:localhost:3100 -R 5050:localhost:5050 "$host"
