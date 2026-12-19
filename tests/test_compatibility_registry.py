from src.generation.compatibility import CompatibilityRecord
from src.generation.guardrails import model_compatibility
from test_diagnostic_workflow import HIT


def test_reviewed_compatibility_needs_real_source(monkeypatch):
    from src.generation import compatibility
    record = CompatibilityRecord(id='TEST_ONLY', version=1, status='approved',
        requested_model='Washer W101', manual_model='Washer W100', reviewer='test fixture',
        reviewed_at='2026-12-10', review_notes='Synthetic test, not a real approval.',
        source=dict(doc_id='1', step_id='1', source_url=HIT['source_url'], quote=HIT['text']))
    monkeypatch.setattr(compatibility, 'load_compatibility', lambda: [record])
    assert model_compatibility('Washer W101', HIT, {'1': HIT})['verified_compatible']
    assert compatibility.compatible_documents('Washer W101', {'1': HIT}) == {'1'}
    record.status = 'pending_expert_review'
    assert not model_compatibility('Washer W101', HIT, {'1': HIT})['verified_compatible']
    assert compatibility.compatible_documents('Washer W101', {'1': HIT}) == set()
    record.status = 'approved'
    record.source.quote = 'An invented compatibility assertion.'
    assert not model_compatibility('Washer W101', HIT, {'1': HIT})['verified_compatible']


def test_title_cannot_establish_cross_model_identity():
    hit = {**HIT, 'title': 'Washer W101 belt replacement'}
    assert model_compatibility('Washer W101', hit, {'1': hit})['status'] != 'exact_model_match'
