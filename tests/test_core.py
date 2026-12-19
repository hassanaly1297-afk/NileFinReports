import csv
import hashlib
import sqlite3
import pytest
from nilefinreports import core
from nilefinreports.cli import main

@pytest.fixture
def db(tmp_path):
    with core.database(tmp_path/'db.sqlite') as con:
        core.add_company(con,'abc','شركة','Company')
        yield con

def test_coverage_empty(db):
    rows=core.coverage(db,2021,2025)
    assert len(rows)==10 and all(r['status']=='missing' for r in rows)

def test_candidate_dedup_review(db):
    url='https://example.com/a.pdf'
    for _ in range(2): core.add_report(db,'ABC',2025,'standalone',url,'IR')
    rows=core.coverage(db,2025,2025)
    assert rows[0]['status']=='candidate' and len(rows[0]['links'])==1
    core.review_report(db,'ABC',2025,'standalone',url,'reviewed','manual example evidence')
    core.add_report(db,'ABC',2025,'standalone',url,'Other')
    assert core.coverage(db,2025,2025)[0]['status']=='reviewed'
    core.review_report(db,'ABC',2025,'standalone',url,'rejected','wrong year')
    assert core.coverage(db,2025,2025)[0]['status']=='missing'

@pytest.mark.parametrize('url',['javascript:alert(1)','file:///tmp/a.pdf','https://user:pass@example.com/a','https://','https://ex ample.com/a'])
def test_invalid_urls(url):
    with pytest.raises(ValueError): core.report_url(url)

def test_unknown_company(db):
    with pytest.raises(sqlite3.IntegrityError): core.add_report(db,'NO',2025,'standalone','https://example.com/a','IR')

def test_review_requires_note(db):
    with pytest.raises(ValueError): core.review_report(db,'ABC',2025,'standalone','https://example.com/a','reviewed',' ')

def test_html_escaping(db,tmp_path):
    core.add_company(db,'ABC','شركة','<script>alert(1)</script>')
    core.add_report(db,'ABC',2025,'consolidated','https://example.com/a.pdf','<img>')
    core.export_html(db,tmp_path/'out',2025,2025)
    content=(tmp_path/'out/consolidated/2025/index.html').read_text(encoding='utf-8')
    assert '<script>' not in content and '&lt;script&gt;' in content and '&lt;img&gt;' in content
    assert (tmp_path/'out/standalone/2025/index.html').exists()

def test_discover(tmp_path):
    p=tmp_path/'site.html'; p.write_text('<a href="a.PDF?x=1">a</a><a href="a.PDF?x=1">dup</a><a href="javascript:a.pdf">bad</a><a href="b.html">other</a>')
    assert core.discover_html(p,'https://example.com/ir/')==['https://example.com/ir/a.PDF?x=1']

def test_pdf_fingerprint(tmp_path):
    p=tmp_path/'a.pdf'; data=b'%PDF-1.7\nsynthetic'; p.write_bytes(data)
    assert core.inspect_pdf(p)=={'pdf_header':True,'bytes':len(data),'sha256':hashlib.sha256(data).hexdigest()}
    p.write_bytes(b'not pdf'); assert not core.inspect_pdf(p)['pdf_header']

def test_csv_candidate_only(db,tmp_path):
    p=tmp_path/'r.csv'; p.write_text('ticker,year,statement_type,url,source,status\nABC,2025,standalone,https://example.com/a.pdf,=1+1,reviewed\n')
    assert core.import_csv(db,p,'reports')==1
    assert core.coverage(db,2025,2025)[0]['status']=='candidate'
    core.export_csv(db,tmp_path/'out.csv')
    with open(tmp_path/'out.csv',encoding='utf-8-sig') as f: assert next(csv.DictReader(f))['source']=="'=1+1"

def test_invalid_years(db):
    with pytest.raises(ValueError): core.coverage(db,2025,2021)
    with pytest.raises(ValueError): core.year_value(3000)

def test_cli(tmp_path,capsys):
    db=str(tmp_path/'cli.sqlite')
    assert main(['--db',db,'init'])==0
    assert main(['--db',db,'coverage'])==0
    assert '"slots": 0' in capsys.readouterr().out
