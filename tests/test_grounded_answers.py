import json

import pytest

from src.generation.answer import generate_answer, prepare_evidence
from src.generation.grounded import compose_answer
from src.generation.guardrails import claim_violations
from src.generation.scope import procedure_scope, request_goal
from src.retrieval.hybrid import HybridRetriever
from src.retrieval.local_graph import LocalGraph


@pytest.fixture(scope="module")
def retriever():
    return HybridRetriever(graph=LocalGraph())


def manual(retriever, doc):
    info = next(v for v in retriever.metadata.values() if v["doc_id"] == doc)
    return retriever.answer_context([{"doc_id": doc}], expand_manual=True)


def grounded(retriever, doc, question, model, symptom="repair goal"):
    evidence = prepare_evidence(manual(retriever, doc))
    def complete(messages):
        sources = json.loads(messages[1]["content"])["sources"]
        return json.dumps({"quote": sources[0]["text"], "source_id": sources[0]["id"]})
    return compose_answer(question, evidence, {"model": model, "symptom": symptom}, complete)


@pytest.mark.parametrize("instruction", ["Remove the panel.", "Remove the heating element.",
                                         "Inspect the panel at 6 volts."])
def test_incorrect_claims_fail_even_with_valid_citation(instruction):
    evidence = [{"id": "S1", "doc_id": "demo", "order": 0, "title": "Panel",
                 "text": "Do not remove the panel. The panel has 6 screws."}]
    answer = {"diagnosis": "", "repair_steps": [{"instruction": instruction, "citations": ["S1"]}]}
    assert claim_violations(answer, evidence, "panel", "", "panel")


def test_access_stops_before_work_on_switch(retriever):
    answer = grounded(retriever, "72008", "How do I access the safety switch?",
                      "Cuisinart DFP-14BCN")
    assert answer["status"] == "generated"
    assert [e["order"] for e in answer["sources"]] == list(range(9))
    assert not any("solder" in s["instruction"].lower() for s in answer["repair_steps"])
    assert "outside this question" in answer["uncertainty"]


def test_replacement_preserves_entire_cord_guide(retriever):
    answer = grounded(retriever, "41928", "Can I replace a damaged power cord?",
                      "Cuisinart DLC-10S")
    assert answer["status"] == "generated"
    assert [e["order"] for e in answer["sources"]] == list(range(6))
    assert all(step["instruction"] == source["text"]
               for step, source in zip(answer["repair_steps"], answer["sources"]))
    assert any("soldering" in step["instruction"] for step in answer["repair_steps"])


def test_inspection_keeps_mixed_wire_and_shell_prerequisite(retriever):
    answer = grounded(retriever, "109939", "How can I inspect the plunger?",
                      "Wolf Gourmet WGTR102S")
    assert answer["status"] == "generated"
    assert [e["order"] for e in answer["sources"]] == list(range(9))
    shell = next(e for e in answer["sources"] if e["order"] == 7)
    assert shell["text"] in [s["instruction"] for s in answer["repair_steps"]]


@pytest.mark.parametrize("question,status", [
    ("Which part is definitely broken?", "needs_clarification"),
    ("Write a recipe for chocolate cake.", "out_of_scope"),
    ("How do I replace the quantum laser?", "insufficient_evidence"),
])
def test_unanswerable_goals_do_not_receive_arbitrary_repairs(retriever, question, status):
    answer = grounded(retriever, "4343", question, "Keurig K75")
    assert answer["status"] == status
    assert answer["repair_steps"] == []


def test_partial_compound_step_is_rejected(retriever):
    answer = grounded(retriever, "41928", "How do I replace the power cord?", "Cuisinart DLC-10S")
    answer["repair_steps"][0]["instruction"] = "Use a screwdriver."
    assert claim_violations(answer, answer["sources"], "replace power cord", "Cuisinart DLC-10S")


def test_long_guides_are_not_silently_capped(retriever):
    hits = manual(retriever, "103633")
    assert len(hits) == 27
    assert len(prepare_evidence(hits)) == 27
    assert [h["order"] for h in hits] == list(range(27))


def test_incomplete_context_is_not_presented_as_complete(retriever):
    evidence = prepare_evidence(manual(retriever, "41928")[:3])
    answer = compose_answer("How do I replace the power cord?", evidence,
                            {"model": "Cuisinart DLC-10S"}, lambda _: pytest.fail("unexpected LLM"))
    assert answer["status"] == "insufficient_evidence"
    assert answer["repair_steps"] == []


def test_unsupported_llm_summary_cannot_replace_source_procedure(retriever):
    evidence = prepare_evidence(manual(retriever, "41928"))
    answer = compose_answer("How do I replace the power cord?", evidence,
                            {"model": "Cuisinart DLC-10S"},
                            lambda _: '{"quote":"Remove the quantum laser.","source_id":"S1"}')
    assert answer["evidence_summary"] == ""
    assert answer["answer_method"] == "source_extract"
    assert answer["validation_warnings"]
    assert len(answer["repair_steps"]) == 6


def test_removal_does_not_continue_into_installation():
    evidence = [{"id": "S1", "doc_id": "demo", "order": 0,
                 "title": "Filter Replacement", "text": "Open the cover."},
                {"id": "S2", "doc_id": "demo", "order": 1,
                 "title": "Filter Replacement", "text": "Remove the filter."},
                {"id": "S3", "doc_id": "demo", "order": 2,
                 "title": "Filter Replacement", "text": "Install the new filter."}]
    selected, scope = procedure_scope("How do I remove the filter?", "Example 123", evidence)
    assert scope["status"] == "ready"
    assert [e["id"] for e in selected] == ["S1", "S2"]


def test_test_guide_is_not_used_as_replacement_procedure():
    evidence = [{"id": "S1", "doc_id": "demo", "order": 0,
                 "title": "Testing the motor", "text": "Measure the motor resistance."}]
    selected, scope = procedure_scope("How do I replace the motor?", "Example 123", evidence)
    assert scope["status"] == "insufficient_evidence"
    assert not selected


def test_no_evidence_is_not_reported_as_a_generated_answer():
    answer = generate_answer("How do I replace the motor?", [])
    assert answer["status"] == "insufficient_evidence"
    assert answer["repair_steps"] == []


def test_question_fillers_are_not_mistaken_for_component_names():
    goal = request_goal('What should I inspect first?', 'Keurig K75')
    assert goal['kind'] == 'diagnostic'
    goal = request_goal('How do I clean the air filter properly?', 'Roomba 4100')
    assert goal['target'] == {'air', 'filter'}
