"""
neo4j_store.py - one Neo4j connection, opened with the same retry-with-backoff as the other stores.

Settings come from /opt/gigavolt/config.env (loaded by env.sh):
    NEO4J_URI       bolt://127.0.0.1:7687
    NEO4J_USER      neo4j
    NEO4J_PASSWORD  the password set during installation (never committed)
"""
import os

import common  # noqa: F401  (path setup)
from config import with_retry


def neo4j_configured():
    return bool(os.environ.get("NEO4J_PASSWORD"))


def neo4j_driver():
    from neo4j import GraphDatabase

    def connect():
        driver = GraphDatabase.driver(os.environ.get("NEO4J_URI", "bolt://127.0.0.1:7687"),
                                      auth=(os.environ.get("NEO4J_USER", "neo4j"), os.environ["NEO4J_PASSWORD"]),
                                      connection_timeout=5)
        driver.verify_connectivity()
        return driver
    return with_retry(connect, what="Neo4j connection")
