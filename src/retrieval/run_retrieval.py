"""Command-line entry point for repair-manual retrieval."""

import argparse
import json
import sys
from pathlib import Path
from neo4j.exceptions import Neo4jError, ServiceUnavailable

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from src.retrieval.hybrid import HybridRetriever, Neo4jGraph


def main() -> None:
    parser = argparse.ArgumentParser(description="Retrieve cited appliance repair steps")
    parser.add_argument("query", help="Symptom, appliance, part, or repair question")
    parser.add_argument("--mode", choices=("vector", "graph", "hybrid",
                                            "tiered_graph", "tiered_hybrid"), default="hybrid")
    parser.add_argument("--limit", type=int, default=10)
    args = parser.parse_args()
    graph = None
    try:
        if args.mode != "vector":
            graph = Neo4jGraph.from_environment()
        retriever = HybridRetriever(graph=graph)
        print(json.dumps(retriever.search(args.query, mode=args.mode, limit=args.limit),
                         indent=2, ensure_ascii=False))
    except (ValueError, OSError, Neo4jError, ServiceUnavailable) as exc:
        parser.exit(2, f"Retrieval error: {exc}\n")
    finally:
        if graph is not None:
            graph.close()


if __name__ == "__main__":
    main()
