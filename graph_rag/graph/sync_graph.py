#!/usr/bin/env python3
"""
sync_graph.py - keeps the graph's ERP layer in step with MariaDB, without touching Milestone 6.

The Milestone 6 pipeline merges new parts and warranty claims into MariaDB every 10 minutes. This
script, run by its own systemd timer a few minutes later, fingerprints the two tables. When the
fingerprint changed since the last sync, it re-runs the ERP part of load_graph.py (MERGE, so only
new or changed nodes and relationships are written). When nothing changed it does nothing.

Output goes to the terminal, or to the systemd journal when the timer runs it
(journalctl -u graph-sync). Milestone 6's log files are not written.

The documented supply chain only changes when supply_chain_data.py changes: run
`python graph/load_graph.py` after editing it.

Usage (from /opt/gigavolt/graph_rag, env.sh loaded):   python graph/sync_graph.py [--force]
"""
import argparse
import hashlib
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import common  # noqa: E402,F401
from config import mariadb  # noqa: E402
from load_graph import load_erp  # noqa: E402
from neo4j_store import neo4j_configured, neo4j_driver  # noqa: E402

FINGERPRINT_SQL = [
    "SELECT COUNT(*) n, COALESCE(SUM(CRC32(CONCAT_WS('|', part_id, part_name, category, manufacturer, supplier, "
    "unit_cost, stock_quantity, reorder_level))), 0) s FROM parts_inventory",
    "SELECT COUNT(*) n, COALESCE(SUM(CRC32(CONCAT_WS('|', claim_id, equipment_id, part_id, status, claim_amount))), 0) s "
    "FROM warranty_claims",
]


def erp_fingerprint(conn):
    parts = []
    with conn.cursor() as cur:
        for sql in FINGERPRINT_SQL:
            cur.execute(sql)
            row = cur.fetchone()
            parts.append(f"{row['n']}:{row['s']}")
    return hashlib.sha256("/".join(parts).encode()).hexdigest()[:16]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--force", action="store_true", help="reload the ERP layer even if nothing changed")
    args = ap.parse_args()
    if not neo4j_configured():
        print("NEO4J_PASSWORD is not set in config.env: nothing to sync")
        return
    start = time.perf_counter()
    conn = mariadb()
    driver = neo4j_driver()
    try:
        fingerprint = erp_fingerprint(conn)
        with driver.session() as session:
            row = session.run("MATCH (s:SyncState {name: 'erp'}) RETURN s.fingerprint AS f").single()
            if row and row["f"] == fingerprint and not args.force:
                print(f"[graph_sync] skipped - ERP unchanged (fingerprint {fingerprint})")
                return
            n_parts, n_claims = load_erp(session, conn)
            session.run("MERGE (s:SyncState {name: 'erp'}) SET s.fingerprint = $f, s.synced_at = datetime()",
                        f=fingerprint).consume()
        print(f"[graph_sync] success in {(time.perf_counter() - start) * 1000:.0f} ms - ERP layer refreshed: "
                 f"{n_parts} parts, {n_claims} part-model claim links (fingerprint {fingerprint})")
    finally:
        driver.close()
        conn.close()


if __name__ == "__main__":
    main()
