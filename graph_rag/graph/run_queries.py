#!/usr/bin/env python3
"""
run_queries.py - runs the supply chain analysis queries and writes results/graph_queries.md.

Each section shows the question, the Cypher that answers it, and the rows Neo4j returned, so the
report doubles as proof that the graph traversals work.

Usage (on EC2, from /opt/gigavolt/graph_rag):   python graph/run_queries.py
"""
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import common  # noqa: E402
import queries as Q  # noqa: E402
from neo4j_store import neo4j_driver  # noqa: E402

SECTIONS = [
    ("Every component, supplier and raw material in the Megapack X-7000", Q.PRODUCT_CHAIN, {"model": "X-7000"}),
    ("Every component, supplier and raw material in the PowerStation G-3500", Q.PRODUCT_CHAIN, {"model": "G-3500"}),
    ("Supplier tier chains (tier 3 -> tier 2 -> tier 1)", Q.TIER_CHAINS, {}),
    ("Single-source and other rated risks, worst first", Q.RISKS, {}),
    ("If Katanga Cobalt & Mineral Refining stops supplying, what is affected?", Q.SUPPLIER_IMPACT, {"key": "SUP-KMR-03"}),
    ("If Semicon Dynamics stops supplying, what is affected?", Q.SUPPLIER_IMPACT, {"key": "SUP-SDI-09"}),
    ("SinoPower Cell Foundry: plant, audit and position in the chain", Q.SUPPLIER_PROFILE, {"key": "SUP-SPC-11"}),
    ("Apex Cell Tech: incidents and quarantine", Q.SUPPLIER_PROFILE, {"key": "SUP-ACT-07"}),
    ("Which suppliers provide battery cells?", Q.COMPONENTS_BY_KIND, {"kind": "cell"}),
    ("Who supplies cobalt, and which products depend on it?", Q.MATERIALS_LIKE, {"word": "cobalt"}),
    ("ERP layer: warranty claims by vendor and product model", Q.VENDOR_CLAIMS, {}),
    ("ERP layer: manufacturers reached through one vendor only", Q.SINGLE_VENDOR_MANUFACTURERS, {}),
]


def cell(value):
    if isinstance(value, list):
        value = "; ".join(str(v) for v in value) if value else "-"
    return "-" if value is None else str(value).replace("|", "/").replace("\n", " ")


def table(rows, limit=20):
    if not rows:
        return "_No rows._\n"
    keys = list(rows[0].keys())
    lines = ["| " + " | ".join(keys) + " |", "|" + "---|" * len(keys)]
    lines += ["| " + " | ".join(cell(r[k]) for k in keys) + " |" for r in rows[:limit]]
    if len(rows) > limit:
        lines.append(f"\n_{len(rows) - limit} more rows not shown._")
    return "\n".join(lines) + "\n"


def main():
    driver = neo4j_driver()
    out = ["# Supply chain graph: analysis queries", "",
           "Every query below was run against Neo4j by `graph/run_queries.py`.", ""]
    try:
        with driver.session() as session:
            for title, cypher, params in SECTIONS:
                start = time.perf_counter()
                rows = session.run(cypher, **params).data()
                ms = (time.perf_counter() - start) * 1000
                print(f"{len(rows):>3} rows  {ms:6.1f} ms  {title}")
                out += [f"## {title}", "", "```cypher", cypher.strip(), "```", "",
                        f"Parameters: `{params}` · {len(rows)} rows · {ms:.1f} ms", "", table(rows)]
    finally:
        driver.close()
    common.RESULTS.mkdir(parents=True, exist_ok=True)
    path = common.RESULTS / "graph_queries.md"
    path.write_text("\n".join(out))
    print(f"\nwrote {path}")


if __name__ == "__main__":
    main()
