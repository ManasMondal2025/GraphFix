"""Compare protected files with a prior manifest; never repair or rewrite them."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3

ROOT = Path(__file__).resolve().parents[1]


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--snapshot', type=Path, default=ROOT/'backups/graphfix-c-20261210-230224')
    parser.add_argument('--report', default='verify_preservation_' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '.json')
    args = parser.parse_args()
    manifest = json.loads((args.snapshot/'protected.json').read_text(encoding='utf-8'))
    changed = []
    for relative, original in manifest.items():
        path = ROOT/relative
        if (not path.is_file() or path.stat().st_size != original['size']
                or hashlib.sha256(path.read_bytes()).hexdigest() != original['sha256']):
            changed.append(relative)
    integrity = {}
    for path in (ROOT/'data/conversation').glob('*.sqlite3'):
        connection = sqlite3.connect(path.as_uri()+'?mode=ro', uri=True)
        try:
            integrity[path.name] = connection.execute('PRAGMA integrity_check').fetchone()[0]
        finally:
            connection.close()
    report = dict(passed=not changed and all(v=='ok' for v in integrity.values()),
                  snapshot=str(args.snapshot), protected_files=len(manifest), changed=changed,
                  sqlite_integrity=integrity)
    (ROOT/'data/reports'/args.report).write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps(report, indent=2))
    raise SystemExit(0 if report['passed'] else 1)
