#!/usr/bin/env python3
"""
load_graph.py - builds the supply chain graph in Neo4j. Idempotent: every write is a MERGE, so it
can run again at any time and only adds or updates.

Two layers, joined at the product model:

  documented network  (supply_chain_data.py, from the supply chain documents)
      (:Product)-[:CONTAINS]->(:Component)-[:CONTAINS]->(:Component)-[:MADE_FROM]->(:Material)
      (:Supplier)-[:SUPPLIES]->(:Component|:Material)
      (:Supplier)-[:SUPPLIES_TO]->(:Supplier)                       tier 3 -> tier 2 -> tier 1
      (:Component)-[:HAS_RISK {level, kind}]->(:Supplier)           single-source and other risks
      (:Component)-[:ALTERNATE_SOURCE {status}]->(:Component)       qualified second sources
      (:Supplier)-[:OPERATES]->(:Plant)<-[:AUDITED]-(:Audit)
      (:Incident)-[:QUARANTINED]->(:Supplier), (:Incident)-[:TRACED_TO]->(:Plant)

  ERP catalog  (MariaDB Silver tables)
      (:Part)-[:SUPPLIED_BY]->(:Vendor)          parts_inventory.supplier (anonymized codes)
      (:Part)-[:MADE_BY]->(:Manufacturer)        parts_inventory.manufacturer
      (:Part)-[:CLAIMED_ON {claims, approved, amount}]->(:Product)   warranty_claims x equipment_units

Usage (on EC2, env.sh loaded, from /opt/gigavolt/graph_rag):
    python graph/load_graph.py [--reset] [--documented-only]
"""
import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import common  # noqa: E402,F401  (Milestone 6 on the path, read-only)
from config import mariadb  # noqa: E402
from neo4j_store import neo4j_driver  # noqa: E402
import supply_chain_data as D  # noqa: E402

SCHEMA = [
    "CREATE CONSTRAINT product_model IF NOT EXISTS FOR (p:Product) REQUIRE p.model IS UNIQUE",
    "CREATE CONSTRAINT component_pn IF NOT EXISTS FOR (c:Component) REQUIRE c.part_number IS UNIQUE",
    "CREATE CONSTRAINT material_name IF NOT EXISTS FOR (m:Material) REQUIRE m.name IS UNIQUE",
    "CREATE CONSTRAINT supplier_id IF NOT EXISTS FOR (s:Supplier) REQUIRE s.supplier_id IS UNIQUE",
    "CREATE CONSTRAINT plant_id IF NOT EXISTS FOR (p:Plant) REQUIRE p.plant_id IS UNIQUE",
    "CREATE CONSTRAINT audit_id IF NOT EXISTS FOR (a:Audit) REQUIRE a.audit_id IS UNIQUE",
    "CREATE CONSTRAINT incident_id IF NOT EXISTS FOR (i:Incident) REQUIRE i.incident_id IS UNIQUE",
    "CREATE CONSTRAINT change_order_id IF NOT EXISTS FOR (e:ChangeOrder) REQUIRE e.eco_id IS UNIQUE",
    "CREATE CONSTRAINT part_id IF NOT EXISTS FOR (p:Part) REQUIRE p.part_id IS UNIQUE",
    "CREATE CONSTRAINT vendor_code IF NOT EXISTS FOR (v:Vendor) REQUIRE v.code IS UNIQUE",
    "CREATE CONSTRAINT manufacturer_name IF NOT EXISTS FOR (m:Manufacturer) REQUIRE m.name IS UNIQUE",
    "CREATE INDEX supplier_name IF NOT EXISTS FOR (s:Supplier) ON (s.name)",
    "CREATE INDEX part_category IF NOT EXISTS FOR (p:Part) ON (p.category)",
]


def rows(tuples, keys):
    return [dict(zip(keys, t)) for t in tuples]


DOCUMENTED = [
    ("UNWIND $rows AS r MERGE (p:Product {model: r.model}) SET p.name = r.name", D.PRODUCTS),
    ("UNWIND $rows AS r MERGE (c:Component {part_number: r.part_number}) SET c.name = r.name, c.kind = r.kind, c.doc = r.doc",
     D.COMPONENTS),
    ("UNWIND $rows AS r MERGE (m:Material {name: r.name}) SET m.doc = r.doc", D.MATERIALS),
    ("UNWIND $rows AS r MERGE (s:Supplier {supplier_id: r.supplier_id}) "
     "SET s.name = r.name, s.tier = r.tier, s.role = r.role, s.country = r.country, s.doc = r.doc",
     [{**s, "country": s.get("country")} for s in D.SUPPLIERS]),
    ("UNWIND $rows AS r MATCH (p:Product {model: r.a}), (c:Component {part_number: r.b}) "
     "MERGE (p)-[x:CONTAINS]->(c) SET x.doc = r.doc", rows(D.PRODUCT_CONTAINS, ["a", "b", "doc"])),
    ("UNWIND $rows AS r MATCH (a:Component {part_number: r.a}), (b:Component {part_number: r.b}) "
     "MERGE (a)-[x:CONTAINS]->(b) SET x.doc = r.doc", rows(D.COMPONENT_CONTAINS, ["a", "b", "doc"])),
    ("UNWIND $rows AS r MATCH (c:Component {part_number: r.a}), (m:Material {name: r.b}) "
     "MERGE (c)-[x:MADE_FROM]->(m) SET x.doc = r.doc", rows(D.MADE_FROM, ["a", "b", "doc"])),
    ("UNWIND $rows AS r MATCH (s:Supplier {supplier_id: r.s}) "
     "OPTIONAL MATCH (c:Component {part_number: r.t}) OPTIONAL MATCH (m:Material {name: r.t}) "
     "WITH s, r, CASE r.label WHEN 'Component' THEN c ELSE m END AS t WHERE t IS NOT NULL "
     "MERGE (s)-[x:SUPPLIES]->(t) SET x.doc = r.doc", rows(D.SUPPLIES, ["s", "t", "label", "doc"])),
    ("UNWIND $rows AS r MATCH (a:Supplier {supplier_id: r.a}), (b:Supplier {supplier_id: r.b}) "
     "MERGE (a)-[x:SUPPLIES_TO]->(b) SET x.doc = r.doc", rows(D.SUPPLIES_TO, ["a", "b", "doc"])),
    ("UNWIND $rows AS r MATCH (a:Component {part_number: r.a}), (b:Component {part_number: r.b}) "
     "MERGE (a)-[x:ALTERNATE_SOURCE]->(b) SET x.status = r.status, x.doc = r.doc",
     rows(D.ALTERNATES, ["a", "b", "status", "doc"])),
    ("UNWIND $rows AS r MATCH (c:Component {part_number: r.c}), (s:Supplier {supplier_id: r.s}) "
     "MERGE (c)-[x:HAS_RISK]->(s) SET x.level = r.level, x.kind = r.kind, x.vulnerability = r.v, x.doc = r.doc, "
     "x.rank = CASE r.level WHEN 'Critical' THEN 4 WHEN 'High' THEN 3 WHEN 'Medium' THEN 2 ELSE 1 END",
     rows(D.RISKS, ["c", "s", "level", "kind", "v", "doc"])),
    ("UNWIND $rows AS r MATCH (c:Component {part_number: r.c}) MERGE (e:ChangeOrder {eco_id: r.eco}) "
     "SET e.description = r.d, e.doc = r.doc MERGE (e)-[x:MITIGATES]->(c) SET x.doc = r.doc",
     rows(D.MITIGATIONS, ["eco", "c", "d", "doc"])),
    ("UNWIND $rows AS r MATCH (s:Supplier {supplier_id: r.supplier_id}) MERGE (p:Plant {plant_id: r.plant_id}) "
     "SET p.name = r.name, p.location = r.location, p.doc = r.doc MERGE (s)-[x:OPERATES]->(p) SET x.doc = r.doc",
     D.PLANTS),
    ("UNWIND $rows AS r MATCH (p:Plant {plant_id: r.plant_id}), (c:Component {part_number: r.component}) "
     "MERGE (a:Audit {audit_id: r.audit_id}) SET a.score = r.score, a.result = r.result, a.major_nc = r.major_nc, "
     "a.minor_nc = r.minor_nc, a.dates = r.dates, a.doc = r.doc "
     "MERGE (a)-[x:AUDITED]->(p) SET x.doc = r.doc MERGE (a)-[y:COVERS]->(c) SET y.doc = r.doc", D.AUDITS),
    ("UNWIND $rows AS r MATCH (s:Supplier {supplier_id: r.supplier_id}), (p:Plant {plant_id: r.plant_id}), "
     "(pr:Product {model: r.product}) MERGE (i:Incident {incident_id: r.incident_id}) "
     "SET i.date = r.date, i.unit = r.unit, i.summary = r.summary, i.batch = r.batch, i.action = r.action, i.doc = r.doc "
     "MERGE (i)-[x:QUARANTINED]->(s) SET x.doc = r.doc MERGE (i)-[y:TRACED_TO]->(p) SET y.doc = r.doc "
     "MERGE (i)-[z:OCCURRED_ON]->(pr) SET z.doc = r.doc", D.INCIDENTS),
]

ERP_PARTS_SQL = ("SELECT part_id, part_name, category, manufacturer, supplier, unit_cost, stock_quantity, reorder_level "
                 "FROM parts_inventory")
ERP_CLAIMS_SQL = ("SELECT wc.part_id, eu.model, COUNT(*) AS claims, SUM(wc.status = 'Approved') AS approved, "
                  "ROUND(SUM(COALESCE(wc.claim_amount, 0)), 2) AS amount "
                  "FROM warranty_claims wc JOIN equipment_units eu ON eu.equipment_id = wc.equipment_id "
                  "WHERE wc.part_id IS NOT NULL GROUP BY wc.part_id, eu.model")
ERP_WRITES = [
    ("UNWIND $rows AS r MERGE (p:Part {part_id: r.part_id}) SET p.name = r.part_name, p.category = r.category, "
     "p.unit_cost = r.unit_cost, p.stock = r.stock_quantity, p.reorder_level = r.reorder_level, p.doc = 'mariadb.parts_inventory' "
     "WITH p, r WHERE r.supplier IS NOT NULL MERGE (v:Vendor {code: r.supplier}) "
     "MERGE (p)-[x:SUPPLIED_BY]->(v) SET x.doc = 'mariadb.parts_inventory'", "parts"),
    ("UNWIND $rows AS r MATCH (p:Part {part_id: r.part_id}) WHERE r.manufacturer IS NOT NULL "
     "MERGE (m:Manufacturer {name: r.manufacturer}) MERGE (p)-[x:MADE_BY]->(m) SET x.doc = 'mariadb.parts_inventory'", "parts"),
    ("UNWIND $rows AS r MATCH (p:Part {part_id: r.part_id}) MERGE (pr:Product {model: r.model}) "
     "MERGE (p)-[x:CLAIMED_ON]->(pr) SET x.claims = r.claims, x.approved = r.approved, x.amount = r.amount, "
     "x.doc = 'mariadb.warranty_claims'", "claims"),
]


def plain(row):
    """Decimal and other MariaDB types -> values the Neo4j driver accepts."""
    return {k: (float(v) if v is not None and type(v).__name__ == "Decimal" else v) for k, v in row.items()}


def load_schema(session):
    for statement in SCHEMA:
        session.run(statement).consume()


def load_documented(session):
    for cypher, data in DOCUMENTED:
        session.execute_write(lambda tx: tx.run(cypher, rows=data).consume())


def load_erp(session, conn=None):
    """Loads (or refreshes) the ERP layer; returns the number of parts and claim links."""
    own = conn is None
    conn = conn or mariadb()
    try:
        with conn.cursor() as cur:
            cur.execute(ERP_PARTS_SQL)
            parts = [plain(r) for r in cur.fetchall()]
            cur.execute(ERP_CLAIMS_SQL)
            claims = [plain(r) for r in cur.fetchall()]
    finally:
        if own:
            conn.close()
    data = {"parts": parts, "claims": claims}
    for cypher, key in ERP_WRITES:
        session.execute_write(lambda tx: tx.run(cypher, rows=data[key]).consume())
    return len(parts), len(claims)


def counts(session):
    nodes = session.run("MATCH (n) UNWIND labels(n) AS label RETURN label, count(*) AS n ORDER BY label").data()
    rels = session.run("MATCH ()-[r]->() RETURN type(r) AS type, count(*) AS n ORDER BY type").data()
    return nodes, rels


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--reset", action="store_true", help="delete every node first (a clean rebuild)")
    ap.add_argument("--documented-only", action="store_true", help="skip the ERP layer")
    args = ap.parse_args()
    driver = neo4j_driver()
    try:
        with driver.session() as session:
            if args.reset:
                session.run("MATCH (n) DETACH DELETE n").consume()
                print("graph cleared")
            load_schema(session)
            print(f"schema: {len(SCHEMA)} constraints and indexes")
            load_documented(session)
            print("documented supply chain loaded")
            if not args.documented_only:
                n_parts, n_claims = load_erp(session)
                print(f"ERP layer loaded: {n_parts} parts, {n_claims} part-model claim links")
            nodes, rels = counts(session)
            print("\nnodes:         " + ", ".join(f"{r['label']} {r['n']}" for r in nodes))
            print("relationships: " + ", ".join(f"{r['type']} {r['n']}" for r in rels))
    finally:
        driver.close()


if __name__ == "__main__":
    main()
