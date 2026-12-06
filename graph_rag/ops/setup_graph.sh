#!/bin/bash
# =============================================================================
# setup_graph.sh - builds the graph and turns on the sync timer. Run after install_neo4j.sh.
# Re-runnable: the loader only MERGEs.
#
# Usage on EC2:
#     source /opt/gigavolt/m6/ops/env.sh        # Python environment + config.env (Milestone 6's, unchanged)
#     cd /opt/gigavolt/graph_rag && bash ops/setup_graph.sh
# =============================================================================
set -euo pipefail
cd "$(dirname "$0")/.."

echo ">>> 1/5 Python driver for Neo4j"
pip install -q -r requirements.txt
python -c "import neo4j; print('neo4j driver', neo4j.__version__)"

echo ">>> 2/5 Build the graph (constraints, documented supply chain, ERP layer)"
python graph/load_graph.py

echo ">>> 3/5 Run the analysis queries -> results/graph_queries.md"
python graph/run_queries.py

echo ">>> 4/5 First sync (records the ERP fingerprint)"
python graph/sync_graph.py --force

echo ">>> 5/5 Sync timer: refresh the graph's ERP layer every 10 minutes"
sudo cp ops/graph-sync.service ops/graph-sync.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now graph-sync.timer
systemctl list-timers graph-sync.timer --no-pager | head -3
echo "Graph setup complete. Try: python rag/ask_graph.py --compare \"Which components are single-source risks?\""
