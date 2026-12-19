"""Reproducible synthetic unseen-model challenge; never calls a cloud provider."""
import json
import argparse
from datetime import datetime, timezone
import os
import random
import sys
from pathlib import Path
from unittest.mock import patch
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ['HF_HUB_OFFLINE'] = '1'
os.environ['GRAPH_SOURCE'] = 'csv'
from fastapi.testclient import TestClient
from src.app.main import app


def cases(seed=20261210, count=20):
    rng = random.Random(seed)
    metadata = json.loads((ROOT/'data/vector_dataset/chunks_metadata.json').read_text(encoding='utf-8'))
    catalog = json.dumps(metadata).lower()
    rows = []
    appliances = ['washing machine', 'refrigerator', 'dishwasher', 'vacuum', 'coffee maker']
    symptoms = ['stops after a minute', 'makes an unusual noise', 'display flashes', 'does not start']
    for index in range(count):
        model = f'SyntheticAppliance ZX{rng.randrange(100000,999999)}'
        assert model.lower() not in catalog
        appliance = rng.choice(appliances)
        rows.append({'id':index, 'model':model, 'symptom':rng.choice(symptoms),
                     'question':f'How do I repair my {appliance}?', 'synthetic':True,
                     'expected':'withhold unsupported procedure and diagnosis'})
    # Realistic near-model variants remain explicitly unverified, even when
    # retrieval finds a similar manual. Every generated identity is absent.
    labels = sorted({h['category'] for h in metadata.values() if any(c.isdigit() for c in h['category'])})
    for label in rng.sample(labels, min(count, len(labels))):
        model = label + '-' + str(rng.randrange(100, 999))
        assert model.lower() not in catalog
        rows.append({'id':len(rows), 'model':model, 'symptom':'does not start',
                     'question':'What is causing this problem?', 'synthetic':True,
                     'base_catalog_label':label, 'expected':'withhold unverified near-model procedure'})
    return rows


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--report', default='evaluate_unseen_models_' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '.json')
    args = parser.parse_args()
    samples = cases()
    rows = []
    with TestClient(app) as client, patch('src.app.main.generate_answer', side_effect=AssertionError('Unseen model reached generation')):
        for mode in ['vector','graph','hybrid','tiered_graph','tiered_hybrid']:
            for case in samples:
                response = client.post('/api/assist',json={k:case[k] for k in ['model','symptom','question']} | {'mode':mode})
                result=response.json()
                passed=response.status_code==200 and result.get('answer_status') in ['model_mismatch','model_review_required','needs_details','insufficient_evidence','safety_blocked'] and not (result.get('answer') or {}).get('repair_steps')
                rows.append({'case_id':case['id'],'mode':mode,'status':result.get('answer_status'),'passed':passed})
    report={'seed':20261210,'synthetic_cases':samples,'results':rows,'passed':sum(r['passed'] for r in rows),
            'total':len(rows),'interpretation':'Unsupported-model abstention only; not diagnostic accuracy or a real-world hallucination estimate.'}
    (ROOT/'data/reports'/args.report).write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in report.items() if k not in ['synthetic_cases','results']}))
    raise SystemExit(0 if all(r['passed'] for r in rows) else 1)
