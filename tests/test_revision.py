from contextlib import closing
import json
import socket
import sqlite3
from pathlib import Path
import pytest
from nilefinreports import core, network, analysis
from nilefinreports.cli import main
from nilefinreports.dashboard import render

@pytest.fixture
def registry(tmp_path):
    with core.database(tmp_path/'registry.sqlite') as con:
        core.add_company(con,'ABC','شركة','Company')
        yield con

@pytest.mark.parametrize('value',[2025.5, True, '2025.0'])
def test_year_strict(value):
    with pytest.raises(ValueError): core.year_value(value)

@pytest.mark.parametrize('url',['https://example.com:bad/x','https://example.com\\@other.org/x','https://example.com/a\x7f'])
def test_bad_url(url):
    with pytest.raises(ValueError): core.report_url(url)

def test_fragment_dedup(registry):
    for url in ['https://example.com/a.pdf#page=3','https://example.com/a.pdf']:
        core.add_report(registry,'ABC',2025,'standalone',url,'IR')
    assert registry.execute('SELECT count(*) FROM reports').fetchone()[0]==1

def test_review_history(registry):
    u='https://example.com/a.pdf'
    core.add_report(registry,'ABC',2025,'standalone',u,'IR')
    core.review_report(registry,'ABC',2025,'standalone',u,'reviewed','p1')
    core.review_report(registry,'ABC',2025,'standalone',u,'rejected','wrong period')
    rows=registry.execute('SELECT * FROM review_history ORDER BY id').fetchall()
    assert [(r['old_status'],r['new_status']) for r in rows]==[('candidate','reviewed'),('reviewed','rejected')]
    assert rows[1]['old_note']=='p1' and rows[0]['recorded_at'].endswith('+00:00')

def test_exclude_restore(registry,tmp_path):
    core.set_exclusion(registry,'ABC',2025,'consolidated','No subsidiaries; evidence p. 3')
    rows=core.coverage(registry,2025,2025)
    assert rows[1]['status']=='not_applicable' and rows[1]['exclusion_reason']
    assert 'No subsidiaries' in render(registry,'token',2025,2025)
    core.export_html(registry,tmp_path/'export',2025,2025)
    assert 'No subsidiaries' in (tmp_path/'export/consolidated/2025/index.html').read_text(encoding='utf-8')
    with pytest.raises(ValueError): core.add_report(registry,'ABC',2025,'consolidated','https://example.com/a','IR')
    core.set_exclusion(registry,'ABC',2025,'consolidated')
    assert core.coverage(registry,2025,2025)[1]['status']=='missing'

def test_conflicting_exclusion(registry):
    core.add_report(registry,'ABC',2025,'standalone','https://example.com/a','IR')
    with pytest.raises(ValueError): core.set_exclusion(registry,'ABC',2025,'standalone','reason')
    with pytest.raises(ValueError): core.set_exclusion(registry,'ABC',2024,'standalone',' ')

def test_review_excluded(registry):
    u='https://example.com/a'
    core.add_report(registry,'ABC',2025,'standalone',u,'IR')
    core.review_report(registry,'ABC',2025,'standalone',u,'rejected','wrong')
    core.set_exclusion(registry,'ABC',2025,'standalone','not required')
    with pytest.raises(ValueError): core.review_report(registry,'ABC',2025,'standalone',u,'reviewed','revised')

def test_backup(registry,tmp_path):
    target=tmp_path/'backup.sqlite'
    with pytest.raises(ValueError): core.backup_database(registry,target)
    registry.commit()
    core.backup_database(registry,target)
    with closing(sqlite3.connect(target)) as c:
        assert c.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
        assert c.execute('SELECT ticker FROM companies').fetchone()[0]=='ABC'
    with pytest.raises(FileExistsError): core.backup_database(registry,target)

def test_old_db_migration(tmp_path):
    p=tmp_path/'old.sqlite'
    with closing(sqlite3.connect(p)) as c, c:
        c.execute('CREATE TABLE companies(ticker TEXT PRIMARY KEY,name_ar TEXT NOT NULL,name_en TEXT NOT NULL)')
        c.execute("INSERT INTO companies VALUES ('ABC','ar','en')")
    with core.database(p) as c:
        assert len(core.coverage(c,2025,2025))==2
        core.set_exclusion(c,'ABC',2025,'standalone','reason')

def test_mixed_dns_rejected(monkeypatch):
    def answer(*a,**k): return [(socket.AF_INET,socket.SOCK_STREAM,6,'',('8.8.8.8',443)),(socket.AF_INET,socket.SOCK_STREAM,6,'',('127.0.0.1',443))]
    monkeypatch.setattr(socket,'getaddrinfo',answer)
    with pytest.raises(ValueError): network.resolve_public('https://example.com')

def test_pinned_connect_no_reresolve(monkeypatch):
    calls=[]
    class Sock:
        def settimeout(self,t): pass
        def connect(self,addr): calls.append(addr)
    monkeypatch.setattr(socket,'socket',lambda *a:Sock())
    monkeypatch.setattr(socket,'getaddrinfo',lambda *a,**k:pytest.fail('DNS resolution during connect'))
    network.pinned_socket([(socket.AF_INET,socket.SOCK_STREAM,6,'',('8.8.8.8',443))],1)
    assert calls==[('8.8.8.8',443)]

def test_batch_failures(monkeypatch):
    def discover(u,c):
        if u=='bad': raise ValueError('invalid')
        return [{'url':u+'/a.pdf'}]
    monkeypatch.setattr(network,'discover',discover)
    result=network.discover_many(['good','bad','good'],object())
    assert len(result)==2 and result[0]['candidates'] and result[1]['error']=='invalid'

def test_batch_limit():
    with pytest.raises(ValueError): network.discover_many([])
    with pytest.raises(ValueError): network.discover_many([str(i) for i in range(101)])

def test_arabic_normalization():
    found=analysis.candidates(['إِجمالي الأُصول ١٬٢٣٤٫٥٠ (٣٠٠)','total assets 12,34'])
    assert len(found)==1 and found[0]['number_tokens']==['1,234.50','(300)']

def test_extreme_decimal():
    with pytest.raises(ValueError): analysis.ratios({'assets':'1e99999'})

def test_cli_exclude_backup(tmp_path,capsys):
    db=str(tmp_path/'db.sqlite'); args=['--db',db]
    assert main(args+['add-company','ABC','ar','en'])==0
    assert main(args+['exclude-slot','ABC','2025','consolidated','reason'])==0
    assert main(args+['coverage','--start','2025','--end','2025'])==0
    assert json.loads(capsys.readouterr().out)['not_applicable']==1
    assert main(args+['backup',str(tmp_path/'copy.sqlite')])==0

def test_legacy_fragment_review(registry):
    registry.execute("INSERT INTO reports(ticker,year,statement_type,url,source) VALUES (?,?,?,?,?)", ('ABC',2025,'standalone','https://example.com/a.pdf#page=2','IR'))
    core.review_report(registry,'ABC',2025,'standalone','https://example.com/a.pdf#page=2','reviewed','page 2')
    assert core.coverage(registry,2025,2025)[0]['status']=='reviewed'

def test_incomplete_csv(registry,tmp_path):
    p=tmp_path/'broken.csv'; p.write_text('ticker,year,statement_type,url,source\nABC,2025,standalone\n')
    with pytest.raises(ValueError,match='Incomplete CSV row'): core.import_csv(registry,p,'reports')
