"""Tests for natural Multi-Tier GraphRAG conversational workflow and model linking."""
import json
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

import src.app.main as main
from src.app.identification import extract_model_from_text, resolve_catalog_model
from src.conversation.nlu import understand_turn
from src.conversation.store import ConversationStore
from src.generation.answer import generate_conversational_answer, prepare_evidence
from src.generation.grounded import compose_conversational_answer
from src.retrieval.hybrid import HybridRetriever
from src.retrieval.local_graph import LocalGraph
from test_hybrid_retrieval import FixedEncoder


@pytest.fixture(scope="module")
def retriever():
    return HybridRetriever(graph=LocalGraph(), model=FixedEncoder())


def test_resolve_catalog_model_handles_natural_names_and_strict_abstention(retriever):
    # Natural device-word suffixes and punctuation variations match exact catalog entries.
    roomba = resolve_catalog_model("Roomba 4100 vacuum", None, retriever.metadata)
    assert roomba["status"] == "exact"
    assert roomba["matched_label"] == "iRobot Roomba 4100"
    assert "3936" in roomba["doc_ids"]

    delonghi = resolve_catalog_model("DeLonghi EC155 espresso machine", None, retriever.metadata)
    assert delonghi["status"] == "exact"
    assert delonghi["matched_label"] == "De'Longhi EC155"

    # Non-numeric catalog categories also resolve when named directly.
    bissell = resolve_catalog_model("Bissell Pet Hair Eraser", None, retriever.metadata)
    assert bissell["status"] == "exact"
    assert bissell["matched_label"] == "Bissell Pet Hair Eraser"

    # Brand-only query returns ambiguous candidates rather than guessing one model.
    brand = resolve_catalog_model("Roomba", None, retriever.metadata)
    assert brand["status"] == "ambiguous"
    assert len(brand["candidates"]) >= 3

    # Unknown or adjacent model numbers strictly abstain.
    unknown = resolve_catalog_model("iRobot Roomba 4101", None, retriever.metadata)
    assert unknown["status"] == "unsupported"
    fictional = resolve_catalog_model("Fictional ZX729183", None, retriever.metadata)
    assert fictional["status"] == "unsupported"

    # Free-text extraction finds natural brand+model mentions.
    assert extract_model_from_text("My Roomba 4100 won't pick up dirt", retriever.metadata) == "iRobot Roomba 4100"


def test_multi_manual_graph_context_and_tiered_retrieval(retriever):
    hits = retriever.search(
        "Roomba 4100 not picking up dust",
        mode="tiered_hybrid",
        model="Roomba 4100 vacuum",
        extra_queries=["Roomba 4100 air filter"],
        limit=8,
    )
    assert hits
    assert all(h["category"] == "iRobot Roomba 4100" for h in hits)
    context = retriever.answer_context(hits, expand_manual=True, max_manuals=3)
    assert any(c.get("graph_summary") is not None for c in context)
    assert any(str(c["doc_id"]) == "3936" for c in context)


def test_understand_turn_llm_and_safe_fallback():
    case = {"appliance": "vacuum", "model": "iRobot Roomba 4100", "primary_symptom": "not sucking dirt", "observations": []}
    llm_payload = {
        "case_action": "continue",
        "appliance_type": "robot vacuum",
        "model_mention": None,
        "symptom_or_goal": None,
        "new_observations": ["The filter looks super dusty and clogged"],
        "intent": "follow_up_answer",
        "search_queries": ["Roomba 4100 air filter clean", "Roomba 4100 dust bin"],
    }
    res = understand_turn(
        "The filter looks super dusty and clogged",
        case,
        [],
        complete=lambda _msgs: json.dumps(llm_payload),
    )
    assert res.source == "llm"
    assert res.new_observations == ["The filter looks super dusty and clogged"]
    assert res.search_queries == ["Roomba 4100 air filter clean", "Roomba 4100 dust bin"]

    # Invalid JSON falls back cleanly without crashing.
    fb = understand_turn("The filter looks clogged", case, [], complete=lambda _msgs: "not-json")
    assert fb.source == "fallback"
    assert fb.case_action == "continue"

    # Empty case must never ask to clarify a case switch even if LLM suggests clarify_switch.
    empty_case = {"appliance": None, "model": None, "primary_symptom": None, "observations": []}
    empty_turn = understand_turn(
        "how will i clean it?",
        empty_case,
        [],
        complete=lambda _msgs: json.dumps({
            "case_action": "clarify_switch",
            "appliance_type": None,
            "model_mention": None,
            "symptom_or_goal": "clean it",
            "new_observations": [],
            "intent": "repair_procedure",
            "search_queries": ["clean appliance"],
        }),
    )
    assert empty_turn.case_action == "continue"


def test_conversational_synthesis_grounding_prerequisites_and_safe_followups(retriever):
    hits = retriever.answer_context([{"doc_id": "3936"}], expand_manual=True)
    evidence = prepare_evidence(hits)
    last_step = evidence[-1]["id"]

    # LLM selects only the last step, skips earlier prerequisites, and tries a hazardous follow-up.
    def mock_complete(_msgs):
        return json.dumps({
            "answer_text": "You can clean the Roomba 4100 air filter as documented [S1].",
            "answer_citations": ["S1"],
            "selected_doc_id": "3936",
            "selected_step_ids": [last_step],
            "safety_notes": [],
            "follow_up_question": "Can you probe live voltage on the motor?",
            "uncertainty": "The guide does not establish the root cause.",
        })

    result = compose_conversational_answer(
        "My Roomba 4100 filter is dirty, how do I fix it?",
        evidence,
        {"model": "iRobot Roomba 4100", "symptom": "dirty filter", "observations": []},
        mock_complete,
        review_complete=lambda _: json.dumps({"supported": True, "follow_up_supported": False}),
    )
    assert result["answer_method"] == "llm_grounded_synthesis"
    assert len(result["repair_steps"]) == len(evidence)  # Prerequisites automatically retained in order
    assert result["follow_up_question"] == ""  # Hazardous follow-up stripped


def test_conversational_synthesis_blocks_hazard_before_llm(retriever):
    hits = retriever.answer_context([{"doc_id": "3936"}], expand_manual=True)
    with patch("src.generation.answer._completion", side_effect=AssertionError("LLM must not be called")):
        res = generate_conversational_answer("Bypass the safety switch", hits)
    assert res["status"] == "safety_blocked"
    assert all(not h["text"] for h in res["sources"])


def test_chat_natural_multiturn_and_rich_restore(tmp_path, monkeypatch, retriever):
    monkeypatch.setattr(main, "conversation_store", ConversationStore(tmp_path / "sessions.sqlite3"))
    monkeypatch.setattr(main, "get_retriever", lambda: retriever)
    monkeypatch.setenv("GRAPH_SOURCE", "csv")
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    monkeypatch.setenv("GROQ_API_KEY", "test-key")

    calls = []

    def fake_meta(messages, **_kwargs):
        calls.append(messages)
        system = messages[0]["content"]
        if "Independently check" in system:
            text = json.dumps({"supported": True, "follow_up_supported": True})
        elif "extract structured case state" in system:
            user_msg = json.loads(messages[1]["content"])["current_message"]
            if "filter is full of dust" in user_msg:
                text = json.dumps({
                    "case_action": "continue",
                    "appliance_type": "vacuum",
                    "model_mention": None,
                    "symptom_or_goal": None,
                    "new_observations": ["filter is full of dust"],
                    "intent": "follow_up_answer",
                    "search_queries": ["Roomba 4100 air filter clean"],
                })
            else:
                text = json.dumps({
                    "case_action": "continue",
                    "appliance_type": "vacuum",
                    "model_mention": "Roomba 4100",
                    "symptom_or_goal": "not picking up dirt",
                    "new_observations": [],
                    "intent": "troubleshoot_symptom",
                    "search_queries": ["Roomba 4100 air filter", "Roomba 4100 cleaning"],
                })
        else:
            payload = json.loads(messages[1]["content"])
            first_manual = payload["candidate_manuals"][0]
            first_step_id = first_manual["steps"][0]["id"]
            text = json.dumps({
                "answer_text": f"The {first_manual['title']} guide covers cleaning the filter [{first_step_id}].",
                "answer_citations": [first_step_id],
                "selected_doc_id": first_manual["doc_id"],
                "selected_step_ids": [first_step_id],
                "safety_notes": [],
                "follow_up_question": "Does the air filter appear visibly clogged with dust?",
                "uncertainty": "A filter cleaning guide does not confirm the root cause without inspection.",
            })
        return text, {"provider": "groq", "model": "test", "latency_ms": 1.0, "attempts": [{"provider": "groq", "status": "ok"}]}

    monkeypatch.setattr(main, "_completion_with_meta", fake_meta)
    with patch("src.generation.answer._completion_with_meta", side_effect=fake_meta):
        client = TestClient(main.app)
        session = client.post("/api/session", json={}).json()
        sid, cid = session["session_id"], session["active_case_id"]

        # Turn 1: User describes problem naturally without using the model/symptom boxes or strict verbs.
        r1 = client.post("/api/chat", json={
            "session_id": sid,
            "question": "My Roomba 4100 isn't picking up dirt, how do I fix it?",
            "mode": "tiered_hybrid",
        }).json()
        assert r1["answer_status"] == "generated"
        assert r1["case"]["model"] == "iRobot Roomba 4100"
        assert r1["answer"]["answer_method"] == "llm_grounded_synthesis"
        assert r1["next_question"] == "Does the air filter appear visibly clogged with dust?"

        # Turn 2: User naturally answers the follow-up question.
        r2 = client.post("/api/chat", json={
            "session_id": sid,
            "question": "Yes, the filter is full of dust.",
            "mode": "tiered_hybrid",
        }).json()
        assert "filter is full of dust" in r2["case"]["observations"]

        # Switch to a new case, then restore and verify full rich assistant turn persisted.
        client.post("/api/case/new", json={"session_id": sid})
        restored = client.post("/api/case/restore", json={"session_id": sid, "case_id": cid}).json()
        assert restored["active_case"]["model"] == "iRobot Roomba 4100"
        assistant_msgs = [m for m in restored["messages"] if m["role"] == "assistant"]
        assert assistant_msgs
        latest = json.loads(assistant_msgs[-1]["content"])
        assert latest["answer"]["repair_steps"]
        assert latest["sources"]


def test_ambiguous_brand_refines_in_chat_and_safe_primary_manual_not_blocked_by_secondary(tmp_path, monkeypatch, retriever):
    monkeypatch.setattr(main, "conversation_store", ConversationStore(tmp_path / "sessions.sqlite3"))
    monkeypatch.setattr(main, "get_retriever", lambda: retriever)
    monkeypatch.setenv("GRAPH_SOURCE", "csv")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("LLM_PROVIDER", raising=False)

    client = TestClient(main.app)
    session = client.post("/api/session", json={}).json()
    sid = session["session_id"]

    # Ambiguous brand turn stores brand/candidates without locking out subsequent model refinement.
    r1 = client.post("/api/chat", json={
        "session_id": sid,
        "question": "My Roomba vacuum won't pick up dirt, how do I clean it?",
        "model": "Roomba",
    }).json()
    assert r1["answer_status"] == "needs_details"
    assert r1["model_identification"]["candidates"]

    # Clarifying the exact model in natural chat resolves to iRobot Roomba 4100
    # even if the browser form still echoes back the prior ambiguous "Roomba".
    r2 = client.post("/api/chat", json={
        "session_id": sid,
        "question": "It is an iRobot Roomba 4100, how do I clean the air filter?",
        "model": "Roomba",
    }).json()
    assert r2["case"]["model"] == "iRobot Roomba 4100"
    assert r2["answer_status"] == "unconfigured"
    assert any(str(s["doc_id"]) == "3936" for s in r2["sources"])

    # Breville BKC600XL Water Valve Replacement (11197) is safe even when On/Off Switch (11195) is also in catalog.
    s2 = client.post("/api/session", json={}).json()
    r3 = client.post("/api/chat", json={
        "session_id": s2["session_id"],
        "question": "How do I remove the water valve on my Breville BKC600XL?",
        "model": "Breville BKC600XL",
        "mode": "tiered_hybrid",
    }).json()
    assert r3["answer_status"] != "safety_blocked"
    assert any(str(s["doc_id"]) == "11197" and s["text"] for s in r3["sources"])
