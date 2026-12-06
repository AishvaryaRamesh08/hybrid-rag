#!/bin/bash
# deploy_graph.sh - copies graph_rag from this machine to the EC2 instance (/opt/gigavolt/graph_rag).
# Milestone 6 (/opt/gigavolt/m6) is not touched.
# Usage (from the milestones folder):  bash graph_rag/ops/deploy_graph.sh ~/Downloads/labsuser.pem ubuntu@<public-ip>
set -euo pipefail
KEY=$1; HOST=$2
HERE="$(cd "$(dirname "$0")/.." && pwd)"
ssh -i "$KEY" "$HOST" "mkdir -p /opt/gigavolt/graph_rag/results"
scp -i "$KEY" -r "$HERE"/{README.md,common.py,requirements.txt,graph,rag,bench,ops} "$HOST":/opt/gigavolt/graph_rag/
ssh -i "$KEY" "$HOST" "find /opt/gigavolt/graph_rag -name __pycache__ -prune -exec rm -rf {} +"
echo "Deployed to /opt/gigavolt/graph_rag. Next: README.md, step 5.5."
