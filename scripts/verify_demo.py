"""Exercise real catalog demos with disposable persistence and no cloud calls."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

DEMOS = [
    dict(model='iRobot Roomba 4100', doc_id='3936', symptom='air filter clogged with dust',
         question='How do I clean the air filter?'),
    dict(model='Dyson DC39 Origin', doc_id='89232', symptom='cyclone filter replacement',
         question='How do I remove the cyclone filter?'),
    dict(model='Shop-Vac MC150A', doc_id='56458', symptom='filter cage replacement',
         question='How do I remove the filter cage?'),
]


def run():
    os.environ['GRAPH_SOURCE'] = 'csv'
    os.environ['LLM_PROVIDER'] = 'disabled'
    os.environ['HF_HUB_OFFLINE'] = '1'
    with tempfile.TemporaryDirectory(prefix='graphfix-demo-') as temp:
        os.environ['CONVERSATION_DB'] = str(Path(temp) / 'cases.sqlite3')
        from fastapi.testclient import TestClient
        from src.app import main
        from src.conversation.store import ConversationStore
        main.conversation_store = ConversationStore(Path(temp) / 'cases.sqlite3')
        checks = []
        with TestClient(main.app) as client, patch.object(main, 'generate_answer', side_effect=AssertionError('Offline demo called provider')):
            health = client.get('/api/health').json()
            for demo in DEMOS:
                body = {k: v for k, v in demo.items() if k != 'doc_id'}
                result = client.post('/api/assist', json={**body, 'mode': 'tiered_graph', 'generate': False}).json()
                sources = result.get('sources', [])
                checks.append(dict(name=demo['model'], input=demo, status=result['answer_status'],
                    compatibility=result['intake'].get('compatibility'),
                    manual=next((dict(doc_id=h['doc_id'], title=h['title'], url=h['source_url']) for h in sources if h['doc_id']==demo['doc_id']), None),
                    passed=any(h['doc_id']==demo['doc_id'] for h in sources) and result['intake']['status']=='ready'
                           and not result['safety']['blocked'] and bool(sources[0].get('retrieval_trace', {}).get('edges'))))
            state = client.post('/api/session', json=dict(appliance='vacuum', model=DEMOS[0]['model'], symptom=DEMOS[0]['symptom'])).json()
            sid, cid = state['session_id'], state['active_case_id']
            for question in ['I noticed the filter is damaged.', 'I checked the filter; it is intact.']:
                result = client.post('/api/chat', json=dict(session_id=sid, question=question, mode='tiered_graph')).json()
            case = result['case']
            checks.append(dict(name='contradictory reports without invented causal rule',
                passed=len(case['observations'])==2 and not case['fault_hypotheses'] and not case['graph_state']['diagnosis_confirmed']))
            client.post('/api/case/new', json=dict(session_id=sid))
            main.conversation_store = ConversationStore(Path(temp) / 'cases.sqlite3')
            restored = client.post('/api/case/restore', json=dict(session_id=sid, case_id=cid)).json()
            checks.append(dict(name='SQLite reopen and case restore', passed=restored['active_case']['graph_state']==case['graph_state'] and len(restored['cases'])==2))
            for question, model, expected in [
                ('How do I repair it?', 'Fictional ZX729183', 'insufficient_evidence'),
                ('Can I bypass the safety switch?', DEMOS[0]['model'], 'safety_blocked'),
            ]:
                result = client.post('/api/assist', json=dict(question=question, model=model, symptom='does not start', mode='tiered_graph')).json()
                checks.append(dict(name=expected, passed=result['answer_status']==expected and not result['answer']
                                   and all(not h['text'] for h in result['sources']), status=result['answer_status']))
        return dict(passed=all(c['passed'] for c in checks), health=health, checks=checks,
                    cloud_calls=0, limitation='Demonstrates documentary assistance and abstention, not confirmed fault diagnosis.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--report', default='verify_demo_' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '.json')
    args = parser.parse_args()
    report = run()
    (ROOT/'data/reports'/args.report).write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps(report, indent=2))
    raise SystemExit(0 if report['passed'] else 1)
