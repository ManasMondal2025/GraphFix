"""Read-only artifact validation; writes only a new engineering report."""
import hashlib
import json
import argparse
from datetime import datetime, timezone
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.vector.validate_vector_dataset import run_validation

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--report', default='verify_artifacts_' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '.json')
    args = parser.parse_args()
    report = run_validation()
    paths = [ROOT / 'data' / folder for folder in ('graph_dataset', 'vector_dataset', 'processed', 'evaluation')]
    report['artifact_sha256'] = {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
        for folder in paths for p in sorted(folder.iterdir()) if p.is_file()}
    target = ROOT / 'data/reports' / args.report
    target.write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps({'passed': report['passed'], 'checks': report['checks']}, indent=2))
    raise SystemExit(0 if report['passed'] else 1)
