"""
common.py - puts Milestone 6 (and the Milestone 4/5 modules it uses) on the import path.

graph_rag never edits Milestone 6. It imports M6's code read-only and extends it:
    GIGAVOLT_M6   where Milestone 6 is deployed   (default /opt/gigavolt/m6)
    GIGAVOLT_SRC  the Milestone 4 and 5 modules    (default /opt/gigavolt/src; M6 adds it itself)

Every graph_rag script starts with `import common`.
"""
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
M6 = Path(os.environ.get("GIGAVOLT_M6", "/opt/gigavolt/m6"))

SRC = Path(os.environ.get("GIGAVOLT_SRC", "/opt/gigavolt/src"))

for folder in (SRC, M6 / "pipeline", M6 / "rag", M6 / "bench", HERE / "graph", HERE / "rag"):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))

# Graph RAG answers go to their own audit trail, so Milestone 6's log stays as it was.
os.environ.setdefault("RAG_AUDIT_LOG", str(Path(os.environ.get("GIGAVOLT_ROOT", "/opt/gigavolt"))
                                           / "logs" / "graph_rag_audit.jsonl"))
RESULTS = Path(os.environ.get("GRAPH_RESULTS", HERE / "results"))
