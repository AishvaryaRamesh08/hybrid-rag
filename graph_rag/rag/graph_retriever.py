"""
graph_retriever.py - the fourth retrieval source: Neo4j graph traversal for supply chain questions.

How a question reaches the graph
  1. route(): rules read the question (no AI call, like the Milestone 5 router) and pick queries:
       a supplier name or ID      -> supplier profile + what breaks if that supplier stops
       a documented part number   -> component profile (suppliers, materials, risks, second source)
       a product + supply words   -> the product's full chain (components, suppliers, materials)
       risk words                 -> rated single-source risks with alternates and mitigations
       "tier", "upstream" ...     -> the tier-3 -> tier-2 -> tier-1 chains
       "cells", "fuse" ...        -> components of that kind and their suppliers
       "cobalt", "lithium" ...    -> materials, their suppliers and the products that depend on them
       "audit", "quarantine"      -> suppliers with audits or incidents
       ERP codes Supplier-A..E    -> catalog parts and warranty claims for that vendor
  2. run(): the queries run in one Neo4j session; each row becomes one Snippet.

Every snippet is labelled db=neo4j, source=supply_chain and names its source document, so the
Milestone 5 verifier and the Milestone 6 provenance audit treat it like any other evidence. Its
record_id starts with "aggregate:graph:", which the M6 audit already handles as a derived result:
it runs the same retrieval again and compares the text.
"""
import re

import common  # noqa: F401  (path setup)
import queries as Q
import supply_chain_data as D
from hybrid_retrieval import Snippet

MAX_GRAPH_SNIPPETS = 8
DOCUMENTED_MODELS = {p["model"] for p in D.PRODUCTS}
PART_NUMBERS = sorted((c["part_number"] for c in D.COMPONENTS), key=len, reverse=True)

# How people refer to each supplier, besides its ID
ALIASES = {
    "SUP-VCT-01": ("voltaic core", "voltaic"),
    "SUP-SPC-11": ("sinopower",),
    "SUP-LRG-88": ("lithium resources global", "lrg"),
    "SUP-AEX-19": ("apex extrusions",),
    "SUP-AUR-04": ("aura energy", "aura"),
    "SUP-ACT-07": ("apex cell tech", "apex cell"),
    "SUP-KMR-03": ("katanga",),
    "SUP-SDI-09": ("semicon dynamics", "semicon"),
    "SUP-TFS-14": ("thermalflow", "thermalflo"),
    "NorthVolt Nordic AB": ("northvolt",),
    "EVE Energy Corp.": ("eve energy",),
    "Stego Industrial Heating": ("stego",),
    "Eaton Bussmann / Mersen": ("eaton", "bussmann", "mersen"),
}
# Names people use for the documented components, besides their part numbers
COMPONENT_ALIASES = {"prismacell": "CEL-LFP-280", "lfp cell": "CEL-LFP-280", "cobaltmax": "CEL-NMC-065",
                     "nmc cell": "CEL-NMC-065", "nmc pouch": "CEL-NMC-065", "gate drive": "PCB-DRV-3500",
                     "gate driver": "PCB-DRV-3500", "thyristor": "INV-SCR-9901", "enclosure heater": "HTR-CAB-100",
                     "pyrofuse": "ACT-PYRO-1200", "slave bms": "BMS-CAS-LFP"}
KIND_WORDS = {"cell": ("cell", "cells"), "board": ("gate drive", "gate driver", "pcb", "bms board"),
              "power": ("thyristor", "scr"), "protection": ("fuse", "fuses", "pyrofuse"), "thermal": ("heater", "heaters")}
MATERIAL_WORDS = {"cobalt": "cobalt", "lithium": "lithium", "nickel": "nickel", "aluminum": "aluminum",
                  "aluminium": "aluminum", "cathode": "phosphate", "phosphate": "phosphate", "casing": "aluminum"}
SUPPLY_WORDS = ("supplier", "suppliers", "supply", "supplies", "supplied", "vendor", "source", "sourced", "procure",
                "manufactur", "provide", "provides", "made by", "makes")
RISK_WORDS = ("single-source", "single source", "sole source", "sole-source", "risk", "vulnerab", "second source",
              "second-source", "alternate", "alternative", "dependen", "disruption", "shortage")
CHAIN_WORDS = ("tier", "upstream", "traceab", "supply chain", "raw material")
EVENT_WORDS = ("audit", "quarantin", "non-conformance", "nonconformance")
CLAIM_WORDS = ("claim", "claims", "warranty")
VENDOR_RE = re.compile(r"\bsupplier-([a-e])\b", re.I)


def has(text, words):
    return any(re.search(r"(?<![\w-])" + re.escape(w), text) for w in words)


def listing(values, empty="none recorded"):
    values = [v for v in (values or []) if v]
    return ", ".join(values).rstrip(".") if values else empty      # "Corp." must not end a sentence twice


def tier_text(tier):
    return f"tier {tier}" if tier else "tier not stated"


class GraphRetriever:
    def __init__(self):
        self._driver = None

    @property
    def driver(self):
        if self._driver is None:
            from neo4j_store import neo4j_driver
            self._driver = neo4j_driver()
        return self._driver

    # ------------------------------------------------------------------ routing
    def route(self, question, plan):
        """Returns (jobs, reasons). A job is (query name, cypher, params, formatter)."""
        q = question.lower()
        jobs, reasons = [], []

        def add(name, cypher, params, fmt, reason):
            if all(j[0] != name or j[2] != params for j in jobs):
                jobs.append((name, cypher, params, fmt))
            if reason not in reasons:
                reasons.append(reason)

        suppliers = [sid for sid, names in ALIASES.items() if sid.lower() in q or has(q, names)]
        for sid in suppliers:
            add("supplier_profile", Q.SUPPLIER_PROFILE, {"key": sid}, self.fmt_profile, "Neo4j: a named supplier")
            add("supplier_impact", Q.SUPPLIER_IMPACT, {"key": sid}, self.fmt_impact, "Neo4j: a named supplier")
        for pn in PART_NUMBERS:
            if pn.lower() in q:
                add("component", Q.COMPONENT_PROFILE, {"key": pn}, self.fmt_component, "Neo4j: a documented part number")
                q = q.replace(pn.lower(), " ")          # CEL-LFP-280-EV must not also match CEL-LFP-280
        for alias, pn in COMPONENT_ALIASES.items():
            if has(q, (alias,)):
                add("component", Q.COMPONENT_PROFILE, {"key": pn}, self.fmt_component, "Neo4j: a named component")
        supply_intent = has(q, SUPPLY_WORDS) or has(q, CHAIN_WORDS) or plan.wants_supplier
        for model in plan.models:
            if model in DOCUMENTED_MODELS and (supply_intent or has(q, RISK_WORDS)):
                add("product_chain", Q.PRODUCT_CHAIN, {"model": model}, self.fmt_chain,
                    "Neo4j: supply chain of a named product")
        if has(q, RISK_WORDS) and (supply_intent or suppliers or has(q, ("single", "sole"))):
            add("risks", Q.RISKS, {}, self.fmt_risk, "Neo4j: single-source and supply risks")
        if has(q, CHAIN_WORDS):
            add("tier_chains", Q.TIER_CHAINS, {}, self.fmt_tiers, "Neo4j: supplier tier chains")
        if supply_intent:
            for kind, words in KIND_WORDS.items():
                if has(q, words):
                    add("by_kind", Q.COMPONENTS_BY_KIND, {"kind": kind}, self.fmt_kind,
                        "Neo4j: suppliers of a kind of component")
        for word, match in MATERIAL_WORDS.items():
            if has(q, (word,)) and (supply_intent or has(q, RISK_WORDS)):
                add("materials", Q.MATERIALS_LIKE, {"word": match}, self.fmt_material,
                    "Neo4j: raw materials and who supplies them")
        if has(q, EVENT_WORDS) and not suppliers:
            for sid in ("SUP-SPC-11", "SUP-ACT-07"):        # the suppliers with audits or incidents on record
                add("supplier_profile", Q.SUPPLIER_PROFILE, {"key": sid}, self.fmt_profile,
                    "Neo4j: supplier audits and quarantines")
        for letter in sorted(set(m.lower() for m in VENDOR_RE.findall(q))):
            add("vendor", Q.VENDOR_PROFILE, {"key": f"Supplier-{letter.upper()}"}, self.fmt_vendor,
                "Neo4j: ERP vendor code")
        if (VENDOR_RE.search(q) or has(q, ("vendor", "supplier"))) and has(q, CLAIM_WORDS):
            add("vendor_claims", Q.VENDOR_CLAIMS, {}, self.fmt_vendor_claims, "Neo4j: warranty claims by vendor")
        return jobs, reasons

    # ------------------------------------------------------------------ running
    def run(self, jobs):
        snippets = []
        with self.driver.session() as session:
            for name, cypher, params, fmt in jobs:
                rows = session.run(cypher, **params).data()
                snippets += fmt(name, params, rows)
        return snippets[:MAX_GRAPH_SNIPPETS]

    @staticmethod
    def snippet(name, key, text):
        return Snippet("neo4j", "supply_chain", f"aggregate:graph:{name}:{key}", text)

    # ------------------------------------------------------------------ rows -> evidence text
    def fmt_chain(self, name, params, rows):
        out = []
        for r in rows:
            out.append(self.snippet(name, f"{r['model']}:{r['part_number']}",
                       f"The {r['model']} contains {r['part_number']} ({r['component']}). "
                       f"Supplied by: {listing(r['suppliers'])}. Raw materials: {listing(r['materials'])}. "
                       f"Source document: {r['doc']}."))
        return out

    def fmt_tiers(self, name, params, rows):
        if not rows:
            return []
        chains = "; ".join(" -> ".join(r["chain"]) for r in rows)
        return [self.snippet(name, "all", f"Supplier tier chains, upstream to downstream: {chains}. "
                                          f"Source document: {rows[0]['doc']}.")]

    def fmt_risk(self, name, params, rows):
        out = []
        for r in rows:
            second = (f"Second source: {r['alternate']} from {r['alternate_supplier']} ({r['alternate_status']})."
                      if r["alternate"] else "No second source is recorded.")
            fix = f" Mitigation: change order {r['change_order']}, {r['mitigation']}." if r["change_order"] else ""
            out.append(self.snippet(name, r["part_number"],
                       f"{r['level']} {r['kind']} risk on {r['part_number']} ({r['component']}), used in "
                       f"{listing(r['products'], 'no product recorded')}: {r['vulnerability']}. The risk sits with "
                       f"{r['risk_supplier']} ({tier_text(r['tier'])}). {second}{fix} Source document: {r['doc']}."))
        return out

    def fmt_impact(self, name, params, rows):
        if not rows:
            return []
        first = rows[0]
        parts = []
        for r in rows:
            via = f" through {listing(r['via_materials'])}" if r["via_materials"] else ""
            other = f"; other suppliers: {listing(r['other_suppliers'])}" if r["other_suppliers"] else "; no other supplier recorded"
            alt = (f"; second source {r['alternate']} from {r['alternate_supplier']} ({r['alternate_status']})"
                   if r["alternate"] else "")
            parts.append(f"{r['part_number']} ({r['component']}){via}, used in "
                         f"{listing(r['products'], 'no product recorded')}{other}{alt}")
        return [self.snippet(name, first["supplier_id"],
                f"If {first['supplier']} ({first['supplier_id']}, {tier_text(first['tier'])}) stopped supplying, "
                f"these components would be affected: " + " | ".join(parts) + ". Source: supply chain graph.")]

    def fmt_profile(self, name, params, rows):
        out = []
        for r in rows:
            country = f", based in {r['country']}" if r["country"] else ""
            text = (f"{r['supplier']} ({r['supplier_id']}) is a {tier_text(r['tier'])} supplier: {r['role']}{country}. "
                    f"Supplies: {listing(r['supplies'])}. Sells to: {listing(r['sells_to'], 'Gigavolt directly')}. "
                    f"Buys from: {listing(r['buys_from'])}.")
            if r["plants"]:
                text += f" Plants: {listing(r['plants'])}."
            if r["audits"]:
                text += f" Audits: {listing(r['audits'])}."
            if r["incidents"]:
                text += f" Incidents: {listing(r['incidents'])}."
            out.append(self.snippet(name, r["supplier_id"], text + f" Source document: {r['doc']}."))
        return out

    def fmt_component(self, name, params, rows):
        out = []
        for r in rows:
            text = (f"{r['part_number']} ({r['component']}) is supplied by {listing(r['suppliers'])} and used in "
                    f"{listing(r['products'], 'no product recorded')}. Materials: {listing(r['materials'])}. "
                    f"Risks: {listing(r['risks'])}.")
            if r["alternate"]:
                text += f" Second source: {r['alternate']} from {r['alternate_supplier']} ({r['alternate_status']})."
            if r["alternate_for"]:
                text += f" It is the second source for {r['alternate_for']}."
            out.append(self.snippet(name, r["part_number"], text + f" Source document: {r['doc']}."))
        return out

    def fmt_kind(self, name, params, rows):
        out = []
        for r in rows:
            role = f" (second source for {r['alternate_for']})" if r["alternate_for"] else ""
            out.append(self.snippet(name, r["part_number"],
                       f"{r['part_number']} ({r['component']}){role} is supplied by {listing(r['suppliers'])} and used in "
                       f"{listing(r['products'], 'no product recorded')}. Source document: {r['doc']}."))
        return out

    def fmt_material(self, name, params, rows):
        return [self.snippet(name, r["material"],
                f"{r['material']} is supplied by {listing(r['suppliers'])}, used in {listing(r['used_in'])}, which go "
                f"into {listing(r['products'], 'no product recorded')}. Source document: {r['doc']}.") for r in rows]

    def fmt_vendor(self, name, params, rows):
        return [self.snippet(name, r["vendor"],
                f"ERP vendor code {r['vendor']} supplies {r['parts']} catalog parts with {r['claims']} warranty claims, "
                f"e.g. {listing(r['examples'])}. ERP vendor names are anonymized codes. Source: mariadb.parts_inventory "
                f"and mariadb.warranty_claims, loaded into the graph.") for r in rows]

    def fmt_vendor_claims(self, name, params, rows):
        if not rows:
            return []
        lines = "; ".join(f"{r['vendor']} on {r['model']}: {r['claims']} claims ({r['approved']} approved, "
                          f"{r['amount']} claimed)" for r in rows[:10])
        return [self.snippet(name, "top", f"Warranty claims by ERP vendor and product model, most first: {lines}. "
                                          "Source: mariadb.warranty_claims, loaded into the graph.")]
