import json,zipfile
import pytest
from nilefinreports import globaldb as g,resume
from nilefinreports.quality import annual_coverage


def payload(cik):
    facts=[dict(val=10,end='2024-12-31',filed='2025-02-01',accn=f'{cik:010d}-25-000001',form='10-K'),dict(val=5,end='2020-12-31',filed='2021-02-01',accn=f'{cik:010d}-21-000001',form='10-K')]
    return dict(cik=cik,entityName='Test '+str(cik),facts={'us-gaap':{'Assets':{'units':{'USD':facts}},'Extra':{'units':{'USD':facts}}}})


def archive(p,corrupt=False):
    with zipfile.ZipFile(p,'w') as z:
        for i in (1,2,3):z.writestr(f'CIK{i:010d}.json',json.dumps(payload(9 if corrupt and i==3 else i)))
    return p


def test_resume_selection_idempotence(tmp_path):
    p=archive(tmp_path/'bulk.zip')
    with g.database(tmp_path/'db') as c:
        a=resume.import_archive(c,p,max_companies=1)
        assert a['companies_examined']==1 and a['inserted_this_run']==1 and not a['complete']
        b=resume.import_archive(c,p,max_companies=2)
        assert b['job_id']==a['job_id'] and b['complete'] and b['total_inserted']==3
        assert resume.import_archive(c,p)['inserted_this_run']==0
        assert annual_coverage(c)['complete_companies']==0 and g.summary(c)['facts']==3
        all_fields=resume.import_archive(c,p,core_only=False)
        assert all_fields['job_id']!=a['job_id'] and all_fields['inserted_this_run']==3 and g.summary(c)['facts']==6
        assert c.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
        assert not c.execute('PRAGMA foreign_key_check').fetchall()


def test_mismatched_member_quarantined_preserves_checkpoint(tmp_path):
    p=archive(tmp_path/'bad.zip',True)
    with g.database(tmp_path/'db') as c:
        r=resume.import_archive(c,p)
        assert r['complete'] and r['total_skipped']==1 and r['total_inserted']==2
        assert g.summary(c)['facts']==2
        assert c.execute('select reason from sec_import_skips').fetchone()[0].startswith('cik_mismatch')
    with g.database(tmp_path/'db') as c:
        r=resume.import_archive(c,p)
        assert r['inserted_this_run']==0 and r['total_skipped']==1
        assert g.summary(c)['facts']==2 and c.execute('select count(*) from sec_import_checkpoints').fetchone()[0]==3
        assert not c.execute('pragma foreign_key_check').fetchall()


def test_missing_name_quarantined_continues(tmp_path):
    p=tmp_path/'empty.zip'
    with zipfile.ZipFile(p,'w') as z:
        for i in (1,2,3):
            row=payload(i)
            if i==2: row['entityName']=''
            z.writestr(f'CIK{i:010d}.json',json.dumps(row))
    with g.database(tmp_path/'db') as c:
        assert resume.import_archive(c,p,max_companies=2)['total_skipped']==1
        r=resume.import_archive(c,p)
        assert r['complete'] and r['total_inserted']==2
        assert c.execute('select reason from sec_import_skips').fetchone()[0]=='missing_entity_name'


def test_invalid_zip_still_fails(tmp_path):
    p=tmp_path/'broken.zip';p.write_bytes(b'not a zip')
    with g.database(tmp_path/'db') as c:
        with pytest.raises(ValueError,match='Invalid ZIP archive'):resume.import_archive(c,p)
        assert g.summary(c)['facts']==0


def test_snapshot_requires_valid_accounting(tmp_path):
    from test_completion import snapshot_rows,write_snapshot
    from nilefinreports import snapshot
    rows=list(snapshot_rows());rows[0]['value']='201';p=tmp_path/'bad.gz';write_snapshot(p,rows)
    with g.database(tmp_path/'db') as c:
        d=snapshot.import_snapshot(c,p)['digest'];r=snapshot.quality_report(c,d)
        assert r['complete_companies']==0 and r['complete_periods']==4


def test_decimal_exact_accounting(tmp_path):
    from pathlib import Path
    sample=Path(__file__).resolve().parents[1]/'examples/global_seed_dated.csv'
    rows=list(g.csv_rows(sample));selected=[r for r in rows if r['entity_id']=='SEC:0000320193' and r['end']=='2021-09-25']
    # Test the high precision balance check on complete sample data, modify one balance by one unit far below default Decimal precision.
    with g.database(tmp_path/'db') as c:
        for name in ('global_seed_dated.csv','rc6_verified_additions.csv','completion_additions.csv'):
            g.ingest(c,g.csv_rows(sample.parent/name))
        for concept,value in [('assets','1000000000000000000000000000001'),('liabilities','1000000000000000000000000000000'),('equity','0')]:
            c.execute('UPDATE global_facts SET value=? WHERE entity_id=? AND end=? AND concept=?',(value,'SEC:0000320193','2021-09-25',concept))
        assert annual_coverage(c,2021,2021)['complete_companies']==3
