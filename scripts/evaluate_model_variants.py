"""Curated identity perturbations against real saved catalog identities."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.generation.guardrails import model_compatibility


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--report', default='evaluate_model_variants_' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '.json')
    args = parser.parse_args()
    metadata = json.loads((ROOT/'data/vector_dataset/chunks_metadata.json').read_text(encoding='utf-8'))
    challenge = json.loads((ROOT/'data/challenges/model_variants.json').read_text(encoding='utf-8'))
    rows = []
    for case in challenge['cases']:
        hit = next(h for h in metadata.values() if h['doc_id'] == case['doc_id'])
        result = model_compatibility(case['model'], hit, metadata)
        rows.append({**case, 'actual': result['status'], 'passed': result['status']==case['expected']
                     and not result['verified_compatible']})
    report = dict(passed=all(r['passed'] for r in rows), cases=rows, note=challenge['note'],
                  scope='Compatibility classifier only; not end-to-end typo recovery or diagnostic accuracy.')
    (ROOT/'data/reports'/args.report).write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps(dict(passed=report['passed'], total=len(rows), failures=[r for r in rows if not r['passed']]), indent=2))
    raise SystemExit(0 if report['passed'] else 1)
