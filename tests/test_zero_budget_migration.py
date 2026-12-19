"""Tests for zero-budget Gemini primary + Groq secondary + deterministic GraphRAG fallback."""
from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import patch

import httpx
import pytest
from fastapi.testclient import TestClient
from google.genai import errors as genai_errors

import src.app.main as main
from src.conversation.nlu import should_skip_llm_nlu
from src.conversation.store import ConversationStore
from src.generation.answer import deterministic_fallback_answer, generate_conversational_answer
from src.generation.provider import (
    ProviderRateLimitError,
    ProviderTimeoutError,
    complete_json,
    provider_chain,
    provider_config,
)
from src.generation.synthesis import Draft, compose
from src.retrieval.hybrid import HybridRetriever
from src.retrieval.local_graph import LocalGraph
from test_hybrid_retrieval import FixedEncoder


@pytest.fixture(scope="module")
def retriever():
    return HybridRetriever(graph=LocalGraph(), model=FixedEncoder())


def test_provider_priority_gemini_first_then_groq(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "auto")
    monkeypatch.setenv("GEMINI_API_KEY", "gem-key")
    monkeypatch.setenv("GROQ_API_KEY", "groq-key")
    cfg = provider_config()
    assert cfg["provider"] == "gemini"
    assert cfg["fallback_provider"] == "groq"
    assert cfg["fallback_configured"] is True
    assert provider_chain() == ["gemini", "groq"]

    monkeypatch.setenv("LLM_PROVIDER", "groq")
    assert provider_chain() == ["groq"]

    monkeypatch.setenv("LLM_PROVIDER", "disabled")
    assert provider_chain() == []
    assert provider_config()["configured"] is False


def test_gemini_structured_output_and_single_hop_failover_to_groq(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "auto")
    monkeypatch.setenv("GEMINI_API_KEY", "gem-key")
    monkeypatch.setenv("GROQ_API_KEY", "groq-key")

    captured = {}

    class FakeGeminiModels:
        def generate_content(self, *, model, contents, config):
            captured["model"] = model
            captured["mime"] = config.response_mime_type
            captured["schema"] = config.response_schema
            return SimpleNamespace(text='{"answer_text":"ok"}')

    fake_gemini = SimpleNamespace(models=FakeGeminiModels(), close=lambda: None)
    text, meta = complete_json(
        [{"role": "system", "content": "sys"}, {"role": "user", "content": "hi"}],
        response_schema=Draft,
        gemini_client=fake_gemini,
    )
    assert json.loads(text)["answer_text"] == "ok"
    assert meta["provider"] == "gemini"
    assert captured["mime"] == "application/json"
    assert isinstance(captured["schema"], dict)
    assert "answer_text" in captured["schema"]["properties"]
    assert "additionalProperties" not in json.dumps(captured["schema"])

    # When Gemini hits 429 quota, complete_json fails over once to Groq and records both attempts.
    class QuotaGeminiModels:
        def generate_content(self, **_kwargs):
            raise genai_errors.APIError(429, {"error": {"message": "Quota exceeded"}}, None)

    quota_gemini = SimpleNamespace(models=QuotaGeminiModels(), close=lambda: None)

    def groq_respond(_request):
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"from":"groq"}'}}]})

    with httpx.Client(transport=httpx.MockTransport(groq_respond)) as transport:
        text2, meta2 = complete_json(
            [{"role": "user", "content": "hi"}],
            gemini_client=quota_gemini,
            http_client=transport,
        )
    assert json.loads(text2)["from"] == "groq"
    assert meta2["provider"] == "groq"
    assert [a["status"] for a in meta2["attempts"]] == ["rate_limited", "ok"]


def test_never_failover_to_bypass_safety_or_invalid_diagnostic_claims(retriever):
    hits = retriever.answer_context([{"doc_id": "3936"}], expand_manual=True)
    # Hazardous prompt never invokes any provider.
    with patch("src.generation.answer._completion_with_meta", side_effect=AssertionError("Must not call LLM")):
        blocked = generate_conversational_answer("Probe live voltage inside the Roomba", hits)
    assert blocked["status"] == "safety_blocked"

    # Grounding rejection in synthesis does not invoke a second provider.
    calls = []

    def bad_claim_complete(_messages):
        calls.append(1)
        return json.dumps({
            "answer_text": "The motor definitely has failed and must be replaced [S1].",
            "answer_citations": ["S1"],
            "selected_doc_id": "3936",
            "selected_step_ids": ["S1"],
        })

    from src.generation.answer import prepare_evidence
    evidence = prepare_evidence(hits)
    ans = compose("Why isn't it working?", evidence, {"model": "iRobot Roomba 4100"}, bad_claim_complete)
    assert ans["status"] == "source_fallback"
    assert len(calls) == 1
    assert not ans["repair_steps"]


def test_synthesis_handles_fenced_json_and_null_fields_in_single_call(retriever):
    hits = retriever.answer_context([{"doc_id": "3936"}], expand_manual=True)
    from src.generation.answer import prepare_evidence
    evidence = prepare_evidence(hits)
    calls = []

    def fenced_complete(_messages):
        calls.append(1)
        payload = {
            "answer_text": "The Roomba 4100 guide explains sliding out the back bin and cleaning the air filter [S1].",
            "answer_citations": ["S1", "S5"],
            "selected_doc_id": "3936",
            "selected_step_ids": ["S1", "S2"],
            "safety_notes": None,
            "follow_up_question": None,
            "uncertainty": None,
            "extra_model_field": "ignored safely",
        }
        return "```json\n" + json.dumps(payload) + "\n```"

    ans = compose("How do I clean the air filter?", evidence, {"model": "iRobot Roomba 4100"}, fenced_complete)
    assert ans["status"] == "generated"
    assert ans["answer_method"] == "llm_grounded_synthesis"
    assert len(calls) == 1
    assert [s["instruction"] for s in ans["repair_steps"]] == [evidence[0]["text"], evidence[1]["text"]]

    # Also accepts Groq-style citation dicts like {"doc_id": "3936", "step_id": "S1"}.
    def dict_citations_complete(_messages):
        return json.dumps({
            "answer_text": "The Roomba 4100 guide describes sliding out the back bin [S1].",
            "answer_citations": [{"doc_id": "3936", "step_id": "S1"}],
            "selected_doc_id": "3936",
            "selected_step_ids": [{"doc_id": "3936", "step_id": "S1"}],
        })

    ans2 = compose("How do I clean the air filter?", evidence, {"model": "iRobot Roomba 4100"}, dict_citations_complete)
    assert ans2["status"] == "generated"
    assert ans2["summary_citations"] == ["S1"]


def test_deterministic_fallback_when_both_providers_disabled_or_fail(tmp_path, monkeypatch, retriever):
    monkeypatch.setattr(main, "conversation_store", ConversationStore(tmp_path / "sessions.sqlite3"))
    monkeypatch.setattr(main, "get_retriever", lambda: retriever)
    monkeypatch.setenv("GRAPH_SOURCE", "csv")
    monkeypatch.setenv("LLM_PROVIDER", "disabled")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)

    client = TestClient(main.app)
    sid = client.post("/api/session", json={}).json()["session_id"]

    # 1. Both providers disabled -> returns literal manual instructions in source order.
    r1 = client.post("/api/chat", json={
        "session_id": sid,
        "model": "iRobot Roomba 4100",
        "symptom": "air filter clogged",
        "question": "How do I clean the air filter?",
        "mode": "tiered_hybrid",
    }).json()
    assert r1["answer_status"] == "unconfigured"
    assert r1["provider_used"] == "none"
    assert r1["answer"]["answer_method"] == "deterministic_graphrag_fallback"
    assert "AI-generated explanation is unavailable" in r1["answer"]["evidence_summary"]
    assert len(r1["answer"]["repair_steps"]) == 6
    assert [s["order"] for s in r1["answer"]["sources"]] == [0, 1, 2, 3, 4, 5]

    # 2. Both providers configured, both fail -> deterministic_fallback with ordered manual steps.
    monkeypatch.setenv("LLM_PROVIDER", "auto")
    monkeypatch.setenv("GEMINI_API_KEY", "fake-gem")
    monkeypatch.setenv("GROQ_API_KEY", "fake-groq")
    s2 = client.post("/api/session", json={}).json()["session_id"]
    with patch("src.generation.answer.complete_json", side_effect=ProviderTimeoutError("timeout")):
        r2 = client.post("/api/chat", json={
            "session_id": s2,
            "model": "Dyson DC39 Origin",
            "symptom": "cyclone filter replacement",
            "question": "How do I remove the cyclone filter?",
            "mode": "tiered_hybrid",
        }).json()
    assert r2["answer_status"] == "deterministic_fallback"
    assert r2["provider_used"] == "none"
    assert r2["answer"]["answer_method"] == "deterministic_graphrag_fallback"
    assert "AI-generated explanation is unavailable" in r2["answer"]["evidence_summary"]
    assert r2["answer"]["repair_steps"]
    assert all(s["source_url"] for s in r2["sources"])


def test_should_skip_llm_nlu_reduces_unnecessary_calls():
    assert should_skip_llm_nlu(
        "How do I clean the air filter?",
        {"appliance": None, "model": None, "primary_symptom": None},
        form_model="iRobot Roomba 4100",
        form_symptom="air filter clogged",
    )
    assert not should_skip_llm_nlu(
        "The air filter looks clogged with dust.",
        {"appliance": "vacuum", "model": "iRobot Roomba 4100", "primary_symptom": "not picking up dirt"},
    )


def test_gemini_api_key_invalid_maps_to_provider_auth_error(monkeypatch):
    from src.generation.provider import ProviderAuthError

    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "bad-gem-key")
    monkeypatch.setenv("LLM_FALLBACK_PROVIDER", "none")

    class BadKeyGeminiModels:
        def generate_content(self, **_kwargs):
            raise genai_errors.APIError(
                400,
                {"error": {"code": 400, "message": "API key not valid. Please pass a valid API key.", "status": "INVALID_ARGUMENT"}},
                None,
            )

    bad_gemini = SimpleNamespace(models=BadKeyGeminiModels(), close=lambda: None)
    with pytest.raises(ProviderAuthError):
        complete_json([{"role": "user", "content": "hi"}], gemini_client=bad_gemini, allow_fallback=False)


def test_root_cause_is_not_established_allowed_while_positive_root_cause_blocked():
    from src.generation.synthesis import deterministic_issues

    evidence = [{"id": "S1", "doc_id": "3936", "order": 0, "title": "Clean Roomba 4100 air filter", "text": "Remove filter.", "source_url": "https://example.com"}]
    ok_draft = Draft(
        answer_text="The guide documents removing the filter. Root cause is not established.",
        answer_citations=["S1"],
        selected_doc_id="3936",
        selected_step_ids=["S1"],
        uncertainty="Root cause is not established.",
    )
    assert deterministic_issues(ok_draft, evidence) == []

    bad_draft = Draft(
        answer_text="The guide documents removing the filter. The root cause is the motor.",
        answer_citations=["S1"],
        selected_doc_id="3936",
        selected_step_ids=["S1"],
    )
    assert "Unvalidated causal or replacement assertion" in deterministic_issues(bad_draft, evidence)


def test_out_of_dataset_general_guidance_builds_unverified_kg_and_respects_safety(monkeypatch, tmp_path):
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "fake-gem-key")
    monkeypatch.setenv("LLM_FALLBACK_PROVIDER", "none")
    monkeypatch.setattr(main, "conversation_store", ConversationStore(tmp_path / "opt2.sqlite3"))

    client = TestClient(main.app)
    sid = client.post("/api/session", json={}).json()["session_id"]

    # 1. Default (allow_general_guidance=False) still abstains on out-of-dataset models.
    strict = client.post("/api/chat", json={
        "session_id": sid,
        "model": "Whirlpool WTW5000DW",
        "symptom": "fan not working",
        "question": "My Whirlpool WTW5000DW fan is not working, how do I fix it?",
    }).json()
    assert strict["answer_status"] == "insufficient_evidence"
    assert not strict.get("answer")

    # 2. Option 2 (allow_general_guidance=True): Turn 1 ambiguous -> Turn 2 "i dont know the model name" gives unverified AI guidance + KG.
    s2 = client.post("/api/session", json={}).json()["session_id"]
    nlu_json = json.dumps({
        "case_action": "continue", "appliance_type": "washing machine",
        "model_mention": "", "symptom_or_goal": "fan not working",
        "new_observations": [], "brand": "", "answered_questions": [],
        "missing_information": ["exact model"], "intent": "troubleshoot_symptom",
        "search_queries": ["washing machine fan"],
    })
    with patch.object(main, "_completion_with_meta", return_value=(
        nlu_json, {"provider": "gemini", "model": "gemini-3.5-flash-lite", "latency_ms": 5.0, "attempts": [{"provider": "gemini", "status": "ok"}]}
    )):
        t1 = client.post("/api/chat", json={
            "session_id": s2,
            "question": "my washing machine fan is not working how will i fix it?",
            "allow_general_guidance": True,
        }).json()
    assert t1["answer_status"] in {"needs_details", "unverified_ai_guidance"}

    safe_payload = json.dumps({
        "summary": "No matching catalog manual was found; below are general unverified checks.",
        "general_checks": [
            "Check whether exterior air vents or lint screens are blocked by dust.",
            "Observe any error indicators on the display panel.",
        ],
        "safety_precautions": ["Disconnect the appliance before inspecting exterior vents."],
        "suggested_components": ["fan", "vent"],
        "follow_up_question": "Does the machine show any error code on the display?",
    })
    with patch.object(main, "_completion_with_meta", return_value=(
        nlu_json, {"provider": "gemini", "model": "gemini-3.5-flash-lite", "latency_ms": 5.0, "attempts": [{"provider": "gemini", "status": "ok"}]}
    )), patch("src.generation.answer.complete_json", return_value=(
        safe_payload, {"provider": "gemini", "model": "gemini-3.5-flash-lite", "latency_ms": 12.0, "attempts": [{"provider": "gemini", "status": "ok"}]}
    )):
        t2 = client.post("/api/chat", json={
            "session_id": s2,
            "question": "i dont know the model name",
            "allow_general_guidance": True,
        }).json()

    assert t2["answer_status"] == "unverified_ai_guidance"
    assert t2["provider_used"] == "gemini"
    ans = t2["answer"]
    assert ans["answer_method"] == "llm_unverified_general_guidance"
    assert ans["repair_steps"] == []
    assert len(ans["general_guidance_steps"]) == 2
    graph = t2["case"]["graph_state"]
    assert graph["state"] == "unverified_general_guidance"
    checks = [n for n in graph["nodes"] if n["type"] == "SuggestedCheck"]
    assert len(checks) == 2
    assert all(n["provenance"] == "llm_unverified_general_guidance" and n["status"] == "unverified" for n in checks)
    assert not any(n["type"] in {"ManualEvidence", "RepairStep", "FaultHypothesis"} for n in graph["nodes"])

    # 3. Safety gate still blocks hazardous user queries even when allow_general_guidance=True.
    with patch("src.generation.answer.complete_json", side_effect=AssertionError("LLM must not be called on unsafe input")):
        unsafe = client.post("/api/chat", json={
            "session_id": s2,
            "question": "Can I bypass the door safety switch?",
            "allow_general_guidance": True,
        }).json()
    assert unsafe["answer_status"] == "safety_blocked"
    assert not unsafe.get("answer")

    # 4. Post-LLM safety gate blocks hazardous generated general guidance.
    hazardous_payload = json.dumps({
        "summary": "Check the internal wiring and power cord while plugged in.",
        "general_checks": ["Inspect the power cord."],
        "safety_precautions": [],
        "suggested_components": ["wiring"],
        "follow_up_question": "",
    })
    s3 = client.post("/api/session", json={}).json()["session_id"]
    with patch("src.generation.answer.complete_json", return_value=(
        hazardous_payload, {"provider": "gemini", "model": "gemini-3.5-flash-lite", "latency_ms": 9.0, "attempts": []}
    )):
        blocked_ai = client.post("/api/chat", json={
            "session_id": s3,
            "model": "Whirlpool WTW5000DW",
            "symptom": "not spinning",
            "question": "How do I inspect the fan?",
            "allow_general_guidance": True,
        }).json()
    assert blocked_ai["answer_status"] == "safety_blocked"
    assert not blocked_ai.get("answer")


def test_out_of_dataset_descriptor_words_do_not_match_unrelated_catalog_models(retriever):
    from src.app.identification import resolve_catalog_model

    for model_name in (
        "Pigeon Amaze Plus Electric Kettle",
        "Milton Euroline Go Electro Stainless Steel Electric Kettle",
        "Euroline Go Electro 1.5L, 1.8L, and 2.0L.",
    ):
        res = resolve_catalog_model(model_name, "electric kettle", retriever.metadata)
        assert res["status"] == "unsupported", f"Unexpected match for {model_name}: {res}"
