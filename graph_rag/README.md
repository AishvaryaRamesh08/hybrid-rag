# Graph RAG: adding the Neo4j supply chain graph to the Milestone 6 system

The Milestone 5 brief asked for a supply chain graph in Neo4j. It was left out at the time, so supplier questions were answered from PDFs and anonymized ERP codes only. This folder adds it as a **fourth retrieval source** next to MariaDB, ChromaDB and MongoDB.

**Milestone 6 is not changed.** Nothing in `automation/` or `/opt/gigavolt/m6` is edited. This folder imports M6's code read-only and builds on top of it, so you can install it, try it, and remove it without affecting anything that already works.

Everything below happens on the **EC2 instance**. Nothing is installed on your Mac.

---

## Contents

1. [What you will have at the end](#1-what-you-will-have-at-the-end)
2. [How the graph is built](#2-how-the-graph-is-built)
3. [How the graph becomes a RAG source](#3-how-the-graph-becomes-a-rag-source)
4. [Files in this folder](#4-files-in-this-folder)
5. [Step-by-step setup on EC2](#5-step-by-step-setup-on-ec2) (about 30 minutes)
6. [Running it after Milestone 6, day to day](#6-running-it-after-milestone-6-day-to-day)
7. [Troubleshooting](#7-troubleshooting)
8. [Removing it](#8-removing-it)
9. [Design decisions](#9-design-decisions)

---

## 1. What you will have at the end

- Neo4j Community running on the same EC2 instance, reachable only from the instance itself.
- A graph of about **210 nodes** in two layers:
  - **Documented supply chain** (40 nodes): products, modules, cells, raw materials, tier-1 to tier-3 suppliers, second sources, single-source risks, a supplier plant, an audit, and an incident with a quarantine. Every fact comes from a project PDF, and every relationship records which one.
  - **ERP catalog** (about 170 nodes): the 150 parts from `parts_inventory`, their 5 vendor codes and 10 manufacturers, and warranty claims per part and product model.
- A graph RAG pipeline: M6's pipeline plus graph traversal, with the same verifier, citations and provenance audit.
- A sync timer that keeps the graph's ERP layer up to date after each M6 pipeline run.
- Two reports: `results/graph_queries.md` (the Cypher analysis) and `results/graph_eval.md` (M6 vs graph RAG on 12 supply chain questions).

---

## 2. How the graph is built

### 2.1 Where the data comes from

| Source | What it contributes |
|---|---|
| `GV-SUP-REP-401` Supply Chain Integration Brief | The tier-1 → tier-2 → tier-3 chains for the X-7000 and G-3500, with supplier IDs, components and raw materials |
| `GV-SUP-REP-409` Supply Chain Risk Assessment | Risk level and vulnerability per component, second-source alternatives, the ECO-2025-004 redesign |
| `GV-SUP-AUD-502` Supplier Quality Audit | SinoPower Plant 2 in Hefei, audit score 82/100, non-conformances |
| `GV-INC-2024-088` Field incident report | Apex Cell Tech batch LOT-ACT-2024-03A, supplier quarantine |
| Cell and fuse datasheets | Which tier-1 supplier makes or sells each cell, which products use the fuses |
| MariaDB `parts_inventory`, `warranty_claims`, `equipment_units` | The ERP catalog layer and its claims per product model |

The PDFs were read and their facts written into `graph/supply_chain_data.py` as plain Python lists, each with its source document. Nothing was invented: Gigavolt's own assembly plants, for example, are not described in any document, so they are not in the graph.

### 2.2 The graph model

```
                        (:Product  X-7000 / G-3500 / C-1200 / X-3000 ...)
                               │ CONTAINS
                               ▼
(:Supplier tier 1) ─SUPPLIES─▶ (:Component kind=module) ─CONTAINS─▶ (:Component kind=cell)
        ▲                                                                │ MADE_FROM
        │ SUPPLIES_TO                                                    ▼
(:Supplier tier 2) ─SUPPLIES────────────────────────────────────────▶ (cell)   (:Material)
        ▲                                                                         ▲
        │ SUPPLIES_TO                                                             │ SUPPLIES
(:Supplier tier 3) ───────────────────────────────────────────────────────────────┘

(:Component) ─HAS_RISK {level, kind, vulnerability}─▶ (:Supplier)
(:Component) ─ALTERNATE_SOURCE {status}─▶ (:Component) ◀─SUPPLIES─ (:Supplier second source)
(:ChangeOrder) ─MITIGATES─▶ (:Component)
(:Supplier) ─OPERATES─▶ (:Plant) ◀─AUDITED─ (:Audit) ─COVERS─▶ (:Component)
(:Incident) ─QUARANTINED─▶ (:Supplier),  (:Incident) ─TRACED_TO─▶ (:Plant),  (:Incident) ─OCCURRED_ON─▶ (:Product)

ERP layer
(:Part) ─SUPPLIED_BY─▶ (:Vendor  Supplier-A..E)
(:Part) ─MADE_BY─▶ (:Manufacturer)
(:Part) ─CLAIMED_ON {claims, approved, amount}─▶ (:Product)
```

- **Every relationship has a `doc` property**: the document or table it came from. That is what lets a graph answer cite a source.
- **The two layers meet at `:Product`.** The X-7000 node carries both its documented supply chain and its ERP warranty claims.
- **Single-source risk** is a `HAS_RISK` relationship pointing at the supplier where the risk sits, with a level (Critical, High, Medium, Low) and a kind (single source, regional concentration, quality).

### 2.3 The build steps, in order

1. **Constraints and indexes** (`load_graph.py`, `SCHEMA`): a uniqueness constraint for each node type's key (for example `Supplier.supplier_id`), so repeated loads never create duplicates, plus indexes on supplier name and part category.
2. **Documented network** (`DOCUMENTED`): 15 `UNWIND … MERGE` statements, nodes first, then relationships.
3. **ERP layer** (`ERP_WRITES`): parts, vendors and manufacturers from `parts_inventory`; claims aggregated per part and product model with one SQL `GROUP BY`, then merged as `CLAIMED_ON` relationships.
4. **Analysis queries** (`queries.py`, run by `run_queries.py`): product chains, tier chains, risks, "what breaks if this supplier stops", supplier profiles, and ERP claims by vendor.
5. **Sync** (`sync_graph.py`): fingerprints the ERP tables and reloads the ERP layer only when they changed.

Every write is a `MERGE`, so each step can run again safely.

---

## 3. How the graph becomes a RAG source

```
Question ─▶ M5 router ─┬─▶ MariaDB  ┐
                       ├─▶ ChromaDB ├─ in parallel ─▶ context (graph first) ─▶ Gemini ─▶ M5 verifier ─▶ cited answer
                       ├─▶ MongoDB  │
                       └─▶ Neo4j ───┘  (only when the question is about the supply chain)
```

1. **Route** (`rag/graph_retriever.py`, `route()`): rules, with no AI call, decide whether the question needs the graph and which queries:

   | The question mentions | Graph queries |
   |---|---|
   | A supplier (name or ID, e.g. "SinoPower", "SUP-KMR-03") | Supplier profile, and what breaks if that supplier stops |
   | A part number or component name ("CEL-LFP-280", "Prismacell", "gate drive") | Component profile |
   | A product plus supply words ("suppliers for the G-3500") | The product's full chain |
   | Risk words ("single-source", "second source", "dependency") | Rated risks with alternates and mitigations |
   | "tier", "upstream", "raw material" | Tier-3 → tier-2 → tier-1 chains |
   | "cells", "fuse", "heater" plus supply words | Components of that kind and their suppliers |
   | "cobalt", "lithium", "nickel" ... | Materials, their suppliers and the products depending on them |
   | "audit", "quarantine" | Suppliers with audits or incidents |
   | An ERP code ("Supplier-C") or vendor plus claims | Vendor catalog and warranty claims |

   Questions about units, claims, telemetry or manuals skip the graph and behave exactly as in M6.
2. **Retrieve** (`rag/graph_rag.py`, `GraphHybridRetriever`): the graph queries run in parallel with M6's three stores. Each result row becomes one evidence snippet, for example:
   > Critical single source risk on PCB-DRV-3500 (Inverter gate drive card), used in G-3500: Sole-source custom ASIC gate driver chip with 26-week foundry lead time. The risk sits with Semicon Dynamics Inc. (tier 1). No second source is recorded. Mitigation: change order ECO-2025-004, Redesign to use discrete automotive-grade microcontrollers. Source document: GV-SUP-REP-409.
3. **Assemble** (`assemble_with_graph`): graph evidence leads, two graph snippets for each other snippet, so documents and ERP records still appear. With no graph evidence it calls M6's assembly unchanged.
4. **Answer and verify**: M6's own code. Gemini cites `[S1]`, and the verifier checks every number, ID and date against the cited snippet.
5. **Audit**: graph snippets have IDs starting with `aggregate:graph:`. M6's provenance audit already treats that prefix as a derived result: it runs the retrieval again and compares the text. `bench/graph_eval.py` passes it the graph-aware retriever.
6. **If Neo4j is down**, the graph source returns an error and the other three stores still answer, as in M6.

---

## 4. Files in this folder

| File | What it does |
|---|---|
| `common.py` | Puts M6 and the M4/M5 modules on the import path (read-only), and sends graph RAG answers to their own audit log, `logs/graph_rag_audit.jsonl` |
| `requirements.txt` | The Neo4j Python driver |
| `graph/supply_chain_data.py` | The documented supply chain as data, each fact with its source document |
| `graph/neo4j_store.py` | Opens the Neo4j connection with M6's retry and backoff |
| `graph/load_graph.py` | Creates the constraints and loads both layers (idempotent) |
| `graph/queries.py` | The named Cypher queries, shared by the report and the retriever |
| `graph/run_queries.py` | Runs the analysis queries and writes `results/graph_queries.md` |
| `graph/sync_graph.py` | Refreshes the ERP layer when MariaDB changed |
| `rag/graph_retriever.py` | Routing rules, Cypher calls, and row-to-evidence text |
| `rag/graph_rag.py` | M6's retriever and pipeline with the graph added |
| `rag/ask_graph.py` | Command line: ask a question, optionally compared with plain M6 |
| `bench/graph_questions.json` | 12 supply chain questions with expected facts |
| `bench/graph_eval.py` | M6 vs graph RAG on those questions, plus the provenance audit |
| `ops/deploy_graph.sh` | Copies this folder from your Mac to EC2 |
| `ops/install_neo4j.sh` | Installs Java and Neo4j, sets memory, security and the password |
| `ops/setup_graph.sh` | Installs the driver, builds the graph, runs the queries, enables the sync timer |
| `ops/graph-sync.service`, `ops/graph-sync.timer` | Run the sync every 10 minutes |

---

## 5. Step-by-step setup on EC2

Commands marked **Mac** run in the Terminal app on your Mac. Commands marked **EC2** run on the instance, after you connect in step 5.2.

### 5.1 Start the lab and find the instance's address

1. Start your AWS lab and open the EC2 console.
2. Select the instance (ID `i-01066cf87c7306b96`) and make sure its state is **Running**.
3. Copy its **Public IPv4 address**. It changes every time the lab restarts. Below it is written `<IP>`: replace it with your address everywhere.

### 5.2 Connect from your Mac

**Mac:**
```bash
cd <your clone of this repository>
```
```bash
chmod 400 ~/Downloads/labsuser.pem
```
```bash
ssh -i ~/Downloads/labsuser.pem ubuntu@<IP>
```
- If it asks "Are you sure you want to continue connecting", type `yes`.
- You should see a prompt like `ubuntu@ip-172-31-28-188:~$`.
- Type `exit` to come back to your Mac.

If it times out, the lab is not running, or the IP changed (step 5.1).

### 5.3 Check that Milestone 6 is healthy (EC2)

```bash
systemctl is-active mariadb mongod gigavolt-pipeline.timer
```
All three lines should say `active`.
```bash
free -m
```
Look at the `available` column on the `Mem:` line. You want at least 1,200 MB free for Neo4j. If it is lower, see [Troubleshooting](#7-troubleshooting).
```bash
df -h /
```
You need at least 2 GB free. Neo4j and Java take about 700 MB.

Then `exit` back to your Mac.

### 5.4 Copy this folder to EC2 (Mac)

```bash
bash graph_rag/ops/deploy_graph.sh ~/Downloads/labsuser.pem ubuntu@<IP>   # from the repository root
```
It prints `Deployed to /opt/gigavolt/graph_rag`. M6 in `/opt/gigavolt/m6` is not touched.

### 5.5 Choose a Neo4j password and add it to config.env (EC2)

```bash
ssh -i ~/Downloads/labsuser.pem ubuntu@<IP>
```
```bash
nano /opt/gigavolt/config.env
```
Go to the end of the file with the arrow keys and add these three lines:
```
NEO4J_URI=bolt://127.0.0.1:7687
NEO4J_USER=neo4j
NEO4J_PASSWORD=ChooseAStrongPassword123
```
- Replace `ChooseAStrongPassword123` with your own password: **at least 8 characters, letters and digits only** (no quotes, spaces, `$` or `#`, which shell files treat specially).
- Save with `Ctrl+O`, then `Enter`. Exit with `Ctrl+X`.
- This file already holds your Gemini key. It is never copied to GitHub.

Check it:
```bash
grep -c NEO4J /opt/gigavolt/config.env
```
It should print `3`.

### 5.6 Install Neo4j (EC2, about 5 minutes)

```bash
sudo bash /opt/gigavolt/graph_rag/ops/install_neo4j.sh
```
What each of its 6 steps does:

| Step | What happens | What you should see |
|---|---|---|
| 1/6 | Installs Java 21 (Neo4j runs on the JVM) | `openjdk version "21…"` |
| 2/6 | Adds Neo4j's signed apt repository | no errors |
| 3/6 | Installs Neo4j Community | `neo4j 2025.x` or newer |
| 4/6 | Sets memory (512 MB heap, 256 MB page cache) and makes Neo4j listen on `127.0.0.1` only | the four `server.` lines |
| 5/6 | Sets your password from `config.env` | `Changed password for user 'neo4j'` |
| 6/6 | Starts Neo4j, enables it at boot, connects with your password | `Neo4j is up …`, then a table with `Neo4j Kernel` and `community` |

If it stops with an error, the message says what to check. See also [Troubleshooting](#7-troubleshooting).

### 5.7 Build the graph (EC2, about 1 minute)

Load Milestone 6's environment first. It activates Python and reads `config.env`, including the new Neo4j lines:
```bash
source /opt/gigavolt/m6/ops/env.sh
```
```bash
cd /opt/gigavolt/graph_rag
```
```bash
bash ops/setup_graph.sh
```
What its 5 steps do:

| Step | What happens | What you should see |
|---|---|---|
| 1/5 | Installs the Neo4j Python driver | `neo4j driver 5.x` or newer |
| 2/5 | `load_graph.py`: constraints, documented network, ERP layer | `ERP layer loaded: 150 parts, …`, then node and relationship counts |
| 3/5 | `run_queries.py`: the analysis queries | 12 lines with row counts and milliseconds, then `wrote …/results/graph_queries.md` |
| 4/5 | `sync_graph.py --force`: records the ERP fingerprint | `[graph_sync] success …` |
| 5/5 | Installs and starts the sync timer | a line for `graph-sync.timer` with its next run time |

Expected counts after step 2, roughly:
- **Nodes:** Product 7, Component 13, Supplier 13, Material 6, Plant 2, Audit 1, Incident 1, ChangeOrder 1, Part 150, Vendor 5, Manufacturer 10.
- **Relationships:** SUPPLIES 20, SUPPLIES_TO 5, HAS_RISK 4, CLAIMED_ON about 500, and others.

### 5.8 Look at the graph in your browser (optional, good for screenshots)

Neo4j only listens on the instance, so open an SSH tunnel from your Mac. In a **new** Mac Terminal window:
```bash
ssh -i ~/Downloads/labsuser.pem -N -L 7474:localhost:7474 -L 7687:localhost:7687 ubuntu@<IP>
```
It shows nothing and keeps running; that is expected. Then:
1. Open **http://localhost:7474** in your browser.
2. Connect URL `neo4j://localhost:7687`, user `neo4j`, and your password.
3. Paste these queries one at a time into the box at the top and press the ▶ button:

The documented supply chain, as a picture:
```cypher
MATCH (n) WHERE NOT n:Part AND NOT n:Vendor AND NOT n:Manufacturer AND NOT n:SyncState
OPTIONAL MATCH (n)-[r]->(m) WHERE NOT m:Part
RETURN n, r, m
```
The X-7000 chain, from raw materials to the product:
```cypher
MATCH path = (p:Product {model: 'X-7000'})-[:CONTAINS*1..2]->(c:Component)<-[:SUPPLIES]-(s:Supplier)
OPTIONAL MATCH upstream = (s)<-[:SUPPLIES_TO*1..2]-(:Supplier)
OPTIONAL MATCH mat = (c)-[:MADE_FROM]->(:Material)<-[:SUPPLIES]-(:Supplier)
RETURN path, upstream, mat
```
Single-source risks:
```cypher
MATCH (c:Component)-[r:HAS_RISK]->(s:Supplier)
OPTIONAL MATCH (c)-[a:ALTERNATE_SOURCE]->(alt)
RETURN c, r, s, a, alt
```
What breaks if Katanga Cobalt stops:
```cypher
MATCH path = (s:Supplier {supplier_id: 'SUP-KMR-03'})-[:SUPPLIES]->(:Material)<-[:MADE_FROM]-(:Component)<-[:CONTAINS*1..2]-(:Product)
RETURN path
```
When you are done, stop the tunnel with `Ctrl+C` in that window.

### 5.9 Ask questions (EC2)

```bash
python rag/ask_graph.py --compare "Which components are single-source risks, and which of them have no second source?"
```
The output shows the graph RAG answer first, then plain M6's answer to the same question. Look for:
- `source=neo4j.supply_chain` lines in the cited sources
- `GRAPH: n snippet(s) from Neo4j, m cited`
- `PROVENANCE CHECK: x/x factual statements traceable`

More questions to try:
```bash
python rag/ask_graph.py "If Katanga Cobalt & Mineral Refining stopped supplying, which components and products would be affected?"
```
```bash
python rag/ask_graph.py "Trace the full supply chain of the Megapack X-7000 from raw materials to the finished module."
```
```bash
python rag/ask_graph.py "Apex Cell Tech was quarantined. Which products are affected and is there a second source for its cells?"
```
A question that should not use the graph, to show the routing:
```bash
python rag/ask_graph.py "What is the status of claim CLM-9208?"
```
For an interactive loop, run `python rag/ask_graph.py` with no question. Press Enter on an empty line to quit.

### 5.10 Run the evaluation (EC2, about 3 minutes)

```bash
python bench/graph_eval.py
```
It answers 12 supply chain questions with plain M6 and with graph RAG (24 Gemini calls, one per second), then runs M6's provenance audit on the graph answers. It writes `results/graph_eval.md`.

### 5.11 Copy the reports to your Mac (Mac)

```bash
scp -i ~/Downloads/labsuser.pem "ubuntu@<IP>:/opt/gigavolt/graph_rag/results/*.md" graph_rag/results/   # run from the repository root
```
Open `graph_rag/results/graph_queries.md` and `graph_rag/results/graph_eval.md`.

---

## 6. Running it after Milestone 6, day to day

Each time you start the lab:

1. **Find the new IP** (step 5.1). Neo4j, MariaDB, MongoDB, the M6 pipeline timer and the graph sync timer all start by themselves at boot.
2. **Connect and load the environment:**
   ```bash
   ssh -i ~/Downloads/labsuser.pem ubuntu@<IP>
   ```
   ```bash
   source /opt/gigavolt/m6/ops/env.sh && cd /opt/gigavolt/graph_rag
   ```
3. **Check everything is up:**
   ```bash
   systemctl is-active mariadb mongod neo4j gigavolt-pipeline.timer graph-sync.timer
   ```
   Five lines of `active`.

How new data flows with the graph added:

| When | What runs | What it does |
|---|---|---|
| Every 10 min, from 2 min after boot | M6 `gigavolt-pipeline.timer` (unchanged) | New files and database edits → MariaDB, MongoDB, ChromaDB |
| Every 10 min, from 7 min after boot | `graph-sync.timer` | If parts or claims changed, refreshes the graph's ERP layer |
| When you edit `graph/supply_chain_data.py` | You run `python graph/load_graph.py` | Adds or updates the documented network |

Useful commands:

| To | Run |
|---|---|
| See the last graph syncs | `journalctl -u graph-sync -n 20 --no-pager` |
| Force a sync now | `python graph/sync_graph.py --force` |
| Rebuild the whole graph from scratch | `python graph/load_graph.py --reset` |
| Re-run the analysis report | `python graph/run_queries.py` |
| Open the Neo4j shell | `cypher-shell -u neo4j -p "$NEO4J_PASSWORD"` (type `:exit` to leave) |
| Check Neo4j's memory | `systemctl status neo4j --no-pager`, then `free -m` |
| Run plain M6, unchanged | `cd /opt/gigavolt/m6 && python rag/ask.py "…"` |

The M6 demo (`python demo/m6_demo.py`) is unchanged and does not use the graph. To show the graph in a video, use `python rag/ask_graph.py --compare "…"` and the Neo4j Browser (step 5.8).

---

## 7. Troubleshooting

| Problem | Cause | Fix |
|---|---|---|
| `ssh: … Operation timed out` | Lab stopped, or the IP changed | Start the lab; use the new IP (5.1) |
| `NEO4J_PASSWORD is not in /opt/gigavolt/config.env` | Step 5.5 skipped | Add the three lines (5.5) and run the installer again |
| Installer: `Unable to locate package openjdk-21-jre-headless` | Ubuntu release without Java 21 | The script falls back to Java 25. If both fail: `apt-cache search openjdk \| grep jre-headless` and install the newest |
| `Neo4j did not accept a connection within 2 minutes` | Not enough memory, or a config typo | `sudo journalctl -u neo4j -n 60 --no-pager`; look for `OutOfMemory` or `Unrecognized setting` |
| Out of memory, or the instance becomes slow | Four databases on 3.8 GB | `sudo systemctl stop gigavolt-pipeline.timer` while you work; or lower `server.memory.heap.max_size` to `384m` in `/etc/neo4j/neo4j.conf`, then `sudo systemctl restart neo4j` |
| `The client is unauthorized due to authentication failure` | Password in `config.env` differs from Neo4j's | Follow [Resetting the Neo4j password](#resetting-the-neo4j-password) below |
| `ModuleNotFoundError: neo4j` | Driver not installed in the M6 environment | `source /opt/gigavolt/m6/ops/env.sh && pip install -r /opt/gigavolt/graph_rag/requirements.txt` |
| `ModuleNotFoundError: m6_rag` or `config` | Environment not loaded | Run `source /opt/gigavolt/m6/ops/env.sh` first |
| Graph answer shows `GRAPH ERROR: ServiceUnavailable` | Neo4j is stopped | `sudo systemctl start neo4j`. The answer still came from the other three stores |
| `localhost:7474` does not open on the Mac | SSH tunnel not running | Re-run the tunnel command (5.8) and keep that window open |
| `run_queries.py` shows 0 rows for everything | Graph empty | `python graph/load_graph.py` |

### Resetting the Neo4j password

Run these on EC2. Use the password that is in `config.env`.

1. Turn authentication off for a moment:
   ```bash
   sudo sed -i -E 's/^#?dbms.security.auth_enabled=.*/dbms.security.auth_enabled=false/' /etc/neo4j/neo4j.conf && sudo systemctl restart neo4j
   ```
2. Set the password (wait about 20 seconds after the restart):
   ```bash
   cypher-shell -a bolt://127.0.0.1:7687 -d system "ALTER USER neo4j SET PASSWORD '<password from config.env>' CHANGE NOT REQUIRED;"
   ```
3. Turn authentication back on:
   ```bash
   sudo sed -i -E 's/^dbms.security.auth_enabled=false/dbms.security.auth_enabled=true/' /etc/neo4j/neo4j.conf && sudo systemctl restart neo4j
   ```
4. Check it:
   ```bash
   cypher-shell -a bolt://127.0.0.1:7687 -u neo4j -p "$NEO4J_PASSWORD" "RETURN 'ok';"
   ```

---

## 8. Removing it

Milestone 6 keeps working throughout.

**EC2:**
```bash
sudo systemctl disable --now graph-sync.timer
```
```bash
sudo rm /etc/systemd/system/graph-sync.service /etc/systemd/system/graph-sync.timer && sudo systemctl daemon-reload
```
```bash
sudo systemctl disable --now neo4j
```
```bash
sudo apt-get remove -y neo4j
```
```bash
rm -rf /opt/gigavolt/graph_rag
```
Then remove the three `NEO4J_` lines from `/opt/gigavolt/config.env`.

---

## 9. Design decisions

| Decision | Chosen | Alternative | Why |
|---|---|---|---|
| Where Neo4j runs | Same EC2 instance, small heap | Neo4j AuraDB (cloud) or a second instance | No new account, keys or network setup; the graph is small (about 210 nodes), so 512 MB is plenty |
| Network exposure | Listens on 127.0.0.1 only | Open ports 7474/7687 in the security group | Nothing new is exposed to the internet; the browser view goes through an SSH tunnel |
| Source of the supply chain | Facts transcribed from the PDFs into a data file, each with its document | LLM extraction of entities from the PDFs | Exact and reviewable; no invented edges; small enough to curate by hand |
| ERP layer | Loaded from MariaDB, kept as anonymized vendor codes | Mapping codes to documented suppliers | The data never links `Supplier-A` to a named company, so linking them would be invented |
| Loading | `MERGE` with uniqueness constraints | `CREATE` after a wipe | Safe to re-run at any time; the sync only rewrites what changed |
| Keeping it current | Own timer, ERP fingerprint, M6 untouched | A new task inside M6's DAG | Leaves Milestone 6 exactly as submitted |
| Joining the RAG | A fourth retriever in M6's parallel pool, subclassing M6 | Rewriting the M6 pipeline | Same verifier, citations and audit; plain M6 still runs unchanged |
| When the graph is used | Rule-based routing on supplier, part, risk and tier words | Always query the graph | Unit, claim, telemetry and manual questions stay as fast as in M6 |
| Evidence format | One plain-English sentence block per result row, with its source document | Raw Cypher rows | Gemini can cite it and the verifier can check its IDs and numbers like any other snippet |
| Provenance | `aggregate:graph:` record IDs, re-derived by M6's audit | A new audit path | Reuses M6's audit unchanged |

**Known limits:**
- Gigavolt's own assembly plants are not described in the data, so the graph has supplier plants only.
- ERP parts and documented part numbers use different ID systems (`PRT-2001` vs `CEL-LFP-280`), so the two layers connect only through product models.
