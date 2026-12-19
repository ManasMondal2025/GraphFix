import hashlib
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

import src.app.main as main
from src.conversation.store import ConversationStore
from src.conversation.diagnostic import CaseGraph, switching, update_graph
from src.generation.safety import assess_safety


HIT = {'graph_step_id': 'STEP_1_1', 'doc_id': '1', 'step_id': '1', 'order': 0,
       'title': 'Washer W100 belt replacement', 'category': 'Washer W100',
       'text': 'Observe the belt.', 'source_url': 'https://example.invalid/manual',
       'retrieved_by': ['graph'], 'manual_step_count': 1}


class Retriever:
    metadata = {'1': HIT}
    def search(self, query, **kwargs):
        self.query = query
        return [dict(HIT)]
    def answer_context(self, hits, **kwargs):
        return hits


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(main, 'conversation_store', ConversationStore(tmp_path / 'sessions.sqlite3'))
    monkeypatch.setattr(main, 'get_retriever', lambda: Retriever())
    monkeypatch.setenv('GRAPH_SOURCE', 'csv')
    monkeypatch.delenv('GEMINI_API_KEY', raising=False)
    monkeypatch.delenv('GOOGLE_API_KEY', raising=False)
    monkeypatch.delenv('GROQ_API_KEY', raising=False)
    monkeypatch.delenv('OPENAI_API_KEY', raising=False)
    monkeypatch.delenv('LLM_PROVIDER', raising=False)
    return TestClient(main.app)


def test_end_to_end_restart_restore_and_case_isolation(client, monkeypatch):
    original = {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in
                [Path('data/graph_dataset/nodes.csv'), Path('data/graph_dataset/relationships.csv')]}
    state = client.post('/api/session', json={}).json()
    sid, cid = state['session_id'], state['active_case_id']
    def chat(question, **kwargs):
        response = client.post('/api/chat', json={'session_id': sid, 'question': question, 'mode': 'graph', **kwargs})
        assert response.status_code == 200, response.text
        return response.json()
    first = chat('My washing machine turns on but the drum does not rotate', model='Washer W100')
    assert first['case_id'] == cid
    assert first['next_question']
    observed = chat('I checked the belt. It looks fine.')
    assert observed['case_id'] == cid
    assert observed['case']['observations'] == ['I checked the belt. It looks fine.']
    graph = observed['case']['graph_state']
    assert not any(n['type'] == 'FaultHypothesis' for n in graph['nodes'])
    assert any(n['type'] == 'DiagnosticTest' for n in graph['nodes'])
    follow = chat('What should I check next?')
    assert follow['case']['primary_symptom'] == first['case']['primary_symptom']
    assert follow['case']['model'] == 'Washer W100'
    assert chat('What about the motor?')['case_id'] == cid
    frozen = client.get(f'/api/session/{sid}/case/{cid}/graph').json()
    fridge = chat('I have another problem with my refrigerator; it is not cooling')
    assert fridge['case_id'] != cid
    assert fridge['case']['observations'] == []
    assert client.get(f'/api/session/{sid}/case/{cid}/graph').json() == frozen
    db_path = main.conversation_store.db_path
    monkeypatch.setattr(main, 'conversation_store', ConversationStore(db_path))
    restored = client.post('/api/case/restore', json={'session_id': sid, 'case_id': cid}).json()
    assert restored['active_case']['model'] == 'Washer W100'
    assert restored['active_case']['graph_state'] == frozen
    assert len(restored['cases']) == 2
    assert restored['messages']
    for path, digest in original.items():
        assert hashlib.sha256(Path(path).read_bytes()).hexdigest() == digest


def test_ambiguous_switch_asks_without_changing_case(client):
    state = client.post('/api/session', json={'appliance': 'washing machine'}).json()
    for _ in range(10):
        main.conversation_store.add_message(state['session_id'], state['active_case_id'], 'user', 'Earlier case detail')
    result = client.post('/api/chat', json={'session_id': state['session_id'],
        'question': 'Is the motor like a refrigerator motor?', 'mode': 'graph'}).json()
    assert result['answer_status'] == 'needs_case_clarification'
    assert result['case_id'] == state['active_case_id']
    assert len(result['history']) == 12
    assert switching('Start a new diagnosis', state['active_case']) == 'new'
    assert switching('Could this be a different problem?', state['active_case']) == 'clarify'


def test_ownership_and_validation(client):
    a = client.post('/api/session', json={}).json()
    b = client.post('/api/session', json={}).json()
    assert client.post('/api/case/restore', json={'session_id': a['session_id'],
        'case_id': b['active_case_id']}).status_code == 404
    assert client.get(f"/api/session/{a['session_id']}/case/{b['active_case_id']}/graph").status_code == 404
    with pytest.raises(KeyError):
        main.conversation_store.add_message(a['session_id'], b['active_case_id'], 'user', 'bad')
    assert client.post('/api/chat', json={'session_id': a['session_id'], 'question': ' '*5}).status_code == 422
    with pytest.raises(ValidationError):
        CaseGraph(case_id='a', nodes=[{'id':'b:node', 'type':'Observation', 'label':'x', 'provenance':'user'}])


def test_support_contradiction_never_confirms(approved_rule):
    case = {'case_id': 'demo', 'appliance': 'washer', 'model': 'Washer W100',
            'primary_symptom': 'not rotating', 'observations': ['I checked the belt; it is broken.',
            'I checked the belt; it is intact.']}
    graph = update_graph(case, [HIT], {'status':'ready'}, assess_safety(''))
    assert {'SUPPORTS_HYPOTHESIS', 'CONTRADICTS_HYPOTHESIS'} <= {e['type'] for e in graph['edges']}
    assert not graph['diagnosis_confirmed']
    assert next(n for n in graph['nodes'] if n['type'] == 'FaultHypothesis')['status'] == 'conflicting_reports'


def test_observed_tests_preserved_without_model_or_matching_evidence():
    graph = update_graph({'case_id':'unknown', 'observations':['I checked the belt. It looks fine.']},
                         [], {'status':'needs_details'}, assess_safety(''))
    assert any(n['type'] == 'DiagnosticTest' for n in graph['nodes'])
    assert not any(n['type'] == 'FaultHypothesis' for n in graph['nodes'])


def test_public_generator_cannot_bypass_safety():
    from src.generation.answer import generate_answer
    result = generate_answer('Discharge the capacitor', [HIT], client=object())
    assert result['status'] == 'safety_blocked'
    assert not result['repair_steps']
    assert not result['sources'][0]['text']


def test_retrieval_failure_preserves_user_turn(client, monkeypatch):
    state = client.post('/api/session', json={}).json()
    def unavailable():
        raise OSError('backend secret detail')
    monkeypatch.setattr(main, 'get_retriever', unavailable)
    result = client.post('/api/chat', json={'session_id':state['session_id'],
                         'question':'My washer has stopped', 'mode':'graph'}).json()
    assert result['answer_status'] == 'retrieval_unavailable'
    assert 'secret' not in result['answer_error']
    restored = client.get('/api/session/' + state['session_id']).json()
    assert any(m['content'] == 'My washer has stopped' for m in restored['messages'])


def test_natural_model_intake_and_sticky_identity(client):
    state = client.post('/api/session', json={}).json()
    result = client.post('/api/chat', json={'session_id':state['session_id'],
                         'question':'My Washer W100 belt is broken', 'mode':'graph'}).json()
    assert result['case']['model'] == 'Washer W100'
    follow = client.post('/api/chat', json={'session_id':state['session_id'],
                         'question':'What about its motor?', 'model':'Wrong 999',
                         'symptom':'different wording', 'mode':'graph'}).json()
    assert follow['case']['model'] == 'Washer W100'
    assert follow['case']['primary_symptom'] == result['case']['primary_symptom']


@pytest.mark.parametrize('question', ['Probe live voltage', 'Discharge the capacitor',
    'Open my microwave', 'I smell gas', 'Recharge refrigerant', 'It is smoking',
    'Water in the electrical outlet', 'Remove the compressed spring', 'Bypass the safety switch'])
def test_hazard_blocks_provider_and_excerpts(client, monkeypatch, question):
    monkeypatch.setenv('LLM_PROVIDER', 'groq')
    monkeypatch.setenv('GROQ_API_KEY', 'fake')
    with patch.object(main, 'generate_answer') as generate:
        result = client.post('/api/assist', json={'question': question, 'model': 'Washer W100',
            'symptom': 'not rotating', 'mode': 'graph'}).json()
    assert result['answer_status'] == 'safety_blocked'
    generate.assert_not_called()
    assert result['answer'] is None
    assert all(not h['text'] for h in result['sources'])


def test_bounded_context_and_retained_evidence_on_failure(client, monkeypatch):
    monkeypatch.setenv('LLM_PROVIDER', 'groq')
    monkeypatch.setenv('GROQ_API_KEY', 'fake')
    state = client.post('/api/session', json={'appliance':'washer','model':'Washer W100','symptom':'belt broken'}).json()
    for _ in range(12):
        main.conversation_store.add_message(state['session_id'], state['active_case_id'], 'user', 'x'*5000)
    with patch.object(main, 'generate_conversational_answer', side_effect=main.AnswerGenerationError('secret')) as gen:
        response = client.post('/api/chat', json={'session_id':state['session_id'],
                                'question':'Replace the belt', 'mode':'graph'}).json()
    assert response['answer_status'] == 'failed'
    assert response['sources']
    assert 'secret' not in response['answer_error']
    assert len(gen.call_args.kwargs['conversation_context']) <= 8
    assert all(len(m['content']) <= 2000 for m in gen.call_args.kwargs['conversation_context'])


def test_configured_groq_is_selected_by_application(client, monkeypatch):
    monkeypatch.setenv('LLM_PROVIDER', 'groq')
    monkeypatch.setenv('GROQ_API_KEY', 'fake')
    monkeypatch.setenv('GROQ_MODEL', 'account-model')
    health = client.get('/api/health').json()
    assert health['llm_provider'] == 'groq'
    assert health['llm_configured']
    assert health['llm_model'] == 'account-model'
    assert not health['llm_service_verified']
    with patch.object(main, 'generate_answer', return_value={'status':'generated'}) as gen:
        result = client.post('/api/assist', json={'question':'Replace the belt',
            'model':'Washer W100', 'symptom':'belt broken', 'mode':'graph'}).json()
    assert result['answer_status'] == 'generated'
    assert gen.call_args.kwargs['provider'] == 'groq'


def test_graph_cannot_be_saved_under_another_case(client):
    first = client.post('/api/session', json={}).json()
    second = client.post('/api/session', json={}).json()
    with pytest.raises(ValueError, match='another case'):
        main.conversation_store.update_case(first['active_case_id'],
                                            graph_state=second['active_case']['graph_state'])
