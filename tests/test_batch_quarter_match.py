"""Offline orchestration tests using synthetic inputs only."""
import sys
from pathlib import Path
import pytest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from batch_quarter_match import run
from expand_plan import write


def setup(tmp_path):
    db = tmp_path / 'db'; db.write_bytes(b'synthetic')
    plan = tmp_path / 'plan.csv'
    write(plan, [{'filed':'2025-01-01'}, {'filed':'2025-03-02'}, {'filed':'2026-11-01'}], ('filed',))
    inputs = tmp_path / 'inputs'; inputs.mkdir()
    return db, plan, inputs, tmp_path / 'output'


def test_missing_and_future(tmp_path):
    db, plan, inputs, out = setup(tmp_path)
    r = run(db, plan, inputs, out)
    assert r['missing'] == [{'quarter':'2025q1','pending_periods':2}]
    assert r['not_yet_listed'] == [{'quarter':'2026q4','pending_periods':1}]
    assert not r['all_published_processed'] and not r['original_filing_verified']
    assert run(db, plan, inputs, out) == r


def test_changed_batch_refused(tmp_path):
    db, plan, inputs, out = setup(tmp_path)
    run(db, plan, inputs, out); db.write_bytes(b'changed')
    with pytest.raises(ValueError, match='different batch'):
        run(db, plan, inputs, out)


def test_input_output_isolation(tmp_path):
    db, plan, inputs, out = setup(tmp_path)
    with pytest.raises(ValueError, match='separate'):
        run(db, plan, inputs, inputs / 'out')


def test_invalid_archive_not_counted(tmp_path):
    db, plan, inputs, out = setup(tmp_path)
    (inputs / '2025q1.zip').write_bytes(b'not a zip')
    # Matcher rejects incomplete plan/archive; failure must not be counted as success.
    r = run(db, plan, inputs, out)
    assert not r['completed_quarters'] and r['failed'][0]['quarter'] == '2025q1'
    assert not r['all_published_processed']
