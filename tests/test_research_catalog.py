import csv
import hashlib
import json
import os
import sqlite3
from pathlib import Path
from urllib.request import urlopen, Request
from urllib.error import HTTPError
from http.server import ThreadingHTTPServer
from threading import Thread
import pytest
from nilefinreports import collection, core, panel, catalog_view
from nilefinreports.dashboard import handler_factory

@pytest.fixture
def registry(tmp_path):
    path=tmp_path/'registry.sqlite'
    with core.database(path) as con:core.add_company(con,'EAST','الشرقية للدخان','Eastern Company')
    return path

def pdf(root,name='الشرقية للدخان (EAST) 2024 المستقلة.pdf',data=b'%PDF-1.7\nlocal test fixture'):
    p=root/'التقارير المالية المستقلة'/'2024'/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data);return p

def test_scan_unchanged_duplicates_and_original_bytes(registry,tmp_path):
    root=tmp_path/'reports';p=pdf(root);before=p.read_bytes()
    q=pdf(root,'copy (EAST) 2024 المستقلة.pdf',before)
    with core.database(registry) as con:
        r=collection.scan(con,root);assert r['counts']['new_documents']==1 and r['counts']['duplicate_content']==1
        rows=collection.local_rows(con);assert len(rows)==2
        assert rows[0]['ticker']=='EAST' and rows[0]['year']==2024 and rows[0]['statement_type']=='standalone'
        assert all(x['status']=='candidate' for x in rows)
        assert collection.scan(con,root)['counts']=={'unchanged':2}
        assert collection.fetch_local(con,rows[0]['sha256'],root)==before
    assert p.read_bytes()==q.read_bytes()==before

def test_changed_file_new_digest_and_stale_download(registry,tmp_path):
    root=tmp_path/'reports';p=pdf(root)
    with core.database(registry) as con:
        collection.scan(con,root);dig=collection.local_rows(con)[0]['sha256'];p.write_bytes(b'%PDF-1.7\nchanged')
        with pytest.raises(ValueError):collection.fetch_local(con,dig,root)
        counts=collection.scan(con,root)['counts'];assert counts['changed_location']==1
        assert collection.local_rows(con)[0]['sha256']!=dig
        assert con.execute('SELECT count(*) FROM local_documents').fetchone()[0]==2

def test_non_pdf_linked_path_and_root(registry,tmp_path):
    root=tmp_path/'reports';p=pdf(root,data=b'not really a pdf')
    other=tmp_path/'external.pdf';other.write_bytes(b'%PDF-1.7\nsecret')
    link=root/'linked.pdf'
    try:link.symlink_to(other)
    except OSError:pass
    with core.database(registry) as con:
        r=collection.scan(con,root);assert r['counts']['skipped']>=1
        assert not collection.local_rows(con)
        with pytest.raises(ValueError):collection.checked_path(root,'../external.pdf')
        with pytest.raises(ValueError):collection.fetch_local(con,hashlib.sha256(other.read_bytes()).hexdigest(),root)
        with pytest.raises(ValueError):collection.checked_root(Path(root.anchor))

def test_classification_conflicts():
    companies=[dict(ticker='EAST',name_ar='الشرقية للدخان',name_en='Eastern Company'),dict(ticker='OTHER',name_ar='شركة أخرى طويلة',name_en='Other Company')]
    r=collection.classify(Path('2024/EAST 2023 standalone consolidated.pdf'),companies)
    assert r['ticker']=='EAST' and r['year'] is None and r['statement_type']=='unknown'
    r=collection.classify(Path('2024/EAST standalone.pdf'),companies,'Other Company consolidated financial statements')
    assert r['ticker']=='' and r['statement_type']=='unknown'
    assert collection.classify(Path('EAST 2024 Q3 standalone.pdf'),companies)['frequency']=='quarterly'

def test_review_audit_and_explicit_scope(registry,tmp_path):
    root=tmp_path/'reports';pdf(root)
    with core.database(registry) as con:
        collection.scan(con,root);r=collection.local_rows(con)[0]
        with pytest.raises(ValueError):collection.decide(con,r['sha256'],'EAST',2024,'standalone','annual','reviewed','','')
        collection.decide(con,r['sha256'],'EAST',2024,'standalone','annual','reviewed','Reviewer','Compared title, period and pages manually')
        assert collection.local_rows(con)[0]['status']=='reviewed'
        assert con.execute('SELECT old_status,new_status FROM local_review_events').fetchone()[:]==('candidate','reviewed')

def test_case_snapshot_import_is_idempotent(registry,tmp_path):
    path=tmp_path/'cases.csv'
    r=dict(ticker='EAST',year=2024,statement_type='standalone',historical_status='Checked',latest_status='listed pending',url='https://example.com/report.pdf',relative_path='unknown.pdf',sha256='a'*64,evidence='Prior record only',snapshot='snapshot A')
    def write():
        with path.open('w',encoding='utf-8',newline='') as f:
            w=csv.DictWriter(f,fieldnames=collection.CASE_FIELDS);w.writeheader();w.writerow(r)
    write()
    with core.database(registry) as con:
        assert collection.import_cases(con,path)=={'imported':1}
        assert collection.import_cases(con,path)=={'unchanged':1}
        assert collection.research_rows(con)[0]['latest_status']=='listed pending'
        assert con.execute('SELECT count(*) FROM reports').fetchone()[0]==0
        r['latest_status']='changed';write()
        with pytest.raises(ValueError):collection.import_cases(con,path)
        a,b=catalog_view.filtered(con,'EAST','2024','standalone','listed pending');assert len(a)==1 and not b

def packet(ticker='EAST',year=2024,unit='thousands'):
    return dict(status='manual_transcription',ticker=ticker,year=year,statement_type='standalone',currency='EGP',unit=unit,sha256='a'*64,document_pages=4,figures={k:dict(value=v,page=2,note='=test evidence') for k,v in [('assets','100'),('liabilities','60'),('equity','40'),('net_income','5'),('revenue','20')]})

def test_panel_unbalanced_and_provenance(tmp_path):
    p=panel.build([packet(),packet(year=2022)]);assert len(p['panel'])==2 and len(p['evidence'])==10
    a=p['panel'][0];assert a['assets']=='100000' and a['balance_sheet_difference']=='0' and a['net_margin']=='0.25' and a['operating_cash_flow'] is None and not a['point_in_time']
    dest=tmp_path/'evidence.csv';panel.export(p,dest,'csv');assert "'=test evidence" in dest.read_text(encoding='utf-8-sig')
    with pytest.raises(ValueError):panel.export(p,dest,'csv')
    out=tmp_path/'panel.json';panel.export(p,out,'json');assert json.loads(out.read_text())['panel'][0]['year']==2022
    pytest.importorskip('openpyxl')
    from openpyxl import load_workbook
    x=tmp_path/'panel.xlsx';panel.export(p,x,'xlsx');w=load_workbook(x);assert w['Evidence']['K2'].data_type=='s' and w.sheetnames==['Panel','Evidence','Read me']

def test_panel_rejects_duplicate_candidates_and_bad_page():
    a=packet()
    with pytest.raises(ValueError):panel.build([a,a])
    a['status']='candidate'
    with pytest.raises(ValueError):panel.build([a])
    a['status']='manual_transcription';a['figures']['assets']['page']=999
    with pytest.raises(ValueError):panel.build([a])

def test_actual_local_http_catalog_pdf_guard(registry,tmp_path):
    root=tmp_path/'report_folder';p=pdf(root)
    with core.database(registry) as con:
        collection.scan(con,root);dig=collection.local_rows(con)[0]['sha256']
    # Bind temporary socket first; handler only responds to exact localhost Host.
    server=ThreadingHTTPServer(('127.0.0.1',0),handler_factory(registry,'token',0,local_root=root))
    port=server.server_port;server.RequestHandlerClass=handler_factory(registry,'token',port,local_root=root)
    thread=Thread(target=server.serve_forever,daemon=True);thread.start();base=f'http://127.0.0.1:{port}'
    try:
        with urlopen(base+'/catalog?lang=ar&q=EAST',timeout=10) as response:
            data=response.read().decode();assert 'dir="rtl"' in data and 'EAST' in data
        with urlopen(base+'/catalog/pdf?id='+dig,timeout=10) as response:
            assert response.read()==p.read_bytes() and 'attachment' in response.headers['Content-Disposition']
        with pytest.raises(HTTPError) as err:urlopen(base+'/catalog/pdf?id='+'0'*64,timeout=10)
        assert err.value.code==400
        with pytest.raises(HTTPError) as err:urlopen(Request(base+'/catalog/scan',data=b'csrf=bad&lang=en',method='POST'),timeout=10)
        assert err.value.code==403
        with urlopen(base+'/catalog/local.csv?q=EAST',timeout=10) as response:assert b'EAST' in response.read()
    finally:server.shutdown();server.server_close();thread.join(5)

def test_native_grouped_amount_alternatives_and_specific_labels():
    from nilefinreports.analysis import candidates
    rows=candidates(['Operating revenue (31) 18 527 811 974 21 657 256 289\nCost of sales (32) (10 192 200 227) (9 041 419 564)\nصافي أرباح العام قبل الضرائب 900\nمجمل ربح النشاط 100'])
    assert len(rows)==3 and rows[0]['field']=='revenue'
    assert rows[0]['space_group_alternatives']==['18527811974','21657256289']
    assert '(10192200227)' in rows[1]['number_tokens']
    assert rows[2]['field']=='gross_profit' and all(r['status']=='candidate' for r in rows)

def test_fiscal_end_is_validated_and_repeated_in_evidence():
    p=packet();p['fiscal_end']='2024-06-30'
    result=panel.build([p]);assert result['panel'][0]['fiscal_end']=='2024-06-30'
    assert all(x['fiscal_end']=='2024-06-30' for x in result['evidence'])
    p['fiscal_end']='2023-06-30'
    with pytest.raises(ValueError):panel.build([p])


def test_custom_research_project_850_cases_is_idempotent(registry):
    with core.database(registry) as con:
        for i in range(84):
            core.add_company(con,f'T{i:03}',f'شركة {i}',f'Company {i}')
        symbols=[r[0] for r in con.execute('SELECT ticker FROM companies')]
        args=('رسالة الماجستير',symbols,range(2021,2026),['standalone','consolidated'])
        created=collection.create_project_cases(con,*args)
        assert created['created']==850 and created['total']==850
        con.execute("UPDATE research_cases SET latest_status='reviewed' WHERE ticker='EAST' AND year=2024 AND statement_type='standalone'")
        repeated=collection.create_project_cases(con,*args)
        assert repeated['created']==0 and repeated['unchanged']==850
        assert con.execute("SELECT count(*) FROM research_cases WHERE latest_status='reviewed'").fetchone()[0]==1
        with pytest.raises(ValueError,match='registered'):
            collection.create_project_cases(con,'new',['UNKNOWN'],[2024],['standalone'])
        with pytest.raises(ValueError,match='Select'):
            collection.create_project_cases(con,'new',[],[2024],['standalone'])
        assert con.execute('SELECT count(*) FROM research_cases').fetchone()[0]==850
