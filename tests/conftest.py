

import pytest

@pytest.fixture
def approved_rule(monkeypatch):
    """Synthetic unit-test rule, never installed in the production catalog."""
    from src.conversation import rules
    source = dict(doc_id='1', step_id='1', source_url='https://example.invalid/manual', quote='Observe the belt.')
    rule = rules.Rule(id='TEST_ONLY', version=1, status='approved', reviewer='test fixture',
        reviewed_at='2026-12-10', review_notes='Synthetic evaluator fixture; not appliance advice.',
        models=['Washer W100'], symptoms=['not spinning', 'not rotating'], component='belt',
        hypothesis='Synthetic belt hypothesis', source=source, conditions=[dict(id='belt-report',
        description='Synthetic condition', positive_reports=['belt is broken', 'it is broken'],
        negative_reports=['belt is not damaged', 'belt is intact', 'it is intact'],
        question='What have you already observed?', source=source)])
    monkeypatch.setattr(rules, 'load_rules', lambda: [rule])
    return rule


@pytest.fixture(autouse=True)
def offline_turn_transport(monkeypatch):
    """Unit tests never spend a real provider call for turn extraction.

    Tests of NLU behavior override this explicit transport with their fixture.
    Real requests are verified by the standalone live demonstration script.
    """
    import src.app.main as main
    def unavailable(*args, **kwargs):
        raise RuntimeError('Offline test transport')
    monkeypatch.setattr(main, '_completion', unavailable)
    monkeypatch.setattr(main, '_completion_with_meta', unavailable)
