"""Regression cases for intake, safety, and answer grounding."""

from src.generation.guardrails import (assess_intake, claim_violations,
                                       required_evidence_ids)


def source(id, order, text, title="Testing the Starbucks Barista Heating Element"):
    return {"id": id, "doc_id": "4913", "order": order, "text": text,
            "title": title}


def answer(steps, diagnosis="", diagnosis_citations=None):
    return {"diagnosis": diagnosis, "diagnosis_citations": diagnosis_citations or [],
            "repair_steps": steps}


def test_intake_requires_explicit_model_and_goal():
    hit = {"title": "Keurig K75 Water Pump Replacement",
           "category": "Keurig K75 Platinum Brewing System"}
    assert assess_intake(None, None, None, hit)["status"] == "needs_details"
    assert assess_intake("Keurig K40", "pump is not working", None, hit)["status"] == "model_mismatch"
    assert assess_intake("Keurig K75", "pump is not working", None, hit)["status"] == "ready"


def test_intake_requires_review_for_conflicting_manual_model_codes():
    hit = {"title": "Black and Decker Dustbuster CHV1410 Filter Button Replacement",
           "category": "Black and Decker BDH9600CHV"}
    result = assess_intake("Black and Decker BDH9600CHV", "filter button stuck", None, hit)
    assert result["status"] == "model_review_required"
    assert result["diagnosis_confirmed"] is False


def test_claim_check_rejects_unconfirmed_replacement_diagnosis():
    evidence = [source("S1", 0, "Remove the water pump.",
                       "Keurig K75 Water Pump Replacement")]
    result = answer([], "The pump may need replacement due to failure.", ["S1"])
    assert any("does not establish" in issue for issue in
               claim_violations(result, evidence, "pump not working", "Keurig K75"))


def test_claim_check_rejects_invented_number_and_unrelated_followup():
    evidence = [
        source("S1", 0, "Remove the 6 screws from the back panel."),
        source("S2", 1, "Unplug the machine. Test the heating element in continuity mode."),
        source("S3", 2, "Run de-calcifying agent through the reservoir."),
    ]
    result = answer([
        {"instruction": "Remove the 9 screws from the back panel.", "citations": ["S1"]},
        {"instruction": "Test the heating element in continuity mode.", "citations": ["S2"]},
        {"instruction": "Run de-calcifying agent through the reservoir.", "citations": ["S3"]},
    ])
    issues = claim_violations(result, evidence, "test heating element", "Starbucks Barista",
                              "test heating element")
    assert any("numeric" in issue for issue in issues)
    assert any("off topic" in issue for issue in issues)


def test_claim_check_accepts_cited_unplug_and_relevant_test():
    evidence = [source("S1", 0, "Make sure the machine is turned off and unplugged. "
                       "Set the voltmeter in continuity mode and test the heating element.")]
    result = answer([
        {"instruction": "Make sure the machine is turned off and unplugged.", "citations": ["S1"]},
        {"instruction": "Set the voltmeter in continuity mode and test the heating element.", "citations": ["S1"]},
    ])
    assert claim_violations(result, evidence, "test heating element", "Starbucks Barista",
                            "test heating element") == []


def test_claim_check_rejects_invented_safety_precaution():
    evidence = [source("S1", 0, "Warning: unplug before opening the back panel.")]
    result = {**answer([]), "safety_notes": [
        {"note": "Wear heatproof gloves when using the machine.", "citations": ["S1"]}]}
    assert any("Safety note" in issue for issue in
               claim_violations(result, evidence, "open the panel", "Starbucks Barista"))


def test_claim_check_requires_intermediate_manual_steps():
    evidence = [source("S1", 0, "Unplug the appliance."),
                source("S2", 1, "Remove the back panel."),
                source("S3", 2, "Remove the safety switch screws.")]
    result = answer([
        {"instruction": "Unplug the appliance.", "citations": ["S1"]},
        {"instruction": "Remove the safety switch screws.", "citations": ["S3"]},
    ])
    issues = claim_violations(result, evidence, "access the safety switch", "Example 123",
                              "safety switch does not engage")
    assert any("Prerequisite" in issue for issue in issues)
    assert required_evidence_ids(evidence, "access the safety switch", "Example 123",
                                 "safety switch does not engage") == ["S1", "S2", "S3"]
