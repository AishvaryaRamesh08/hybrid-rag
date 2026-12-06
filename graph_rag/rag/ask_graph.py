#!/usr/bin/env python3
"""
ask_graph.py - ask the graph-based RAG pipeline (Milestone 6 + Neo4j) from the command line.

    python rag/ask_graph.py "question"             # one question
    python rag/ask_graph.py --compare "question"   # the same question through plain Milestone 6 too
    python rag/ask_graph.py                        # interactive loop

Run from /opt/gigavolt/graph_rag with env.sh loaded.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import common  # noqa: E402,F401
from graph_rag import GraphRagPipeline  # noqa: E402
from ask import show  # noqa: E402  (Milestone 6's printer, read-only)


def graph_lines(record):
    used = [s for s in record["sources"] if s.get("db") == "neo4j"]
    return f"GRAPH: {len(used)} snippet(s) from Neo4j, {sum(s['cited'] for s in used)} cited"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("question", nargs="?")
    ap.add_argument("--compare", action="store_true", help="also answer with plain Milestone 6")
    args = ap.parse_args()
    pipeline = GraphRagPipeline()
    pipeline.retriever.warmup()

    def answer(question):
        record = pipeline.ask(question)
        print("\n================ GRAPH RAG (Milestone 6 + Neo4j) ================")
        show(record)
        print(graph_lines(record))
        if record["store_errors"].get("graph"):
            print(f"GRAPH ERROR: {record['store_errors']['graph']}")
        if args.compare:
            from m6_rag import OptimizedRagPipeline
            baseline = OptimizedRagPipeline(answer_cache=False)
            print("\n================ MILESTONE 6 (no graph) ================")
            show(baseline.ask(question))

    if args.question:
        answer(args.question)
        return
    while True:
        try:
            question = input("\nQuestion (empty to quit): ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not question:
            break
        answer(question)


if __name__ == "__main__":
    main()
