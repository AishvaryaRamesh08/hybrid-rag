#!/usr/bin/env python3
"""
graph_eval.py - Milestone 6 vs graph RAG on supply chain questions.

For every question in graph_questions.json, both pipelines answer (answer caches off), and the
report records: expected facts found, statements traced to a source, whether Neo4j evidence was
used and cited, and the latency. The graph RAG answers are then put through Milestone 6's own
provenance audit, with the graph-aware retriever, so graph evidence is re-checked too.

Usage (from /opt/gigavolt/graph_rag, env.sh loaded):   python bench/graph_eval.py
Output: results/graph_eval.md
"""
import json
import statistics
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import common  # noqa: E402
from graph_rag import GraphRagPipeline  # noqa: E402
from m6_rag import OptimizedRagPipeline  # noqa: E402
import provenance_audit  # noqa: E402  (Milestone 6's audit, read-only)

QUESTIONS = json.loads((HERE / "graph_questions.json").read_text())["questions"]


def score(record, facts):
    text = record["answer"].lower()
    hits = [f for f in facts if f.lower() in text]
    v = record["verification"]
    graph = [s for s in record["sources"] if s.get("db") == "neo4j"]
    return {"facts": f"{len(hits)}/{len(facts)}", "correct": len(hits) == len(facts),
            "traced": f"{v['supported']}/{v['factual']}", "graph_used": len(graph),
            "graph_cited": sum(s["cited"] for s in graph), "seconds": record["timings_ms"]["total"] / 1000,
            "error": record.get("llm_error") or "; ".join(f"{k}: {e}" for k, e in record["store_errors"].items())}


def main():
    graph_rag = GraphRagPipeline(answer_cache=False)
    m6 = OptimizedRagPipeline(answer_cache=False)
    graph_rag.retriever.warmup()
    m6.retriever.warmup()
    rows, graph_records = [], []
    for q in QUESTIONS:
        for name, pipeline in (("Milestone 6", m6), ("Graph RAG", graph_rag)):
            record = pipeline.ask(q["question"])
            if name == "Graph RAG":
                graph_records.append(record)
            rows.append({"id": q["id"], "pipeline": name, **score(record, q["facts"]), "answer": record["answer"]})
            print(f"{q['id']} {name:<12} facts {rows[-1]['facts']:<5} traced {rows[-1]['traced']:<6} "
                  f"graph {rows[-1]['graph_cited']}/{rows[-1]['graph_used']}  {rows[-1]['seconds']:.2f}s")
            time.sleep(1)                     # stay inside Gemini's per-minute limit

    audit = provenance_audit.audit(graph_records, graph_rag.retriever)
    confirmed = sum(r["confirmed"] for r in audit)
    total = sum(len(r["sources"]) for r in audit)

    def summary(name):
        mine = [r for r in rows if r["pipeline"] == name]
        return (f"| {name} | {sum(r['correct'] for r in mine)}/{len(mine)} | "
                f"{statistics.median(r['seconds'] for r in mine):.2f} s | "
                f"{sum(r['graph_cited'] > 0 for r in mine)}/{len(mine)} |")

    out = ["# Graph RAG evaluation: Milestone 6 vs Milestone 6 + Neo4j", "",
           f"{len(QUESTIONS)} supply chain questions, answered once by each pipeline with the answer cache off.", "",
           "| Pipeline | Correct (all facts) | Median latency | Answers citing the graph |", "|---|---:|---:|---:|",
           summary("Milestone 6"), summary("Graph RAG"), "",
           f"Provenance audit of the graph RAG answers: {confirmed} of {total} cited sources confirmed in their database.", "",
           "| ID | Pipeline | Facts | Traced | Graph cited/used | Seconds |", "|---|---|---:|---:|---:|---:|"]
    out += [f"| {r['id']} | {r['pipeline']} | {r['facts']} | {r['traced']} | {r['graph_cited']}/{r['graph_used']} | "
            f"{r['seconds']:.2f} |" for r in rows]
    out += ["", "## Answers", ""]
    for r in rows:
        out += [f"### {r['id']} · {r['pipeline']}", "", r["answer"], ""]
        if r["error"]:
            out += [f"_Error: {r['error']}_", ""]
    common.RESULTS.mkdir(parents=True, exist_ok=True)
    path = common.RESULTS / "graph_eval.md"
    path.write_text("\n".join(out))
    print(f"\naudit: {confirmed}/{total} confirmed\nwrote {path}")


if __name__ == "__main__":
    main()
