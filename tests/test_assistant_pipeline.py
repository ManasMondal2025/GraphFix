import json
import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from src.app.main import app, get_retriever
from src.generation.answer import (AnswerGenerationError,
                                   generate_answer,
                                   drop_uncited_safety_notes,
                                   order_repair_steps,
                                   prepare_evidence, validate_answer)
from src.retrieval.local_graph import LocalGraph


HITS = [
    {"doc_id": "3533", "step_id": "2", "order": 1, "title": "Washer disassembly",
     "source_url": "https://example.com/3533", "text": "Unplug the washer."},
    {"doc_id": "3533", "step_id": "1", "order": 0, "title": "Washer disassembly",
     "source_url": "https://example.com/3533", "text": "Check the door latch."},
]


class FakeCompletions:
    def create(self, **kwargs):
        self.request = kwargs
        payload = {"quote": "Check the door latch.", "source_id": "S1"}
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(payload)))])


class PipelineTests(unittest.TestCase):
    def test_evidence_and_llm_citations(self):
        fake = FakeCompletions()
        client = SimpleNamespace(chat=SimpleNamespace(completions=fake))
        answer = generate_answer("How do I disassemble the washer?", HITS, client=client, model="test-model")
        self.assertEqual([source["order"] for source in answer["sources"]], [0, 1])
        self.assertEqual(fake.request["model"], "test-model")
        self.assertEqual(answer["repair_steps"][0]["citations"], ["S1"])
        self.assertIn("Check", answer["repair_steps"][0]["instruction"])

    def test_missing_test_result_does_not_yield_a_diagnosis(self):
        fake = FakeCompletions()
        client = SimpleNamespace(chat=SimpleNamespace(completions=fake))
        intake = {"model": "Kenmore HE3", "symptom": "door lock error",
                  "observed_test": ""}
        answer = generate_answer("How do I disassemble the washer?", HITS,
                                 client=client, model="test-model", intake=intake)
        self.assertEqual(answer["diagnosis"], "")
        self.assertEqual(answer["diagnosis_citations"], [])
        self.assertIn("remain unconfirmed", answer["uncertainty"])

    def test_groq_http_request_and_response_without_network(self):
        requests = []
        def respond(request):
            requests.append(json.loads(request.content))
            answer = {"quote": "Check the door latch.", "source_id": "S1"}
            return httpx.Response(200, json={"id": "chatcmpl-test", "object": "chat.completion",
                                             "created": 0, "model": "test-model", "choices": [{
                                                 "index": 0, "finish_reason": "stop",
                                                 "message": {"role": "assistant",
                                                             "content": json.dumps(answer)}}]})
        with patch.dict(os.environ, {"GROQ_API_KEY": "test-key", "LLM_PROVIDER": "groq"}):
            with httpx.Client(transport=httpx.MockTransport(respond)) as http_client:
                result = generate_answer("How do I disassemble the washer?", HITS,
                                         provider="groq", model="test-model", http_client=http_client)
        self.assertEqual(result["summary_citations"], ["S1"])
        self.assertEqual(requests[0]["response_format"], {"type": "json_object"})
        self.assertIn("S1", requests[0]["messages"][1]["content"])

    def test_ollama_request_and_response_without_network(self):
        requests = []
        def respond(request):
            requests.append(json.loads(request.content))
            answer = {"quote": "Check the door latch.", "source_id": "S1"}
            return httpx.Response(200, json={"message": {"role": "assistant",
                                                         "content": json.dumps(answer)}})
        with httpx.Client(transport=httpx.MockTransport(respond)) as http_client:
            result = generate_answer("How do I disassemble the washer?", HITS, provider="ollama",
                                     model="qwen2.5:7b", http_client=http_client)
        self.assertEqual(result["summary_citations"], ["S1"])
        self.assertEqual(requests[0]["model"], "qwen2.5:7b")
        self.assertEqual(requests[0]["format"], "json")

    def test_unknown_citation_and_reversed_steps_rejected(self):
        evidence = prepare_evidence(HITS)
        base = {"diagnosis": "", "diagnosis_citations": [], "safety_notes": [],
                "uncertainty": "Need more information."}
        with self.assertRaises(AnswerGenerationError):
            validate_answer({**base, "repair_steps": [{"instruction": "Guess", "citations": ["S9"]}]}, evidence)
        with self.assertRaises(AnswerGenerationError):
            validate_answer({**base, "repair_steps": [
                {"instruction": "Second", "citations": ["S2"]},
                {"instruction": "First", "citations": ["S1"]}]}, evidence)
        with self.assertRaises(AnswerGenerationError):
            validate_answer({**base, "repair_steps": [],
                             "safety_notes": [{"note": "Disconnect power.", "citations": []}]}, evidence)

    def test_cited_steps_can_be_restored_to_manual_order(self):
        evidence = prepare_evidence(HITS)
        payload = {"repair_steps": [{"instruction": "Later", "citations": ["S2"]},
                                    {"instruction": "Earlier", "citations": ["S1"]}]}
        ordered = order_repair_steps(payload, evidence)
        self.assertEqual([step["instruction"] for step in ordered["repair_steps"]],
                         ["Earlier", "Later"])

    def test_disputed_meter_rule_is_flagged_and_rejected(self):
        from src.retrieval.hybrid import HybridRetriever
        retriever = HybridRetriever(graph=LocalGraph())
        info = retriever.metadata["STEP_4913_22711"]
        hit = {"graph_step_id": "STEP_4913_22711", "doc_id": info["doc_id"],
               "step_id": info["step_id"], "order": int(info["order"]),
               "title": info["title"], "source_url": info["source_url"],
               "text": info["text_clean"]}
        evidence = prepare_evidence([hit])
        self.assertTrue(evidence[0]["quality_flag"])
        self.assertNotIn("needs to be replaced", evidence[0]["text"])
        with self.assertRaises(AnswerGenerationError):
            validate_answer({"diagnosis": "A reading of 0 means the element failed and needs replacement.",
                             "diagnosis_citations": ["S1"], "repair_steps": [],
                             "safety_notes": [], "uncertainty": ""}, evidence)
        with self.assertRaises(AnswerGenerationError):
            validate_answer({"diagnosis": "An open circuit may explain the symptom.",
                             "diagnosis_citations": ["S1"],
                             "repair_steps": [{"instruction": "Replace the heating element.",
                                               "citations": ["S1"]}],
                             "safety_notes": [], "uncertainty": "Verify the meter reading."},
                            evidence)

    def test_uncited_safety_note_is_removed(self):
        payload = {"safety_notes": [{"note": "Unsupported warning", "citations": []},
                                    {"note": "Cited warning", "citations": ["S2"]}]}
        cleaned = drop_uncited_safety_notes(payload, prepare_evidence(HITS))
        self.assertEqual(len(cleaned["safety_notes"]), 1)
        self.assertEqual(cleaned["safety_notes"][0]["note"], "Cited warning")
        self.assertTrue(cleaned["validation_warnings"])

    def test_local_graph_has_neighbors(self):
        graph = LocalGraph()
        rows = graph.neighbors(["STEP_3533_16904"])
        self.assertEqual(rows[0]["manual_id"], "MAN_3533")
        self.assertEqual(rows[0]["following_id"], "STEP_3533_17145")
        self.assertTrue(graph.matching_steps(["washer", "door"], 10))

    def test_answer_context_keeps_retrieved_steps_without_safety_injection(self):
        from src.retrieval.hybrid import HybridRetriever
        retriever = HybridRetriever(graph=LocalGraph())
        first = retriever.metadata["STEP_3533_16904"]
        hit = {"chunk_id": "STEP_3533_16904", "graph_step_id": "STEP_3533_16904",
               "doc_id": first["doc_id"], "step_id": first["step_id"],
               "order": int(first["order"]), "title": first["title"],
               "category": first["category"], "text": first["text_clean"],
               "source_url": first["source_url"], "retrieved_by": ["vector"]}
        context = retriever.answer_context([hit])
        self.assertEqual([item["graph_step_id"] for item in context], ["STEP_3533_16904"])
        other = {**hit, "doc_id": "4343", "graph_step_id": "STEP_4343_20075"}
        self.assertTrue(all(item["doc_id"] == "3533" for item in
                            retriever.answer_context([hit, other])))

    def test_tiered_answer_context_recovers_short_manual(self):
        from src.retrieval.hybrid import HybridRetriever
        retriever = HybridRetriever(graph=LocalGraph())
        hits = retriever.search("Keurig K75 water pump replacement",
                                mode="tiered_graph", limit=8)
        context = retriever.answer_context(hits, expand_manual=True)
        self.assertEqual({hit["order"] for hit in context}, {0, 1, 2, 3})
        self.assertTrue(all(hit["doc_id"] == "4343" for hit in context))

    def test_answer_context_includes_intermediate_access_steps(self):
        from src.retrieval.hybrid import HybridRetriever
        retriever = HybridRetriever(graph=LocalGraph())
        hits = retriever.search("Cuisinart DFP-14BCN safety switch",
                                mode="graph", limit=8)
        context = retriever.answer_context(hits, expand_manual=True)
        self.assertEqual({hit["order"] for hit in context}, set(range(11)))

    def test_api_serves_demo_and_sources_without_llm_key(self):
        get_retriever.cache_clear()
        with patch.dict(os.environ, {"GRAPH_SOURCE": "csv"}, clear=True):
            client = TestClient(app)
            self.assertEqual(client.get("/").status_code, 200)
            health = client.get("/api/health").json()
            self.assertEqual(health["graph_source"], "csv")
            response = client.post("/api/assist", json={
                "question": "Keurig K75 water pump replacement", "model": "Keurig K75",
                "symptom": "water pump replacement",
                "mode": "graph", "limit": 3})
            self.assertEqual(response.status_code, 200)
            body = response.json()
            self.assertEqual(body["answer_status"], "safety_blocked")
            self.assertEqual(len(body["sources"]), 3)
            self.assertEqual(body["sources"][0]["doc_id"], "4343")
            tiered = client.post("/api/assist", json={
                "question": "Roomba 4100 filter clogged with dust",
                "model": "Roomba 4100", "symptom": "filter clogged with dust",
                "mode": "tiered_graph", "limit": 5, "generate": False})
            self.assertEqual(tiered.status_code, 200)
            self.assertEqual(tiered.json()["sources"][0]["doc_id"], "3936")
        get_retriever.cache_clear()

    def test_api_keeps_sources_when_llm_validation_fails(self):
        get_retriever.cache_clear()
        with patch.dict(os.environ, {"GRAPH_SOURCE": "csv", "LLM_PROVIDER": "ollama"}, clear=True):
            with patch("src.app.main.generate_answer", side_effect=AnswerGenerationError("bad citation")):
                response = TestClient(app).post("/api/assist", json={
                    "question": "How do I inspect the turning gears?",
                    "model": "Rival Mini Chopper MC-67BL",
                    "symptom": "turning gears slip",
                    "mode": "graph", "limit": 3})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["answer_status"], "failed")
        self.assertGreaterEqual(len(response.json()["sources"]), 3)
        get_retriever.cache_clear()

    def test_api_reports_unavailable_local_llm_separately(self):
        get_retriever.cache_clear()
        with patch.dict(os.environ, {"GRAPH_SOURCE": "csv", "LLM_PROVIDER": "ollama"}, clear=True):
            with patch("src.app.main.generate_answer", side_effect=httpx.ConnectError("refused")):
                body = TestClient(app).post("/api/assist", json={
                    "question": "How do I inspect the turning gears?",
                    "model": "Rival Mini Chopper MC-67BL", "symptom": "turning gears slip",
                    "mode": "graph"}).json()
        self.assertEqual(body["answer_status"], "llm_unavailable")
        self.assertIn("Start Ollama", body["answer_error"])
        self.assertTrue(body["sources"])
        get_retriever.cache_clear()

    def test_api_blocks_hazardous_procedure_before_llm(self):
        get_retriever.cache_clear()
        partial = {"diagnosis": "", "diagnosis_citations": [], "repair_steps": [],
                   "safety_notes": [], "uncertainty": "Generated from cited evidence.",
                   "sources": []}
        with patch.dict(os.environ, {"GRAPH_SOURCE": "csv", "LLM_PROVIDER": "ollama"}, clear=True):
            with patch("src.app.main.generate_answer", return_value=partial) as generator:
                body = TestClient(app).post("/api/assist", json={
                    "question": "How do I inspect the plunger?",
                    "model": "Wolf Gourmet WGTR102S",
                    "symptom": "slide assist plunger is stuck", "mode": "graph"}).json()
        self.assertEqual(body["answer_status"], "safety_blocked")
        generator.assert_not_called()
        self.assertTrue(body["sources"])
        self.assertTrue(all(not hit["text"] for hit in body["sources"]))
        get_retriever.cache_clear()

    def test_api_gates_missing_details_and_hazardous_requests(self):
        get_retriever.cache_clear()
        partial = {"diagnosis": "", "diagnosis_citations": [], "repair_steps": [],
                   "safety_notes": [], "uncertainty": "Generated from cited evidence.",
                   "sources": []}
        with patch.dict(os.environ, {"GRAPH_SOURCE": "csv", "LLM_PROVIDER": "ollama"}, clear=True):
            with patch("src.app.main.generate_answer", return_value=partial) as generator:
                client = TestClient(app)
                missing = client.post("/api/assist", json={
                    "question": "Keurig K75 pump replacement", "mode": "graph"}).json()
                mismatch = client.post("/api/assist", json={
                    "question": "How do I clean the Roomba 4100 air filter?",
                    "model": "Keurig K75", "symptom": "air filter clogged",
                    "mode": "tiered_graph"}).json()
                hazard = client.post("/api/assist", json={
                    "question": "How do I probe live voltage at the door lock?",
                    "model": "Kenmore Elite HE3", "symptom": "door lock error",
                    "mode": "graph"}).json()
        self.assertEqual(missing["answer_status"], "needs_details")
        self.assertEqual(missing["intake"]["status"], "needs_details")
        self.assertEqual(mismatch["answer_status"], "model_mismatch")
        self.assertEqual(hazard["answer_status"], "safety_blocked")
        self.assertEqual(generator.call_count, 0)
        self.assertTrue(hazard["sources"])
        get_retriever.cache_clear()


if __name__ == "__main__":
    unittest.main()
