"""
graph_rag.py - the Milestone 6 RAG pipeline with Neo4j added as a fourth retrieval source.

Nothing in Milestone 6 is edited. This module builds on it:
    GraphHybridRetriever  = M6's OptimizedHybridRetriever + GraphRetriever, the graph queried in
                            parallel with MariaDB, ChromaDB and MongoDB
    GraphRagPipeline      = M6's OptimizedRagPipeline with that retriever; everything else (prompt,
                            Gemini, verifier, regeneration, caches, audit trail) is M6's own code
    assemble_with_graph   = M6's context assembly, with the graph's evidence included. M6's ask()
                            looks the function up by name, so it is swapped in this process only;
                            with no graph evidence it calls M6's original function unchanged.

When Neo4j is down or not configured, the other three stores still answer, exactly as in M6, and
the error is recorded in the answer's store_errors.
"""
import time
from concurrent.futures import ThreadPoolExecutor

import common  # noqa: F401  (path setup)
import m6_rag
from graph_retriever import GraphRetriever
from hybrid_retrieval import analyze_query

_m6_assemble = m6_rag.assemble


class GraphHybridRetriever(m6_rag.OptimizedHybridRetriever):
    def __init__(self):
        super().__init__()
        self.pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="retriever")   # 3 stores + the graph
        self.graph = GraphRetriever()

    def retrieve(self, question):
        plan = analyze_query(question)
        jobs, reasons = self.graph.route(question, plan)
        graph_job = self.pool.submit(self._timed, "graph", self.graph.run, jobs) if jobs else None
        result = super().retrieve(question)          # MariaDB, ChromaDB, MongoDB, as in Milestone 6
        if graph_job:
            name, found, elapsed, error = graph_job.result()
            result.snippets["graph"] = found
            result.timings_ms["graph"] = elapsed
            result.timings_ms["retrieve_parallel"] = max(result.timings_ms.get("retrieve_parallel", 0), elapsed)
            result.plan.reasons += reasons
            if error:
                result.errors["graph"] = error
        return result


def assemble_with_graph(result, max_snippets, max_chars):
    """Milestone 6 assembly plus the graph. Supply chain evidence leads when the graph answered,
    then the stores take turns, so no store crowds out the others."""
    graph = result.snippets.get("graph") or []
    if not graph:
        return _m6_assemble(result, max_snippets, max_chars)
    others = {k: v for k, v in result.snippets.items() if k != "graph"}
    result.snippets = others
    base = _m6_assemble(result, max_snippets, max_chars)        # M6's choice among the other stores
    result.snippets["graph"] = graph
    queues = {"graph": list(graph), "rest": list(base)}
    chosen, used = [], 0
    while len(chosen) < max_snippets and (queues["graph"] or queues["rest"]):
        for name in ("graph", "graph", "rest"):                  # two graph items for each other item
            if not queues[name] or len(chosen) == max_snippets:
                continue
            snippet = queues[name].pop(0)
            if used + len(snippet.text) <= max_chars:
                used += len(snippet.text)
                chosen.append(snippet)
    for number, snippet in enumerate(chosen, start=1):
        snippet.tag = f"S{number}"
    return chosen


m6_rag.assemble = assemble_with_graph       # this process only; Milestone 6's file is unchanged


class GraphRagPipeline(m6_rag.OptimizedRagPipeline):
    def __init__(self, **kwargs):
        kwargs.setdefault("retriever", GraphHybridRetriever())
        super().__init__(**kwargs)


def warm(pipeline):
    start = time.perf_counter()
    pipeline.retriever.warmup()
    return (time.perf_counter() - start) * 1000
