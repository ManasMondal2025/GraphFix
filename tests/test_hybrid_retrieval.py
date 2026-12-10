"""Integration checks against the saved FAISS artifacts with a graph stand-in."""

import unittest

import numpy as np

from src.retrieval.hybrid import HybridRetriever, query_terms
from src.retrieval.local_graph import LocalGraph


class FixedEncoder:
    def __init__(self):
        self.embedding = np.load("data/vector_dataset/embeddings.npy", mmap_mode="r")[:1].copy()

    def encode(self, texts, **kwargs):
        return self.embedding


class GraphStandIn:
    def __init__(self):
        self.requests = []

    def matching_steps(self, terms, limit):
        self.requests.append((terms, limit))
        return [{"step_id": "STEP_3533_17145", "match_name": "door lock error",
                 "match_type": "Problem", "overlap": 2}]

    def neighbors(self, step_ids):
        self.requests.append(step_ids)
        return [{"seed_id": "STEP_3533_16904", "manual_id": "MAN_3533",
                 "previous_id": None, "following_id": "STEP_3533_17145",
                 "step_entities": ["t20 torx screwdriver"],
                 "manual_entities": ["door lock error"]}]


class HybridRetrievalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.graph = GraphStandIn()
        cls.retriever = HybridRetriever(graph=cls.graph, model=FixedEncoder())

    def test_mapping_and_vector_search(self):
        hits = self.retriever.search("washer door lock", mode="vector", limit=1)
        self.assertEqual(hits[0]["graph_step_id"], "STEP_3533_16904")
        self.assertEqual(hits[0]["retrieved_by"], ["vector"])
        self.assertEqual(hits[0]["source_url"].split("/")[-1], "3533")

    def test_graph_only_uses_direct_matches(self):
        hits = self.retriever.search("door lock", mode="graph", limit=1)
        self.assertEqual(hits[0]["graph_step_id"], "STEP_3533_17145")
        self.assertEqual(hits[0]["graph_matches"][0]["type"], "Problem")
        self.assertIsNone(hits[0]["cosine_similarity"])

    def test_hybrid_fuses_and_includes_adjacent_step(self):
        hits = self.retriever.search("washer door lock", mode="hybrid", limit=3)
        by_id = {hit["graph_step_id"]: hit for hit in hits}
        self.assertIn("STEP_3533_16904", by_id)
        self.assertIn("STEP_3533_17145", by_id)
        self.assertEqual(by_id["STEP_3533_16904"]["retrieved_by"], ["vector", "graph"])
        self.assertIn("AdjacentStep", [x["type"] for x in
                                        by_id["STEP_3533_17145"]["graph_matches"]])

    def test_query_validation_and_terms(self):
        self.assertEqual(query_terms("How do I fix my HE3 door lock?"), ["he3", "door", "lock"])
        with self.assertRaises(ValueError):
            self.retriever.search(" ")
        with self.assertRaises(ValueError):
            self.retriever.search("washer", limit=0)

    def test_tiered_graph_diversifies_manuals(self):
        retriever = HybridRetriever(graph=LocalGraph(), model=FixedEncoder())
        question = "Roomba 4100 filter clogged with dust"
        flat = retriever.search(question, mode="graph", limit=5)
        tiered = retriever.search(question, mode="tiered_graph", limit=5)
        self.assertNotIn("3936", [hit["doc_id"] for hit in flat])
        self.assertEqual(tiered[0]["doc_id"], "3936")
        self.assertGreater(len({hit["doc_id"] for hit in tiered}), 1)


if __name__ == "__main__":
    unittest.main()
