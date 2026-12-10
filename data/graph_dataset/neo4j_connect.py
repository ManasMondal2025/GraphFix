"""
neo4j_connect.py
----------------
Neo4j connection helper for the GraphRAG Home Appliance project.

Credentials are read from environment variables:
  NEO4J_URI      e.g. bolt://localhost:7687
  NEO4J_USER     e.g. neo4j
  NEO4J_PASSWORD e.g. your_password_here

Usage:
    export NEO4J_URI=bolt://localhost:7687
    export NEO4J_USER=neo4j
    export NEO4J_PASSWORD=yourpassword
    python data/graph_dataset/neo4j_connect.py
"""

import os
import sys

try:
    from neo4j import GraphDatabase
except ImportError:
    print("ERROR: neo4j driver not installed. Run: pip install neo4j")
    sys.exit(1)

NEO4J_URI      = os.environ.get("NEO4J_URI",      "bolt://localhost:7687")
NEO4J_USER     = os.environ.get("NEO4J_USER",     "neo4j")
NEO4J_PASSWORD = os.environ.get("NEO4J_PASSWORD", "")

if not NEO4J_PASSWORD:
    print("ERROR: NEO4J_PASSWORD environment variable is not set.")
    sys.exit(1)


def get_driver():
    return GraphDatabase.driver(NEO4J_URI, auth=(NEO4J_USER, NEO4J_PASSWORD))


def verify_connection():
    driver = get_driver()
    try:
        with driver.session() as session:
            result = session.run("RETURN 1 AS ok")
            record = result.single()
            if record and record["ok"] == 1:
                print(f"Connected to Neo4j at {NEO4J_URI}")
                return True
    except Exception as e:
        print(f"Connection failed: {e}")
        return False
    finally:
        driver.close()


def count_nodes():
    driver = get_driver()
    try:
        with driver.session() as session:
            result = session.run(
                "MATCH (n) RETURN labels(n)[0] AS label, count(n) AS count ORDER BY count DESC"
            )
            print("Node counts:")
            for record in result:
                print(f"  {record['label']}: {record['count']}")
    finally:
        driver.close()


def count_relationships():
    driver = get_driver()
    try:
        with driver.session() as session:
            result = session.run(
                "MATCH ()-[r]->() RETURN type(r) AS rel_type, count(r) AS count ORDER BY count DESC"
            )
            print("Relationship counts:")
            for record in result:
                print(f"  {record['rel_type']}: {record['count']}")
    finally:
        driver.close()


if __name__ == "__main__":
    if verify_connection():
        count_nodes()
        count_relationships()
