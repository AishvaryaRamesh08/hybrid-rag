"""
supply_chain_data.py - the documented Gigavolt supplier network, as data.

Every fact below is taken from a project document; nothing is invented. Each relationship carries
`doc`, the document it came from, so a graph answer can cite its source like any other evidence.

    GV-SUP-REP-401  Supply Chain Integration Brief (tier-1 to tier-3 traceability matrix)
    GV-SUP-REP-409  Supply Chain Risk Assessment (single-source dependencies, alternates)
    GV-SUP-AUD-502  Supplier Quality Audit of SinoPower Cell Foundry (plant, score, findings)
    GV-INC-2024-088 Field incident report (Apex Cell Tech batch, supplier quarantine)
    GV-SPEC-CELL-LFP-08 / GV-SPEC-CELL-NMC-65 / GV-SPEC-FUSE-PYRO-04  component datasheets

Not in any document, so not in the graph: Gigavolt's own assembly plants, country of origin for
most suppliers, and the link between documented part numbers (CEL-LFP-280 ...) and ERP catalog
IDs (PRT-2001 ...). The ERP catalog is loaded as its own layer (load_graph.py) from MariaDB.
"""

PRODUCTS = [
    {"model": "X-7000", "name": "Megapack X-7000"},
    {"model": "G-3500", "name": "PowerStation G-3500"},
    {"model": "C-1200", "name": "CompactGrid C-1200"},
]

# kind: module (a finished subsystem), cell, board, power, protection, thermal
COMPONENTS = [
    {"part_number": "MOD-LFP-X7", "name": "LFP finished module subsystem (48V sub-modules)", "kind": "module", "doc": "GV-SUP-REP-401"},
    {"part_number": "MOD-NMC-24V", "name": "NMC finished pack subsystem (24V pouch modules)", "kind": "module", "doc": "GV-SUP-REP-401"},
    {"part_number": "BMS-CAS-LFP", "name": "Slave BMS board", "kind": "board", "doc": "GV-SUP-REP-401"},
    {"part_number": "CEL-LFP-280", "name": "Prismacell 280Ah LFP prismatic cell", "kind": "cell", "doc": "GV-SPEC-CELL-LFP-08"},
    {"part_number": "CEL-NMC-065", "name": "CobaltMax 65Ah NMC pouch cell", "kind": "cell", "doc": "GV-SPEC-CELL-NMC-65"},
    {"part_number": "PCB-DRV-3500", "name": "Inverter gate drive card", "kind": "board", "doc": "GV-SUP-REP-401"},
    {"part_number": "INV-SCR-9901", "name": "SCR thyristor pack", "kind": "power", "doc": "GV-SUP-REP-401"},
    {"part_number": "HTR-CAB-100", "name": "PTC enclosure heater", "kind": "thermal", "doc": "GV-SUP-REP-409"},
    {"part_number": "FUS-FAST-600A", "name": "Fast-acting semiconductor DC fuse 600A", "kind": "protection", "doc": "GV-SPEC-FUSE-PYRO-04"},
    {"part_number": "ACT-PYRO-1200", "name": "High-voltage pyrofuse", "kind": "protection", "doc": "GV-SPEC-FUSE-PYRO-04"},
    # qualified or candidate second sources (GV-SUP-REP-409)
    {"part_number": "CEL-NMC-066-ALT", "name": "Alternate NMC pouch cell", "kind": "cell", "doc": "GV-SUP-REP-409"},
    {"part_number": "CEL-LFP-280-EV", "name": "Alternate LFP prismatic cell", "kind": "cell", "doc": "GV-SUP-REP-409"},
    {"part_number": "HTR-IND-150", "name": "Alternate enclosure heater", "kind": "thermal", "doc": "GV-SUP-REP-409"},
]

MATERIALS = [
    {"name": "Lithium iron phosphate powder (LiFePO4)", "doc": "GV-SUP-REP-401"},
    {"name": "Lithium carbonate precursor", "doc": "GV-SUP-REP-401"},
    {"name": "Prismatic aluminum can housings", "doc": "GV-SUP-REP-401"},
    {"name": "Bursting vent membranes", "doc": "GV-SUP-REP-401"},
    {"name": "Cobalt sulfate", "doc": "GV-SUP-REP-401"},
    {"name": "Nickel sulfate hexahydrate", "doc": "GV-SUP-REP-401"},
]

# tier: 1 sells to Gigavolt, 2 sells to a tier-1, 3 sells raw material to a tier-2; 0 = not stated
SUPPLIERS = [
    {"supplier_id": "SUP-VCT-01", "name": "Voltaic Core Technologies", "tier": 1, "role": "Battery integrator", "doc": "GV-SUP-REP-401"},
    {"supplier_id": "SUP-SPC-11", "name": "SinoPower Cell Foundry", "tier": 2, "role": "Cell manufacturer", "doc": "GV-SUP-REP-401"},
    {"supplier_id": "SUP-LRG-88", "name": "Lithium Resources Global (LRG)", "tier": 3, "role": "Cathode precursor supplier", "doc": "GV-SUP-REP-401"},
    {"supplier_id": "SUP-AEX-19", "name": "Apex Extrusions Corp.", "tier": 3, "role": "Aluminum casing supplier", "doc": "GV-SUP-REP-401"},
    {"supplier_id": "SUP-AUR-04", "name": "Aura Energy Storage Ltd.", "tier": 1, "role": "Pack supplier", "doc": "GV-SUP-REP-401"},
    {"supplier_id": "SUP-ACT-07", "name": "Apex Cell Tech Corp", "tier": 2, "role": "Pouch cell fabricator", "doc": "GV-SUP-REP-401"},
    {"supplier_id": "SUP-KMR-03", "name": "Katanga Cobalt & Mineral Refining", "tier": 3, "role": "Active material supplier", "country": "DRC", "doc": "GV-SUP-REP-401"},
    {"supplier_id": "SUP-SDI-09", "name": "Semicon Dynamics Inc.", "tier": 1, "role": "Inverter and gate driver assemblies", "doc": "GV-SUP-REP-401"},
    {"supplier_id": "SUP-TFS-14", "name": "ThermalFlow Systems", "tier": 1, "role": "Enclosure heater supplier", "doc": "GV-SUP-REP-409"},
    # documents name these companies but give them no supplier ID: the name is the key
    {"supplier_id": "NorthVolt Nordic AB", "name": "NorthVolt Nordic AB", "tier": 0, "role": "Candidate second source (cells)", "doc": "GV-SUP-REP-409"},
    {"supplier_id": "EVE Energy Corp.", "name": "EVE Energy Corp.", "tier": 0, "role": "Qualified second source (cells)", "doc": "GV-SUP-REP-409"},
    {"supplier_id": "Stego Industrial Heating", "name": "Stego Industrial Heating", "tier": 0, "role": "Second source (heaters)", "doc": "GV-SUP-REP-409"},
    {"supplier_id": "Eaton Bussmann / Mersen", "name": "Eaton Bussmann / Mersen", "tier": 1, "role": "Qualified fuse vendor", "doc": "GV-SPEC-FUSE-PYRO-04"},
]

# (product, component, doc): the product is built from the component
PRODUCT_CONTAINS = [
    ("X-7000", "MOD-LFP-X7", "GV-SUP-REP-401"),
    ("G-3500", "MOD-NMC-24V", "GV-SUP-REP-401"),
    ("G-3500", "PCB-DRV-3500", "GV-SUP-REP-401"),
    ("G-3500", "INV-SCR-9901", "GV-SUP-REP-401"),
    ("X-7000", "FUS-FAST-600A", "GV-SPEC-FUSE-PYRO-04"),
    ("G-3500", "FUS-FAST-600A", "GV-SPEC-FUSE-PYRO-04"),
    ("C-1200", "FUS-FAST-600A", "GV-SPEC-FUSE-PYRO-04"),
    ("X-7000", "ACT-PYRO-1200", "GV-SPEC-FUSE-PYRO-04"),
]

# (assembly, part, doc): a module is built from these parts
COMPONENT_CONTAINS = [
    ("MOD-LFP-X7", "CEL-LFP-280", "GV-SUP-REP-401"),
    ("MOD-LFP-X7", "BMS-CAS-LFP", "GV-SUP-REP-401"),
    ("MOD-NMC-24V", "CEL-NMC-065", "GV-SUP-REP-401"),
]

# (component, material, doc)
MADE_FROM = [
    ("CEL-LFP-280", "Lithium iron phosphate powder (LiFePO4)", "GV-SUP-REP-401"),
    ("CEL-LFP-280", "Lithium carbonate precursor", "GV-SUP-REP-401"),
    ("CEL-LFP-280", "Prismatic aluminum can housings", "GV-SUP-REP-401"),
    ("CEL-LFP-280", "Bursting vent membranes", "GV-SUP-REP-401"),
    ("CEL-NMC-065", "Cobalt sulfate", "GV-SUP-REP-401"),
    ("CEL-NMC-065", "Nickel sulfate hexahydrate", "GV-SUP-REP-401"),
]

# (supplier, component part number or material name, target label, doc)
SUPPLIES = [
    ("SUP-VCT-01", "MOD-LFP-X7", "Component", "GV-SUP-REP-401"),
    ("SUP-VCT-01", "BMS-CAS-LFP", "Component", "GV-SUP-REP-401"),
    ("SUP-VCT-01", "CEL-LFP-280", "Component", "GV-SPEC-CELL-LFP-08"),   # "manufactured under contract by" VCT
    ("SUP-SPC-11", "CEL-LFP-280", "Component", "GV-SUP-REP-401"),
    ("SUP-LRG-88", "Lithium iron phosphate powder (LiFePO4)", "Material", "GV-SUP-REP-401"),
    ("SUP-LRG-88", "Lithium carbonate precursor", "Material", "GV-SUP-REP-401"),
    ("SUP-AEX-19", "Prismatic aluminum can housings", "Material", "GV-SUP-REP-401"),
    ("SUP-AEX-19", "Bursting vent membranes", "Material", "GV-SUP-REP-401"),
    ("SUP-AUR-04", "MOD-NMC-24V", "Component", "GV-SUP-REP-401"),
    ("SUP-AUR-04", "CEL-NMC-065", "Component", "GV-SPEC-CELL-NMC-65"),  # "fabricated by" AUR
    ("SUP-ACT-07", "CEL-NMC-065", "Component", "GV-SUP-REP-401"),
    ("SUP-KMR-03", "Cobalt sulfate", "Material", "GV-SUP-REP-401"),
    ("SUP-KMR-03", "Nickel sulfate hexahydrate", "Material", "GV-SUP-REP-401"),
    ("SUP-SDI-09", "PCB-DRV-3500", "Component", "GV-SUP-REP-401"),
    ("SUP-SDI-09", "INV-SCR-9901", "Component", "GV-SUP-REP-401"),
    ("SUP-TFS-14", "HTR-CAB-100", "Component", "GV-SUP-REP-409"),
    ("Eaton Bussmann / Mersen", "FUS-FAST-600A", "Component", "GV-SPEC-FUSE-PYRO-04"),
    ("NorthVolt Nordic AB", "CEL-NMC-066-ALT", "Component", "GV-SUP-REP-409"),
    ("EVE Energy Corp.", "CEL-LFP-280-EV", "Component", "GV-SUP-REP-409"),
    ("Stego Industrial Heating", "HTR-IND-150", "Component", "GV-SUP-REP-409"),
]

# (from supplier, to supplier, doc): the tier chain, upstream to downstream
SUPPLIES_TO = [
    ("SUP-SPC-11", "SUP-VCT-01", "GV-SUP-REP-401"),
    ("SUP-LRG-88", "SUP-SPC-11", "GV-SUP-REP-401"),
    ("SUP-AEX-19", "SUP-SPC-11", "GV-SUP-REP-401"),
    ("SUP-ACT-07", "SUP-AUR-04", "GV-SUP-REP-401"),
    ("SUP-KMR-03", "SUP-ACT-07", "GV-SUP-REP-401"),
]

# (component, alternate, status, doc)
ALTERNATES = [
    ("CEL-NMC-065", "CEL-NMC-066-ALT", "undergoing cycling trials", "GV-SUP-REP-409"),
    ("CEL-LFP-280", "CEL-LFP-280-EV", "ISO 9001 certified", "GV-SUP-REP-409"),
    ("HTR-CAB-100", "HTR-IND-150", "drop-in compatible", "GV-SUP-REP-409"),
]

# (component, supplier the risk sits with, level, kind, vulnerability, doc)
RISKS = [
    ("CEL-NMC-065", "SUP-KMR-03", "High", "single source",
     "Tier-3 raw cobalt refined solely by Katanga Cobalt & Mineral Refining in DRC; geopolitical supply disruption risk", "GV-SUP-REP-409"),
    ("CEL-LFP-280", "SUP-AEX-19", "Medium", "regional concentration",
     "Single-region concentration of cell casing extrusions via Apex Extrusions", "GV-SUP-REP-409"),
    ("PCB-DRV-3500", "SUP-SDI-09", "Critical", "single source",
     "Sole-source custom ASIC gate driver chip with 26-week foundry lead time", "GV-SUP-REP-409"),
    ("HTR-CAB-100", "SUP-TFS-14", "Low", "quality",
     "High MTBF failure rate during extreme freeze events", "GV-SUP-REP-409"),
]

# (change order, component, description, doc): engineering mitigation where no second source exists
MITIGATIONS = [
    ("ECO-2025-004", "PCB-DRV-3500", "Redesign to use discrete automotive-grade microcontrollers", "GV-SUP-REP-409"),
]

PLANTS = [
    {"plant_id": "SPC-PLANT-2", "name": "SinoPower Plant 2", "location": "High-Tech Industrial Park, Hefei, Anhui Province",
     "supplier_id": "SUP-SPC-11", "doc": "GV-SUP-AUD-502"},
    {"plant_id": "ACT-POUCH-PLANT", "name": "Apex Cell Tech pouch cell plant", "location": None,
     "supplier_id": "SUP-ACT-07", "doc": "GV-INC-2024-088"},
]

AUDITS = [
    {"audit_id": "AUD-2024-SPC-02", "plant_id": "SPC-PLANT-2", "component": "CEL-LFP-280", "score": 82,
     "result": "Conditional Pass", "major_nc": 2, "minor_nc": 3, "dates": "2024-09-11 to 2024-09-13",
     "doc": "GV-SUP-AUD-502"},
]

INCIDENTS = [
    {"incident_id": "INC-2024-088", "date": "2024-08-14", "product": "G-3500", "unit": "SN-G35-0142",
     "summary": "Cell thermal runaway; copper burr contamination from electrode calendering at the tier-2 pouch cell plant",
     "batch": "LOT-ACT-2024-03A", "supplier_id": "SUP-ACT-07", "plant_id": "ACT-POUCH-PLANT",
     "action": "Supplier placed on provisional quarantine; warranty recall for modules using the batch",
     "doc": "GV-INC-2024-088"},
]
