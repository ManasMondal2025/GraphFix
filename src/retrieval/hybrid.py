"""Join FAISS repair-step hits with Neo4j evidence and fuse their rankings.

The public ``HybridRetriever.search`` method returns source steps, not generated
advice. Every result carries the manual URL and the route that retrieved it.
"""

from __future__ import annotations

import csv
import json
import os
import re
from collections import defaultdict
from pathlib import Path

from dotenv import load_dotenv
# On this macOS runtime, loading PyTorch after FAISS caused a native crash.
from sentence_transformers import SentenceTransformer
import faiss
import numpy as np
from neo4j import GraphDatabase
from src.retrieval.tiered import rank_tiered_steps
from src.retrieval.traversal import traverse
from src.generation.compatibility import compatible_documents
from src.app.identification import resolve_catalog_model


ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env.local", override=False)
MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"
STOPWORDS = {"a", "an", "and", "are", "at", "can", "do", "for", "from", "how",
             "i", "in", "is", "it", "my", "of", "on", "or", "the", "to", "with",
             "why", "will", "not", "does", "doesn", "won", "repair", "replace", "fix", "step", "steps"}
GRAPH_TYPE_BOOST = {"Problem": 3.0, "Part": 2.0, "Component": 1.0,
                    "Manual": 1.0, "Tool": 0.5, "Category": 0.0,
                    "RepairAction": 0.0}

# The imported Neo4j graph has no repair-step text: text is read from the
# immutable FAISS companion metadata by mapped step ID.
MANUAL_QUERY = """
MATCH (e:Manual)
WHERE any(term IN $terms WHERE e.normalized_name CONTAINS term)
WITH e, size([term IN $terms WHERE e.normalized_name CONTAINS term]) AS overlap
ORDER BY overlap DESC, e.entity_id LIMIT $entity_limit
MATCH (e)-[:HAS_STEP]->(s:RepairStep)
RETURN s.entity_id AS step_id, e.entity_name AS match_name,
       'Manual' AS match_type, overlap
ORDER BY overlap DESC, e.entity_id, s.entity_id LIMIT $candidate_limit
"""

MANUAL_ENTITY_QUERY = """
MATCH (e)
WHERE (e:Problem OR e:Component OR e:Category)
  AND any(term IN $terms WHERE e.normalized_name CONTAINS term)
WITH e, size([term IN $terms WHERE e.normalized_name CONTAINS term]) AS overlap,
     CASE WHEN e:Problem THEN 0 WHEN e:Component THEN 1 ELSE 2 END AS priority
ORDER BY overlap DESC, priority, e.entity_id LIMIT $entity_limit
MATCH (m:Manual)-[:HAS_PROBLEM|HAS_COMPONENT|BELONGS_TO_CATEGORY]->(e)
MATCH (m)-[:HAS_STEP]->(s:RepairStep)
RETURN s.entity_id AS step_id, e.entity_name AS match_name,
       head(labels(e)) AS match_type, overlap, priority
ORDER BY overlap DESC, priority, e.entity_id, s.entity_id LIMIT $candidate_limit
"""

STEP_ENTITY_QUERY = """
MATCH (e)
WHERE (e:Tool OR e:Part OR e:RepairAction)
  AND any(term IN $terms WHERE e.normalized_name CONTAINS term)
WITH e, size([term IN $terms WHERE e.normalized_name CONTAINS term]) AS overlap,
     CASE WHEN e:Part THEN 0 WHEN e:Tool THEN 1 ELSE 2 END AS priority
ORDER BY overlap DESC, priority, e.entity_id LIMIT $entity_limit
MATCH (s:RepairStep)-[:REQUIRES_TOOL|USES_PART|REPAIRED_BY]->(e)
RETURN s.entity_id AS step_id, e.entity_name AS match_name,
       head(labels(e)) AS match_type, overlap, priority
ORDER BY overlap DESC, priority, e.entity_id, s.entity_id LIMIT $candidate_limit
"""

NEIGHBOR_QUERY = """
UNWIND $step_ids AS seed_id
MATCH (s:RepairStep {entity_id: seed_id})
MATCH (m:Manual)-[:HAS_STEP]->(s)
OPTIONAL MATCH (previous:RepairStep)-[:NEXT_STEP]->(s)
OPTIONAL MATCH (s)-[:NEXT_STEP]->(following:RepairStep)
RETURN seed_id, m.entity_id AS manual_id,
       previous.entity_id AS previous_id, following.entity_id AS following_id,
       [(s)-[:REQUIRES_TOOL|USES_PART|REPAIRED_BY]->(e) | e.entity_name] AS step_entities,
       [(m)-[:HAS_PROBLEM|HAS_COMPONENT|BELONGS_TO_CATEGORY]->(e) | e.entity_name] AS manual_entities
"""


def query_terms(query: str) -> list[str]:
    """Keep informative tokens, including appliance model numbers and error codes."""
    return list(dict.fromkeys(token for token in re.findall(r"[a-z0-9]+(?:-[a-z0-9]+)*", query.lower())
                              if len(token) >= 2 and token not in STOPWORDS))[:12]


class Neo4jGraph:
    def __init__(self, uri: str, user: str, password: str, database: str | None = None):
        self.driver = GraphDatabase.driver(uri, auth=(user, password))
        self.database = database
        try:
            self.driver.verify_connectivity()
        except Exception:
            self.driver.close()
            raise

    @classmethod
    def from_environment(cls) -> "Neo4jGraph":
        password = os.environ.get("NEO4J_PASSWORD")
        if not password:
            raise ValueError("Set NEO4J_PASSWORD before running graph or hybrid retrieval")
        return cls(os.environ.get("NEO4J_URI", "bolt://localhost:7687"),
                   os.environ.get("NEO4J_USER", "neo4j"), password,
                   os.environ.get("NEO4J_DATABASE"))

    def close(self) -> None:
        self.driver.close()

    def matching_steps(self, terms: list[str], limit: int) -> list[dict]:
        if not terms:
            return []
        params = {"terms": terms, "entity_limit": 15, "candidate_limit": limit}
        with self.driver.session(database=self.database) as session:
            return [dict(record) for cypher in (MANUAL_QUERY, MANUAL_ENTITY_QUERY,
                                                 STEP_ENTITY_QUERY)
                    for record in session.run(cypher, **params)]

    def scoped_edges(self, manual_ids: list[str], limit: int = 400) -> list[dict]:
        # Both branches start at allowed manuals; shared entities never expand
        # into unrelated manuals. The query is read-only and result-bounded.
        query = """
        MATCH (m:Manual) WHERE m.entity_id IN $manuals
        CALL {
          WITH m
          MATCH (m)-[r:HAS_STEP|HAS_COMPONENT|HAS_PROBLEM|BELONGS_TO_CATEGORY]->(e)
          RETURN m.entity_id AS source, type(r) AS type, e.entity_id AS target
          UNION
          WITH m
          MATCH (m)-[:HAS_STEP]->(s)-[r:REQUIRES_TOOL|USES_PART|REPAIRED_BY|NEXT_STEP]->(e)
          WHERE type(r) <> 'NEXT_STEP' OR (m)-[:HAS_STEP]->(e)
          RETURN s.entity_id AS source, type(r) AS type, e.entity_id AS target
        }
        RETURN source, type, target ORDER BY source, type, target LIMIT $limit
        """
        with self.driver.session(database=self.database) as session:
            return [dict(row) for row in session.run(query, manuals=manual_ids, limit=limit)]

    def neighbors(self, step_ids: list[str]) -> list[dict]:
        if not step_ids:
            return []
        with self.driver.session(database=self.database) as session:
            return [dict(record) for record in session.run(NEIGHBOR_QUERY, step_ids=step_ids)]


class HybridRetriever:
    def __init__(self, root: Path = ROOT, graph: Neo4jGraph | None = None,
                 model=None, index=None):
        vector_dir = root / "data" / "vector_dataset"
        graph_dir = root / "data" / "graph_dataset"
        self.metadata = json.loads((vector_dir / "chunks_metadata.json").read_text(encoding="utf-8"))
        self.chunk_ids = json.loads((vector_dir / "chunk_ids.json").read_text(encoding="utf-8"))
        self.index = index if index is not None else faiss.read_index(str(vector_dir / "index.faiss"))
        if self.index.ntotal != len(self.chunk_ids) or self.index.d != 384:
            raise ValueError("FAISS index and chunk IDs do not match the expected 384-dimensional dataset")
        if set(self.chunk_ids) != set(self.metadata):
            raise ValueError("Chunk IDs and metadata do not match")
        with (graph_dir / "vector_graph_mapping.csv").open(newline="", encoding="utf-8") as fh:
            rows = list(csv.DictReader(fh))
        self.chunk_to_step = {row["chunk_id"]: row["entity_id"] for row in rows
                              if row["chunk_id"] and row["entity_id"]}
        if len(self.chunk_to_step) != len(self.chunk_ids) or set(self.chunk_to_step) != set(self.chunk_ids):
            raise ValueError("Vector-to-graph mapping is incomplete")
        self.step_to_chunk = {step: chunk for chunk, step in self.chunk_to_step.items()}
        if len(self.step_to_chunk) != len(self.chunk_to_step):
            raise ValueError("Multiple vector chunks map to one graph step")
        self.model = model
        self.graph = graph
        self.quality_flags = json.loads((root / "data/evaluation/source_quality_flags.json").read_text(encoding="utf-8"))

    def answer_context(self, hits: list[dict], max_steps: int | None = None,
                       expand_manual: bool = False, max_manuals: int = 1) -> list[dict]:
        """Expand the leading manual(s) with ordered source steps and graph context."""
        if not hits:
            return []
        doc_order = list(dict.fromkeys(str(hit["doc_id"]) for hit in hits))[:max(1, max_manuals)]
        if expand_manual:
            summaries = {}
            if self.graph is not None and hasattr(self.graph, "manual_summaries"):
                summaries = self.graph.manual_summaries([f"MAN_{doc}" for doc in doc_order])
            context = []
            for doc in doc_order:
                records = sorted((self.metadata[c] for c in self.chunk_ids
                                  if str(self.metadata[c]["doc_id"]) == doc),
                                 key=lambda info: int(info["order"]))
                graph_summary = summaries.get(f"MAN_{doc}", {})
                for info in records[:max_steps]:
                    step_id = f"STEP_{info['doc_id']}_{info['step_id']}"
                    context.append({"chunk_id": step_id, "graph_step_id": step_id,
                                    "doc_id": info["doc_id"], "step_id": info["step_id"],
                                    "order": int(info["order"]), "title": info["title"],
                                    "category": info["category"], "text": info["text_clean"],
                                    "source_url": info["source_url"],
                                    "retrieved_by": ["manual_context"],
                                    "manual_step_count": len(records),
                                    "quality_flag": self.quality_flags.get(step_id),
                                    "graph_summary": graph_summary,
                                    "cosine_similarity": None, "graph_matches": [], "fusion_score": 0.0})
            return context
        selected_doc = doc_order[0]
        context = [hit for hit in hits if str(hit["doc_id"]) == selected_doc][:max_steps]
        return context[:max_steps]

    def _vector_hits(self, query: str, limit: int) -> list[dict]:
        if self.model is None:
            try:
                self.model = SentenceTransformer(MODEL_NAME, local_files_only=True,
                    cache_folder=str(ROOT / 'data/model_cache'), device='cpu')
            except OSError:
                # On a new machine, let sentence-transformers fetch the model.
                self.model = SentenceTransformer(MODEL_NAME,
                    cache_folder=str(ROOT / 'data/model_cache'), device='cpu')
        embedding = np.asarray(self.model.encode([query], convert_to_numpy=True,
                                                   normalize_embeddings=True), dtype=np.float32)
        if embedding.shape != (1, self.index.d):
            raise ValueError("Query embedding dimension does not match the FAISS index")
        scores, positions = self.index.search(embedding, min(limit, self.index.ntotal))
        return [{"step_id": self.chunk_to_step[self.chunk_ids[int(pos)]],
                 "cosine_similarity": float(score)}
                for score, pos in zip(scores[0], positions[0]) if pos >= 0]

    def search(self, query: str, *, mode: str = "hybrid", limit: int = 10,
               candidate_limit: int = 40, model: str = "",
               extra_queries: list[str] | None = None,
               allowed_categories: set[str] | None = None) -> list[dict]:
        """Return ranked source steps with flat or tiered graph ranking.

        Reciprocal-rank fusion combines vector and graph rankings without
        pretending their raw scores are on the same scale. Adjacent graph steps
        are eligible for context but retain their original step order in output.
        """
        if not query.strip():
            raise ValueError("Query must not be empty")
        if mode not in {"vector", "graph", "hybrid", "tiered_graph", "tiered_hybrid"}:
            raise ValueError("mode must be vector, graph, hybrid, tiered_graph, or tiered_hybrid")
        if limit < 1 or candidate_limit < limit:
            raise ValueError("Require limit >= 1 and candidate_limit >= limit")
        if mode != "vector" and self.graph is None:
            raise ValueError("Neo4j graph connection is required for graph and hybrid modes")

        tiered = mode.startswith("tiered_")
        queries = [query.strip()] + [q.strip() for q in (extra_queries or []) if q and q.strip() and q.strip() != query.strip()][:3]
        vectors = self._vector_hits(queries[0], candidate_limit) if mode not in {"graph", "tiered_graph"} else []
        if len(queries) > 1 and mode not in {"graph", "tiered_graph"}:
            best_vec = {h["step_id"]: h["cosine_similarity"] for h in vectors}
            for extra in queries[1:]:
                for hit in self._vector_hits(extra, max(15, candidate_limit // 2)):
                    sid = hit["step_id"]
                    if sid not in best_vec or hit["cosine_similarity"] > best_vec[sid]:
                        best_vec[sid] = hit["cosine_similarity"]
            vectors = [{"step_id": sid, "cosine_similarity": score}
                       for sid, score in sorted(best_vec.items(), key=lambda x: (-x[1], x[0]))][:candidate_limit]
        combined_terms = list(dict.fromkeys(t for q in queries for t in query_terms(q)))[:18]
        direct_limit = max(1000, candidate_limit * 25) if tiered else candidate_limit
        direct = self.graph.matching_steps(combined_terms, direct_limit) if mode != "vector" else []
        allowed_docs = None
        if allowed_categories or (tiered and model.strip()):
            if allowed_categories:
                allowed_docs = {str(h['doc_id']) for h in self.metadata.values()
                                if h['category'] in allowed_categories}
            else:
                resolved = resolve_catalog_model(model, None, self.metadata)
                allowed_docs = set(resolved['doc_ids']) if resolved['status'] == 'exact' else set()
            if model.strip():
                allowed_docs.update(compatible_documents(model, self.metadata))
            direct = [h for h in direct if h['step_id'] in self.step_to_chunk and
                      str(self.metadata[self.step_to_chunk[h['step_id']]]['doc_id']) in allowed_docs]
            vectors = [h for h in vectors if str(self.metadata[self.step_to_chunk[h['step_id']]]['doc_id']) in allowed_docs]
        trace = None
        if tiered:
            direct = rank_tiered_steps(direct, self.step_to_chunk, self.metadata,
                                      candidate_limit)
        seeds = [hit["step_id"] for hit in vectors]
        neighborhoods = self.graph.neighbors(seeds) if mode in {"hybrid", "tiered_hybrid"} else []

        if tiered and hasattr(self.graph, 'scoped_edges'):
            seed_steps = [h['step_id'] for h in direct] + [h['step_id'] for h in vectors]
            docs = list(dict.fromkeys(str(self.metadata[self.step_to_chunk[s]]['doc_id'])
                                      for s in seed_steps if s in self.step_to_chunk))[:4]
            manual_ids = ['MAN_' + doc for doc in docs]
            scoped = self.graph.scoped_edges(manual_ids, limit=400)
            trace = traverse(scoped, manual_ids)
            trace.update(model_constraint=model or None, selected_documents=docs,
                         scope_status='model_filtered' if allowed_docs is not None else 'retrieval_candidates_unverified',
                         input_edge_limit_reached=len(scoped) == 400)

        graph_scores = defaultdict(float)
        graph_matches = defaultdict(list)
        for hit in direct:
            step_id = hit["step_id"]
            if step_id not in self.step_to_chunk:
                continue
            overlap = int(hit["overlap"])
            graph_scores[step_id] = max(graph_scores[step_id], float(overlap) + 1.0 +
                                        GRAPH_TYPE_BOOST.get(hit["match_type"], 0.0))
            match = {"type": hit["match_type"], "name": hit["match_name"]}
            if match not in graph_matches[step_id]:
                graph_matches[step_id].append(match)
        for row in neighborhoods:
            seed = row["seed_id"]
            if seed in self.step_to_chunk:
                graph_scores[seed] = max(graph_scores[seed], 1.0)
                for name in row.get("step_entities") or []:
                    match = {"type": "StepEntity", "name": name}
                    if match not in graph_matches[seed]:
                        graph_matches[seed].append(match)
            for key in ("previous_id", "following_id"):
                neighbor = row.get(key)
                if neighbor in self.step_to_chunk:
                    graph_scores[neighbor] = max(graph_scores[neighbor], 0.5)
                    match = {"type": "AdjacentStep", "name": seed}
                    if match not in graph_matches[neighbor]:
                        graph_matches[neighbor].append(match)

        if trace:
            for node in trace['nodes']:
                sid = node['id']
                if sid in self.step_to_chunk:
                    graph_scores[sid] = max(graph_scores[sid], 0.25)
                    graph_matches[sid].append({'type': 'TraversedStep', 'name': sid})

        if tiered:
            graph_rank = [hit["step_id"] for hit in direct]
            selected = set(graph_rank)
            graph_rank.extend(sorted((sid for sid in graph_scores if sid not in selected),
                                     key=lambda sid: (-graph_scores[sid], sid)))
        else:
            graph_rank = sorted(graph_scores, key=lambda sid: (-graph_scores[sid], sid))
        vector_rank = [hit["step_id"] for hit in vectors]
        vector_scores = {hit["step_id"]: hit["cosine_similarity"] for hit in vectors}
        fused = defaultdict(float)
        for ranking in (vector_rank, graph_rank):
            for rank, step_id in enumerate(ranking, 1):
                fused[step_id] += 1.0 / (60 + rank)

        ranked = sorted(fused, key=lambda sid: (-fused[sid], sid))[:limit]
        output = []
        for step_id in ranked:
            chunk_id = self.step_to_chunk[step_id]
            info = self.metadata[chunk_id]
            output.append({"chunk_id": chunk_id, "graph_step_id": step_id,
                           "doc_id": info["doc_id"], "step_id": info["step_id"],
                           "order": int(info["order"]), "title": info["title"],
                           "category": info["category"], "text": info["text_clean"],
                           "source_url": info["source_url"],
                           "quality_flag": self.quality_flags.get(step_id),
                           "retrieved_by": [source for source, ranking in
                                            (("vector", vector_rank), ("graph", graph_rank))
                                            if step_id in ranking],
                           "cosine_similarity": vector_scores.get(step_id),
                           "graph_matches": graph_matches[step_id],
                           "fusion_score": round(fused[step_id], 8),
                           **({"retrieval_trace": trace} if trace else {})})
        return output
