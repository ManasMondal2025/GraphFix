# Hybrid repair-manual retrieval

This stage joins the 5,064 saved FAISS chunks to graph `RepairStep` nodes through
`data/graph_dataset/vector_graph_mapping.csv`. `Neo4jGraph` uses the imported
database; `LocalGraph` reads the same graph export for a local demo. It returns
cited repair steps for the LLM stage.

## Run

From the project root, install `requirements.txt` and configure the imported
Neo4j database:

```bash
export NEO4J_URI=bolt://localhost:7687
export NEO4J_USER=neo4j
export NEO4J_PASSWORD=yourpassword
# Optional: export NEO4J_DATABASE=neo4j
python3 src/retrieval/run_retrieval.py "washer door lock error" --mode hybrid --limit 5
```

The first run needs a cached or downloadable
`sentence-transformers/all-MiniLM-L6-v2` model, the same model that built the
index. `--mode vector` runs without Neo4j; `--mode graph` uses Neo4j without
loading the embedding model. A missing graph connection is an error in hybrid
mode, so results cannot silently degrade to vector-only retrieval.
`--mode tiered_graph` and `--mode tiered_hybrid` use the same graph with staged
manual and step ranking. They read existing Neo4j relationships; no new import
or schema migration is needed.

## Ranking and output

- Vector retrieval searches the normalized FAISS inner-product index.
- Graph retrieval matches query terms against manual titles and graph entities
  (problems, components, categories, parts, tools, actions), then follows their
  relationships to repair steps. In hybrid mode it also includes steps adjacent
  to vector hits through `NEXT_STEP`.
- Reciprocal-rank fusion (constant 60) combines the vector and graph rankings.
  Results include `retrieved_by`, vector cosine similarity when available,
  graph match names, step order, original step text, and manual URL.
- `order` preserves each manual's sequence; fusion ranks relevance across
  manuals and does not itself return a complete ordered repair procedure.
- Tiered retrieval scores each manual from its title and linked problem,
  component, part, tool, and category matches. It then chooses two steps per
  manual before taking additional steps, so one guide cannot occupy all result
  slots. The answer context expands the leading guide with nearby steps before
  sending evidence to the LLM.

Compare flat and tiered retrieval on the same labeled queries:

```bash
python3 src/evaluation/compare_tiered.py --graph-source neo4j \
  --output data/reports/tiered_comparison_neo4j.json
```

The graph queries use the existing `normalized_name` and `entity_id` properties
from `neo4j_import.cypher`. There are no LLM calls or new Neo4j writes.
