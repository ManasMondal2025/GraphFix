"""One real grounded application request; requires locally configured Groq.

Never prints credentials or raw provider errors. Does not modify master data.
"""
import json
import argparse
from datetime import datetime, timezone
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ['GRAPH_SOURCE'] = 'csv'
os.environ['CONVERSATION_DB'] = str(ROOT / 'data/conversation/live-smoke.sqlite3')

from fastapi.testclient import TestClient
from src.app.main import app
from src.generation.provider import provider_config


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--report', default='live_groq_smoke_' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '.json')
    args = parser.parse_args()
    config = provider_config()
    if config['provider'] != 'groq' or not config['configured']:
        print('Live check not run: configure LLM_PROVIDER=groq and GROQ_API_KEY locally.')
        raise SystemExit(2)
    with TestClient(app) as client:
        response = client.post('/api/assist', json={
            'question': 'How do I clean the air filter?', 'model': 'iRobot Roomba 4100',
            'symptom': 'air filter clogged with dust', 'mode': 'graph', 'limit': 8})
        result = response.json()
    answer = result.get('answer') or {}
    report = {'provider': 'groq', 'model': config['model'], 'http_status': response.status_code,
              'answer_status': result.get('answer_status'), 'answer_method': answer.get('answer_method'),
              'repair_step_count': len(answer.get('repair_steps', [])),
              'source_count': len(result.get('sources', [])),
              'validation_warnings': answer.get('validation_warnings', []),
              'error': result.get('answer_error'),
              'passed': response.status_code == 200 and result.get('answer_status') == 'generated'
                        and answer.get('answer_method') == 'llm_quote_and_source_procedure'}
    (ROOT / 'data/reports' / args.report).write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps(report, indent=2))
    raise SystemExit(0 if report['passed'] else 1)
