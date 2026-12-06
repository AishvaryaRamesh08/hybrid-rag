"""
queries.py - the supply chain questions the graph answers, as named Cypher queries.

One place for the queries, so the analysis report (run_queries.py) and the RAG retriever
(rag/graph_retriever.py) run exactly the same Cypher.
"""

# Every component in a product, its suppliers, raw materials and the material suppliers.
# CONTAINS*1..2 walks product -> module -> cell in one pattern.
PRODUCT_CHAIN = """
MATCH (p:Product {model: $model})-[:CONTAINS*1..2]->(c:Component)
OPTIONAL MATCH (s:Supplier)-[:SUPPLIES]->(c)
OPTIONAL MATCH (c)-[:MADE_FROM]->(m:Material)<-[:SUPPLIES]-(ms:Supplier)
WITH p, c, collect(DISTINCT s.name + ' (tier ' + toString(s.tier) + ', ' + s.supplier_id + ')') AS suppliers,
     collect(DISTINCT m.name + ' from ' + ms.name + ' (tier ' + toString(ms.tier) + ')') AS materials
RETURN p.model AS model, c.part_number AS part_number, c.name AS component, c.kind AS kind,
       suppliers, materials, c.doc AS doc
ORDER BY CASE c.kind WHEN 'module' THEN 0 WHEN 'cell' THEN 1 ELSE 2 END, c.part_number
"""

# Full upstream chains: start at a supplier nobody supplies, follow SUPPLIES_TO to a tier-1.
TIER_CHAINS = """
MATCH path = (top:Supplier)-[:SUPPLIES_TO*1..3]->(t1:Supplier {tier: 1})
WHERE NOT ()-[:SUPPLIES_TO]->(top)
RETURN [n IN nodes(path) | n.name + ' (tier ' + toString(n.tier) + ')'] AS chain,
       [r IN relationships(path) | r.doc][0] AS doc
ORDER BY t1.name, top.name
"""

# Single-source and other rated risks, with affected products, alternates and mitigations.
RISKS = """
MATCH (c:Component)-[r:HAS_RISK]->(s:Supplier)
OPTIONAL MATCH (p:Product)-[:CONTAINS*1..2]->(c)
OPTIONAL MATCH (c)-[a:ALTERNATE_SOURCE]->(alt:Component)<-[:SUPPLIES]-(alt_s:Supplier)
OPTIONAL MATCH (e:ChangeOrder)-[:MITIGATES]->(c)
RETURN c.part_number AS part_number, c.name AS component, r.level AS level, r.kind AS kind,
       s.name AS risk_supplier, s.tier AS tier, r.vulnerability AS vulnerability,
       collect(DISTINCT p.model) AS products, alt.part_number AS alternate, alt_s.name AS alternate_supplier,
       a.status AS alternate_status, e.eco_id AS change_order, e.description AS mitigation, r.doc AS doc
ORDER BY r.rank DESC, c.part_number
"""

# What breaks if one supplier stops: its components (directly, or through the materials it sells),
# every product above them, and whether a second source exists.
SUPPLIER_IMPACT = """
MATCH (s:Supplier) WHERE s.supplier_id = $key OR toLower(s.name) = toLower($key)
MATCH (s)-[:SUPPLIES]->(x)
OPTIONAL MATCH (via:Component)-[:MADE_FROM]->(x)
WITH s, CASE WHEN x:Component THEN x ELSE via END AS c, CASE WHEN x:Material THEN x.name END AS material
WHERE c IS NOT NULL
OPTIONAL MATCH (p:Product)-[:CONTAINS*1..2]->(c)
OPTIONAL MATCH (c)-[a:ALTERNATE_SOURCE]->(alt:Component)<-[:SUPPLIES]-(alt_s:Supplier)
OPTIONAL MATCH (other:Supplier)-[:SUPPLIES]->(c) WHERE other <> s
RETURN s.name AS supplier, s.supplier_id AS supplier_id, s.tier AS tier, c.part_number AS part_number,
       c.name AS component, collect(DISTINCT material) AS via_materials, collect(DISTINCT p.model) AS products,
       collect(DISTINCT other.name) AS other_suppliers, alt.part_number AS alternate, alt_s.name AS alternate_supplier,
       a.status AS alternate_status
ORDER BY c.part_number
"""

# Everything the graph knows about one supplier: role, tier, who it sells to, plant, audits, incidents.
SUPPLIER_PROFILE = """
MATCH (s:Supplier) WHERE s.supplier_id = $key OR toLower(s.name) = toLower($key)
OPTIONAL MATCH (s)-[:SUPPLIES]->(x)
OPTIONAL MATCH (s)-[:SUPPLIES_TO]->(down:Supplier)
OPTIONAL MATCH (up:Supplier)-[:SUPPLIES_TO]->(s)
OPTIONAL MATCH (s)-[:OPERATES]->(pl:Plant)
OPTIONAL MATCH (a:Audit)-[:AUDITED]->(pl)
OPTIONAL MATCH (i:Incident)-[:QUARANTINED]->(s)
RETURN s.supplier_id AS supplier_id, s.name AS supplier, s.tier AS tier, s.role AS role, s.country AS country,
       collect(DISTINCT coalesce(x.part_number, x.name)) AS supplies, collect(DISTINCT down.name) AS sells_to,
       collect(DISTINCT up.name) AS buys_from, collect(DISTINCT pl.name + coalesce(', ' + pl.location, '')) AS plants,
       collect(DISTINCT a.audit_id + ': score ' + toString(a.score) + '/100, ' + a.result + ', ' +
               toString(a.major_nc) + ' major and ' + toString(a.minor_nc) + ' minor non-conformances') AS audits,
       collect(DISTINCT i.incident_id + ' (' + i.date + '): ' + i.action + '; batch ' + i.batch) AS incidents,
       s.doc AS doc
"""

# One component: who makes it, what it is made of, where it is used, risks and second sources.
COMPONENT_PROFILE = """
MATCH (c:Component {part_number: $key})
OPTIONAL MATCH (s:Supplier)-[:SUPPLIES]->(c)
OPTIONAL MATCH (c)-[:MADE_FROM]->(m:Material)<-[:SUPPLIES]-(ms:Supplier)
OPTIONAL MATCH (p:Product)-[:CONTAINS*1..2]->(c)
OPTIONAL MATCH (c)-[r:HAS_RISK]->(rs:Supplier)
OPTIONAL MATCH (c)-[a:ALTERNATE_SOURCE]->(alt:Component)<-[:SUPPLIES]-(alt_s:Supplier)
OPTIONAL MATCH (orig:Component)-[:ALTERNATE_SOURCE]->(c)
RETURN c.part_number AS part_number, c.name AS component, collect(DISTINCT s.name) AS suppliers,
       collect(DISTINCT m.name + ' from ' + ms.name) AS materials, collect(DISTINCT p.model) AS products,
       collect(DISTINCT r.level + ' ' + r.kind + ' risk at ' + rs.name + ': ' + r.vulnerability) AS risks,
       alt.part_number AS alternate, alt_s.name AS alternate_supplier, a.status AS alternate_status,
       orig.part_number AS alternate_for, c.doc AS doc
"""

# Components of one kind (cells, boards ...), with their suppliers: "which suppliers provide cells?"
COMPONENTS_BY_KIND = """
MATCH (c:Component {kind: $kind})
OPTIONAL MATCH (s:Supplier)-[:SUPPLIES]->(c)
OPTIONAL MATCH (p:Product)-[:CONTAINS*1..2]->(c)
OPTIONAL MATCH (orig:Component)-[:ALTERNATE_SOURCE]->(c)
RETURN c.part_number AS part_number, c.name AS component,
       collect(DISTINCT s.name + ' (tier ' + toString(s.tier) + ')') AS suppliers,
       collect(DISTINCT p.model) AS products, orig.part_number AS alternate_for, c.doc AS doc
ORDER BY alternate_for IS NOT NULL, c.part_number
"""

# Materials matching a word (cobalt, lithium ...), who supplies them and which cells use them.
MATERIALS_LIKE = """
MATCH (m:Material) WHERE toLower(m.name) CONTAINS $word
OPTIONAL MATCH (s:Supplier)-[:SUPPLIES]->(m)
OPTIONAL MATCH (c:Component)-[:MADE_FROM]->(m)
OPTIONAL MATCH (p:Product)-[:CONTAINS*1..2]->(c)
RETURN m.name AS material, collect(DISTINCT s.name + ' (tier ' + toString(s.tier) + ')') AS suppliers,
       collect(DISTINCT c.part_number) AS used_in, collect(DISTINCT p.model) AS products, m.doc AS doc
"""

# ERP layer: warranty claims per vendor and product model.
VENDOR_CLAIMS = """
MATCH (v:Vendor)<-[:SUPPLIED_BY]-(part:Part)-[c:CLAIMED_ON]->(pr:Product)
RETURN v.code AS vendor, pr.model AS model, sum(c.claims) AS claims, sum(c.approved) AS approved,
       round(sum(c.amount), 2) AS amount, count(DISTINCT part) AS parts
ORDER BY claims DESC
"""

# ERP layer: manufacturers that reach Gigavolt through exactly one vendor code (a dependency).
SINGLE_VENDOR_MANUFACTURERS = """
MATCH (m:Manufacturer)<-[:MADE_BY]-(p:Part)-[:SUPPLIED_BY]->(v:Vendor)
WITH m, collect(DISTINCT v.code) AS vendors, count(DISTINCT p) AS parts
RETURN m.name AS manufacturer, vendors, parts, size(vendors) = 1 AS single_vendor
ORDER BY size(vendors), parts DESC
"""

# ERP layer: one vendor's catalog parts and their claims.
VENDOR_PROFILE = """
MATCH (v:Vendor {code: $key})<-[:SUPPLIED_BY]-(p:Part)
OPTIONAL MATCH (p)-[c:CLAIMED_ON]->(pr:Product)
WITH v, p, sum(c.claims) AS claims
RETURN v.code AS vendor, count(p) AS parts, sum(claims) AS claims,
       collect(p.name + ' (' + p.part_id + ')')[0..6] AS examples
"""
