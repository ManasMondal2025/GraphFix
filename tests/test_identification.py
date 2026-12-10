from src.app.identification import identify_models, needs_identification
from src.generation.scope import choose_manual


def test_unknown_brand_returns_candidates_without_procedure_text():
    metadata = {"1": {"category": "Keurig K75", "title": "Keurig K75 Pump Replacement",
                       "doc_id": "1", "source_url": "https://example.com/1", "text_clean": "Remove the pump."},
                "2": {"category": "Keurig Coffee Maker", "title": "Generic cleaning guide",
                       "doc_id": "2", "source_url": "https://example.com/2"},
                "3": {"category": "Roomba 4100", "title": "Filter cleaning",
                       "doc_id": "3", "source_url": "https://example.com/3"}}
    info = identify_models("Keurig coffee maker model unknown", metadata)
    assert {c["label"] for c in info["candidates"]} == {"Keurig K75", "Keurig Coffee Maker"}
    assert info["candidates"][0]["has_model_code"]
    assert not info["candidates"][1]["has_model_code"]
    assert all("text_clean" not in c and "text" not in c for c in info["candidates"])


def test_empty_model_requests_brand_first():
    assert identify_models("", {})["needs_brand"]
    assert identify_models("model unknown", {})["candidates"] == []


def test_generic_category_does_not_confirm_exact_model():
    metadata = {"1": {"category": "Keurig Coffee Maker"},
                "2": {"category": "Magic Bullet NutriBullet Pro"}}
    assert needs_identification("Keurig coffee maker", metadata)
    assert needs_identification("Keurig", metadata)
    assert needs_identification("Keurig model unknown", metadata)
    assert not needs_identification("Keurig K75", metadata)
    assert not needs_identification("Magic Bullet NutriBullet Pro", metadata)


def test_model_match_precedes_generic_guide_component_overlap():
    hits = [{"doc_id": "generic", "title": "Keurig Coffee Maker Cleaning", "category": "Keurig Coffee Maker"},
            {"doc_id": "exact", "title": "Keurig K75 Cleaning", "category": "Keurig K75"}]
    result = choose_manual(hits, "How do I clean the coffee maker?", "Keurig K75")
    assert result[0]["doc_id"] == "exact"
