from fastapi.testclient import TestClient

from src.app import main
from src.conversation.diagnostic import update_graph
from src.conversation.store import ConversationStore
from src.generation.safety import assess_safety
from test_diagnostic_workflow import Retriever


def test_case_drafts_form_fields_and_concise_observations(tmp_path, monkeypatch):
    store = ConversationStore(tmp_path / 'cases.sqlite3')
    monkeypatch.setattr(main, 'conversation_store', store)
    monkeypatch.setattr(main, 'get_retriever', Retriever)
    monkeypatch.setenv('LLM_PROVIDER', 'disabled')
    client = TestClient(main.app)
    assert client.get('/').status_code == 200
    initial = client.post('/api/session', json={'draft': True}).json()
    sid = initial['session_id']
    assert initial['cases'] == [] and initial['active_case_id'] is None
    def chat(question, **fields):
        response = client.post('/api/chat', json=dict(session_id=sid, question=question, mode='graph', **fields))
        assert response.status_code == 200
        return response.json()
    first = chat('How do I replace the belt?', appliance='washer', brand='Washer', model='W100',
                 symptom='drum not turning', observed_test='The belt is dusty.')
    assert first['case']['brand'] == 'Washer' and first['case']['model'] == 'Washer W100'
    assert first['case']['primary_symptom'] == 'drum not turning'
    cid = first['case_id']
    damaged = chat('The belt is damaged.')
    intact = chat('I inspected it again; it is intact.')
    assert damaged['case_id'] == intact['case_id'] == cid
    assert intact['answer_status'] == 'observation_recorded' and intact['answer'] is None
    assert len(intact['case']['observations']) == 3
    graph = intact['case']['graph_state']
    assert any(e['type'] == 'CONTRADICTS_OBSERVATION' for e in graph['edges'])
    assert all(n['data']['reported_at'] for n in graph['nodes'] if n['type'] == 'Observation')
    assert not graph['diagnosis_confirmed']
    for _ in range(2):
        draft = client.post('/api/case/new', json={'session_id': sid}).json()
        assert draft['active_case'] is None and len(draft['cases']) == 1
    restored = client.post('/api/case/restore', json={'session_id': sid, 'case_id': cid}).json()
    assert restored['messages'] == intact['history']
    switched = chat('I have another problem with my refrigerator; it is not cooling',
                    appliance='refrigerator', brand='Fictional', model='ZX999', symptom='warmer than expected',
                    observed_test='The display is on.')
    assert switched['case_id'] != cid
    assert switched['case']['brand'] == 'Fictional'
    assert switched['case']['model'] == 'Fictional ZX999'
    assert switched['case']['primary_symptom'] == 'warmer than expected'
    assert switched['case']['observations'] == ['The display is on.']


def test_clarification_history_has_at_most_one_active_link():
    case = dict(case_id='clarification', appliance='vacuum', primary_symptom='not cleaning')
    safety = assess_safety('')
    initial = update_graph(case, [], {}, safety)
    repeated = update_graph({**case, 'graph_state': initial}, [], {}, safety)
    assert repeated['next_question'] == initial['next_question']
    assert sum(e['type'] == 'NEEDS_CLARIFICATION' for e in repeated['edges']) == 1
    answered = update_graph({**case, 'graph_state': repeated, 'model': 'Example ABC100'}, [], {'status': 'ready'}, safety)
    assert any(n['status'] == 'answered' for n in answered['nodes'])
    again = update_graph({**case, 'graph_state': answered}, [], {'status': 'needs_details'}, safety)
    assert again['next_question'] == initial['next_question']
    assert sum(e['type'] == 'NEEDS_CLARIFICATION' for e in again['edges']) == 1
    assert any(e['type'] == 'ASKED_CLARIFICATION' for e in again['edges'])


def test_explicit_correction_supersedes_damage_but_keeps_dust_report():
    case = dict(case_id='correction', appliance='vacuum', model='Example ABC100',
                primary_symptom='not cleaning', observations=['The filter is dusty.', 'The filter is damaged.',
                'Actually, the filter is intact.'])
    graph = update_graph(case, [], {'status': 'ready'}, assess_safety(''))
    reports = {n['label']: n for n in graph['nodes'] if n['type'] == 'Observation'}
    assert reports['The filter is damaged.']['status'] == 'superseded'
    assert reports['The filter is dusty.']['status'] == 'unverified'
    assert graph['next_question'] is None
    assert not graph['diagnosis_confirmed']
