import pytest

from src.conversation.diagnostic import update_graph
from src.conversation.rules import evaluate_condition, applicable_rules, load_rules
from src.generation.safety import assess_safety
from test_diagnostic_workflow import HIT

CASE = dict(case_id='rule-test', appliance='washer', model='Washer W100',
            primary_symptom='not spinning', observations=['The belt is broken.'])


def test_production_catalog_does_not_invent_approvals():
    assert load_rules() == []


def test_manual_title_does_not_create_fault():
    graph = update_graph(CASE, [HIT], {'status': 'ready'}, assess_safety(''))
    assert any(n['type'] == 'Component' for n in graph['nodes'])
    assert not any(n['type'] == 'FaultHypothesis' for n in graph['nodes'])


@pytest.mark.parametrize('status', ['draft', 'pending_expert_review', 'rejected', 'deprecated'])
def test_unapproved_rules_cannot_diagnose(approved_rule, status):
    approved_rule.status = status
    assert applicable_rules(CASE, [HIT]) == []


def test_rule_requires_identity_source_and_review(approved_rule):
    assert applicable_rules(CASE, [HIT])
    assert not applicable_rules({**CASE, 'model': 'Washer W101'}, [HIT])
    assert not applicable_rules(CASE, [{**HIT, 'text': 'Unrelated source.'}])
    assert not applicable_rules(CASE, [{**HIT, 'quality_flag': 'bad'}])
    approved_rule.reviewer = ''
    assert not applicable_rules(CASE, [HIT])


@pytest.mark.parametrize('reports,status', [
    ([], 'missing'), (['The belt is broken'], 'supported_by_report'),
    (['The belt is not damaged'], 'contradicted_by_report'),
    (['Maybe the belt is broken'], 'uncertain_report'),
    (['I have not checked whether the belt is broken'], 'unchecked'),
    (['The belt is broken', 'The belt is intact'], 'conflicting_reports'),
])
def test_evidence_states(approved_rule, reports, status):
    result = evaluate_condition(approved_rule.conditions[0], reports)
    assert result['status'] == status
    assert not result['verified']


def test_legacy_hypothesis_preserved_but_inactive():
    prior = dict(nodes=[dict(id='rule-test:old', type='FaultHypothesis', label='Old candidate',
                           provenance='retrieved_component_candidate', data={})], edges=[])
    graph = update_graph({**CASE, 'graph_state': prior}, [HIT], {'status': 'ready'}, assess_safety(''))
    assert next(n for n in graph['nodes'] if n['id'] == 'rule-test:old')['status'] == 'inactive_requires_rule_review'
    assert not graph['diagnosis_confirmed']


def test_other_component_does_not_support_rule(approved_rule):
    result = evaluate_condition(approved_rule.conditions[0],
        ['The belt is intact. I inspected the motor; it is broken.'], subject='belt')
    assert result['status'] == 'contradicted_by_report'
    assert not result['supporting']


def test_question_is_not_observed_result(approved_rule):
    assert evaluate_condition(approved_rule.conditions[0], ['Do you think the belt is broken?'])['status'] == 'uncertain_report'
