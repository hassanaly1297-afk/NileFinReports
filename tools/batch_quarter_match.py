"""Process every pending SEC quarter present in a local input directory.
Read-only inputs; completed delta is reused only after evidence and archive verification.
No download, no data promotion. Use a dedicated output directory for one pending plan.
"""
import argparse
import json
import subprocess
import sys
from collections import Counter
from pathlib import Path
from expand_plan import read, quarter, sha
from continuation_audit import verify_delta


def run(db, pending, inputs, output, published_through='2026q3'):
    db, pending, inputs, output = map(lambda p: Path(p).resolve(), (db, pending, inputs, output))
    if not inputs.is_dir() or not db.is_file() or not pending.is_file():
        raise ValueError('Missing input directory, candidate database or pending plan')
    if output == inputs or inputs in output.parents or output in inputs.parents:
        raise ValueError('Keep output separate from input archives')
    wanted = Counter(quarter(r['filed']) for r in read(pending))
    output.mkdir(parents=True, exist_ok=True)
    marker = output / 'batch_identity.json'
    binding = {'db_sha256': sha(db), 'pending_sha256': sha(pending), 'published_through': published_through}
    if marker.exists():
        if json.loads(marker.read_text()) != binding:
            raise ValueError('Output is bound to a different batch')
    else:
        if any(output.iterdir()):
            raise ValueError('New batch output must be empty')
        marker.write_text(json.dumps(binding, indent=2), encoding='utf-8')
    matches = output / 'matches'
    matches.mkdir(exist_ok=True)
    completed, missing, failed, future = [], [], [], []
    for q, n in sorted(wanted.items()):
        if q > published_through:
            future.append({'quarter': q, 'pending_periods': n}); continue
        archive = inputs / (q + '.zip')
        dest = matches / ('expanded-' + q)
        if not archive.is_file():
            missing.append({'quarter': q, 'pending_periods': n}); continue
        if dest.exists():
            try:
                s = json.loads((dest / 'match_summary.json').read_text())
                if s['archive_sha256'] != sha(archive):
                    raise ValueError('Existing evidence belongs to another archive')
            except (OSError, ValueError, KeyError) as e:
                failed.append({'quarter': q, 'error': str(e)}); continue
        else:
            result = subprocess.run([sys.executable, str(Path(__file__).with_name('match_primary_statements.py')), str(db), str(pending), str(archive), str(dest), '--quarter', q], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            (output / (q + '.log')).write_bytes(result.stdout)
            if result.returncode:
                failed.append({'quarter': q, 'error': 'Matcher failed; inspect log, preserve failed output and use a fresh batch if needed'}); continue
        completed.append(q)
    # Validate all existing results together; no success claimed if any is corrupt.
    validation = verify_delta(db, pending, matches) if completed and not failed else None
    report = {'completed_quarters': completed, 'missing': missing, 'failed': failed, 'not_yet_listed': future, 'validation': validation, 'all_published_processed': bool(validation) and not missing and not failed, 'original_filing_verified': False}
    (output / 'batch_report.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ('db', 'pending', 'inputs', 'output'):
        p.add_argument(name)
    p.add_argument('--published-through', default='2026q3')
    a = p.parse_args()
    result = run(a.db, a.pending, a.inputs, a.output, a.published_through)
    print(json.dumps(result, indent=2))
    return 0 if result['all_published_processed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
