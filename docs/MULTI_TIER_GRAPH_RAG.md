# Multi-tier Graph RAG

GraphFix C preserves vector, graph, hybrid (default), tiered_graph and tiered_hybrid. FAISS, embeddings and exported knowledge graph were not rebuilt.

## Implemented traversal

1. Tiered retrieval obtains lexical graph seeds and, for tiered_hybrid, vector seeds.
2. When the application supplies a model, candidate documents must contain its identity tokens in the catalog category. Missing matches produce no tiered candidates. This is an identity filter, not cross-model compatibility proof.
3. Existing manual/entity scoring ranks seeds. Up to four selected manuals define the traversal scope.
4. The CSV adapter reads actual HAS_STEP, HAS_COMPONENT, HAS_PROBLEM, BELONGS_TO_CATEGORY, REQUIRES_TOOL, USES_PART, REPAIRED_BY and NEXT_STEP edges. Only edges originating at scoped manuals or their steps are eligible. Shared tools/categories cannot expand into unrelated manuals.
5. Breadth-first traversal follows those edges in either direction, retaining original direction and reached_from. Default limits: depth 3, 120 nodes, 240 edges; adapter input cap 400 edges. Cycles are deduplicated. Truncation is explicitly reported.
6. Reached steps become additional graph candidates. Reciprocal-rank fusion combines vector and graph ranks. Source text comes from the existing mapped metadata, never fabricated from graph labels.
7. Intake, source quality, compatibility and independent safety gates still decide whether evidence may become procedural guidance.

Each tiered hit carries retrieval_trace with seeds, selected_documents, scope_status, model_constraint, budgets, nodes with depths, real edges, reached_from, truncated and input_edge_limit_reached. Calls without a model are labeled retrieval_candidates_unverified. Ordinary hybrid behavior is unchanged.

The Neo4j adapter has a read-only scoped-edge query using the same traversal engine. CSV runtime was exercised here; live Neo4j execution was not verified in this revision. It requires an already imported compatible graph and server configuration. No import or migration was run.

Tests: tests/test_traversal.py checks real-edge provenance, multiple depths, bounded cycles, model scope and unsupported models. tests/test_hybrid_retrieval.py preserves the existing mode behavior. Current benchmark evidence is in data/reports/graphfix_c_tiered.json.

This is bounded documentary traversal, not causal inference or a full device/system/subsystem ontology. Generic extracted categories and replacement-title entities cannot establish symptom causation. Approved diagnostic rules are a separate, explicit boundary.
