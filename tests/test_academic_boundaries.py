import json
import pytest
from src.conversation.nlu import understand_turn
from src.generation.synthesis import compose, Draft, deterministic_issues
from src.app.identification import resolve_catalog_model


EVIDENCE = [dict(id='S1', doc_id='guide', step_id='one', order=0, title='Filter cleaning',
                 text='Remove the dust bin.', source_url='https://example.invalid/guide', quality_flag=None),
            dict(id='S2', doc_id='guide', step_id='two', order=1, title='Filter cleaning',
                 text='Clean the filter with water.', source_url='https://example.invalid/guide', quality_flag=None)]


def test_nlu_cannot_invent_case_facts():
    turn = understand_turn('My vacuum is not cleaning', {}, [], complete=lambda _: json.dumps(dict(
        model_mention='Invented ZX999', new_observations=['The motor was professionally verified broken.'])))
    assert turn.model_mention is None
    assert turn.new_observations == []


def test_nlu_preserves_literal_observation_and_bounds():
    turn = understand_turn('I have already checked the filter. It looks clean.', {}, [],
        complete=lambda _: json.dumps(dict(new_observations=['It looks clean.'], search_queries=['filter cleaning'])))
    assert turn.new_observations == ['It looks clean.']
    oversized = understand_turn('My vacuum is noisy', {}, [],
        complete=lambda _: json.dumps(dict(search_queries=['x'*1000])))
    assert oversized.source == 'fallback'


@pytest.mark.parametrize('text', ['The motor has failed.', 'You need replacement at 123 volts.',
                                  'The diagnosis has 95% confidence.'])
def test_valid_citation_is_not_proof(text):
    draft = Draft(answer_text=text, answer_citations=['S1'])
    assert deterministic_issues(draft, EVIDENCE)
    answer = compose('What is wrong?', EVIDENCE, {}, lambda _: draft.model_dump_json(),
                     review_complete=lambda _: json.dumps(dict(supported=True)))
    assert answer['answer_method'] != 'llm_grounded_synthesis'
    assert not answer['repair_steps']


def test_semantic_review_rejects_negation_change():
    draft = Draft(answer_text='The guide says the filter must not be cleaned with water.', answer_citations=['S2'])
    answer = compose('How do I clean it?', EVIDENCE, {}, lambda _:draft.model_dump_json(),
        review_complete=lambda _:json.dumps(dict(supported=False, unsupported_claims=['negation reversed'])))
    assert answer['status'] == 'source_fallback'
    assert not answer['repair_steps']


def test_natural_explanation_keeps_complete_ordered_steps():
    draft = Draft(answer_text='The guide describes cleaning the filter with water after taking out the dust bin.',
                  answer_citations=['S1','S2'], selected_doc_id='guide', selected_step_ids=['S2'])
    answer = compose('How do I clean the filter?', EVIDENCE, {}, lambda _:draft.model_dump_json(),
        review_complete=lambda _:json.dumps(dict(supported=True)))
    assert answer['answer_method'] == 'llm_grounded_synthesis'
    assert [s['instruction'] for s in answer['repair_steps']] == [s['text'] for s in EVIDENCE]
    assert answer['possible_causes'] == []
    assert answer['validation']['semantic_review'] == 'passed'


def test_multiple_model_labels_with_same_code_need_confirmation():
    metadata = {'a':dict(category='Brand A100 vacuum',doc_id='1'),
                'b':dict(category='Other A100 vacuum',doc_id='2')}
    assert resolve_catalog_model('A100', None, metadata)['status'] == 'ambiguous'


def test_numeric_substring_is_not_model_equivalence():
    metadata = {'a':dict(category='Robot 14100',doc_id='1')}
    assert resolve_catalog_model('Robot 4100', None, metadata)['status'] == 'unsupported'
