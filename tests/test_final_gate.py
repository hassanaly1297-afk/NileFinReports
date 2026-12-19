import csv, json, sqlite3
from pathlib import Path
import pytest
from nilefinreports import globaldb as g
from nilefinreports.quality import annual_coverage
from nilefinreports.cli import main
ROOT=Path(__file__).resolve().parents[1]

def populated(path):
    with g.database(path) as c:
        for name in ('global_seed_dated.csv','rc6_verified_additions.csv','completion_additions.csv'):
            g.ingest(c,g.csv_rows(ROOT/'examples'/name))


def test_annual_completeness_and_asof(tmp_path):
    p=tmp_path/'global.sqlite'; populated(p)
    with g.database(p) as c:
        report=annual_coverage(c)
        assert report['complete_companies']==4 and report['facts']==176
        assert all(len(e['complete_years'])==5 for e in report['entities'])
        assert annual_coverage(c,as_of='2020-12-31')['complete_companies']==0
        assert annual_coverage(c,2021,2021)['complete_companies']==4
        assert annual_coverage(c,as_of='2025-01-01')['complete_companies']==0

@pytest.mark.parametrize('value',[None,True,[],{},()])
def test_invalid_fact_type_rollback(tmp_path,value):
    row=next(g.csv_rows(ROOT/'examples/global_seed_dated.csv'));bad=dict(row,source=value)
    with g.database(tmp_path/'facts') as c:
        with pytest.raises(ValueError): g.ingest(c,[row,bad])
        assert g.summary(c)['facts']==g.summary(c)['companies']==0

@pytest.mark.parametrize('changes',[{'start':'2021-07-01'},{'scope':'unknown'},{'filed':''},{'status':'structured_candidate'},{'unit':'EUR'},{'form':'10-Q'},{'taxonomy':'custom'}])
def test_ineligible_annual_fact(tmp_path,changes):
    p=tmp_path/'global.sqlite'; populated(p)
    with g.database(p) as c:
        c.execute("DELETE FROM global_facts WHERE concept='revenue' AND entity_id='SEC:0000320193' AND end='2021-09-25'")
        row=next(r for r in g.csv_rows(ROOT/'examples/global_seed_dated.csv') if r['entity_id']=='SEC:0000320193' and r['concept']=='revenue' and r['end']=='2021-09-25')
        g.ingest(c,[dict(row,**changes)])
        assert annual_coverage(c)['complete_companies']==3


def test_conflicting_revision_is_not_counted(tmp_path):
    p=tmp_path/'global.sqlite'; populated(p)
    with g.database(p) as c:
        row=next(g.csv_rows(ROOT/'examples/global_seed_dated.csv'))
        g.ingest(c,[dict(row,value='1',filed='2026-12-15',locator='revision test')])
        report=annual_coverage(c)
        assert report['complete_companies']==3
        assert annual_coverage(c,as_of='2026-12-14')['complete_companies']==4


def test_cli_quality_and_invalid_dates(tmp_path,capsys):
    p=tmp_path/'global.sqlite';populated(p)
    assert main(['--db',str(p),'global-quality'])==0
    assert json.loads(capsys.readouterr().out)['complete_companies']==4
    with g.database(p) as c:
        for args in [(2025,2021,''),(True,2025,''),(2021,2025,'20250101')]:
            with pytest.raises(ValueError): annual_coverage(c,*args)
