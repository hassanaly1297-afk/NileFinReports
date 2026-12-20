import json, os, subprocess, sys, zipfile
from pathlib import Path
from decimal import Decimal as D
import pytest
from nilefinreports import earnings, globaldb as g, ocr, analysis, tables, docsearch, evidence, cli, process_guard, bulk, local_ai, xbrl

def cohort():
    # Synthetic, known coefficients; NOT a real data sample or accuracy claim.
    rows=[]
    for i in range(12):
        a=100+13*i; dr=5+(i*i%19); ppe=40+(i*7%31); dc=2+i%4
        accrual=2+.3*dr+.1*ppe
        rows.append(dict(entity_id=f'T{i}',industry='manufacturing',year=2025,currency='USD',scope='consolidated',prior_assets=a,net_income=20+accrual,operating_cash_flow=20,revenue=100+dr,prior_revenue=100,receivables=20+dc,prior_receivables=20,gross_ppe=ppe))
    return rows

def test_modified_jones_reference():
    pytest.importorskip('numpy')
    rows=cohort(); r=earnings.modified_jones(rows,comparable=True)
    assert r['coefficients']==pytest.approx(dict(inverse_assets=2,delta_revenue=.3,gross_ppe=.1))
    assert r['diagnostics']['n']==12
    for row,result in zip(rows,r['results']):
        assert result['discretionary_accruals']==pytest.approx(.3*(row['receivables']-row['prior_receivables'])/row['prior_assets'])

@pytest.mark.parametrize('change',[{'currency':'EUR'},{'year':2024},{'entity_id':'T0'},{'prior_assets':0},{'gross_ppe':-1},{'receivables':None},{'industry':''}])
def test_jones_rejects(change):
    rows=cohort();rows[1].update(change)
    with pytest.raises(ValueError):earnings.modified_jones(rows,comparable=True)

def test_jones_rank_and_consent():
    pytest.importorskip('numpy')
    rows=cohort()
    with pytest.raises(ValueError):earnings.modified_jones(rows)
    for row in rows:row['gross_ppe']=40;row['revenue']=100;row['prior_revenue']=100
    with pytest.raises(ValueError,match='Rank'):earnings.modified_jones(rows,comparable=True)

def series():
    rows=[]; v=.2
    for year in range(2018,2026):
        rows.append(dict(entity_id='A',currency='USD',scope='consolidated',year=year,prior_assets=100,net_income=v*100));v=.04+.6*v
    return rows

def test_persistence_reference(tmp_path,capsys):
    pytest.importorskip('numpy')
    r=earnings.persistence(series(),comparable=True)
    assert r['persistence']==pytest.approx(.6) and r['intercept']==pytest.approx(.04)
    p=tmp_path/'p.json';p.write_text(json.dumps(dict(rows=series(),comparable=True)))
    assert cli.main(['earnings-quality',str(p),'--method','persistence'])==0
    assert json.loads(capsys.readouterr().out)['persistence']==pytest.approx(.6)

@pytest.mark.parametrize('change',[{'year':2020},{'prior_assets':0},{'currency':'EUR'},{'entity_id':''}])
def test_persistence_rejects(change):
    rows=series();rows[1].update(change)
    with pytest.raises(ValueError):earnings.persistence(rows,comparable=True)

def test_document_default_denial(tmp_path):
    p=tmp_path/'absent.pdf'
    for fn in (lambda:analysis.extract_pdf(p),lambda:ocr.extract(p),lambda:tables.extract(p),lambda:evidence.review_packet(p,{}),lambda:docsearch.index_pdf(None,p,'https://example.org')):
        with pytest.raises(ValueError,match='disabled'):fn()
    for cmd in ['extract-pdf','ocr-pdf','extract-tables']:
        args=[cmd,str(p)]+(['--output',str(tmp_path/'out')] if cmd=='extract-tables' else [])
        with pytest.raises(SystemExit) as ex:cli.main(args)
        assert ex.value.code==2

def test_environment_minimized(monkeypatch):
    monkeypatch.setenv('OPENAI_API_KEY','test-secret');monkeypatch.setenv('PRIVATE_TOKEN','test-secret')
    assert 'OPENAI_API_KEY' not in process_guard.child_environment() and 'PRIVATE_TOKEN' not in process_guard.child_environment()

def test_network_guard_child():
    if sys.platform!='linux':pytest.skip('Linux-only kernel facility')
    code='''from nilefinreports.process_guard import deny_network\nimport socket,errno,sys\nif not deny_network():sys.exit(77)\nfor family in (socket.AF_INET,socket.AF_INET6,socket.AF_UNIX):\n try:socket.socket(family)\n except OSError as exc:assert exc.errno==errno.EPERM\n else:raise AssertionError("socket allowed")\nprint("socket denial enforced")'''
    env={**os.environ,'PYTHONPATH':str(Path(__file__).resolve().parents[1]/'src')}
    r=subprocess.run([sys.executable,'-c',code],capture_output=True,text=True,env=env,timeout=10)
    if r.returncode==77:pytest.skip('libseccomp not available')
    assert r.returncode==0,r.stderr
    assert 'socket denial enforced' in r.stdout

def test_hybrid_native_and_scan(tmp_path):
    pytest.importorskip('pypdfium2');pytest.importorskip('reportlab');pytest.importorskip('pypdf')
    try:ocr.executable()
    except ValueError:pytest.skip('Tesseract unavailable')
    from reportlab.pdfgen.canvas import Canvas
    from pypdf import PdfReader,PdfWriter
    p=tmp_path/'native.pdf';c=Canvas(str(p));c.drawString(80,750,'Total assets 1,250');c.save()
    w=PdfWriter();w.add_page(PdfReader(p).pages[0]);w.add_page(PdfReader(Path(__file__).parent/'fixtures/synthetic_scan.pdf').pages[0]);combined=tmp_path/'mixed.pdf';w.write(combined)
    r=ocr.extract(combined,2,'eng',250,trusted=True,hybrid=True)
    assert r['page_methods']==['native_text','ocr'];assert r['candidates'][0]['number_tokens']==['1,250'];assert r['candidates'][0]['native_occurrences'][0]['page_occurrences_pdf_points_bottom_left']
    assert all(x['status']=='candidate' for x in r['candidates'])

def test_archive_ratio_rejected(tmp_path):
    p=tmp_path/'bomb.zip'
    with zipfile.ZipFile(p,'w',compression=zipfile.ZIP_DEFLATED) as z:z.writestr('huge.txt','0'*5_000_000)
    # Lower threshold by mocking metadata to simulate a bomb without creating one.
    class Info:
        filename='big.txt';file_size=5_000_000;compress_size=100;flag_bits=0
    class Z:
        def infolist(self):return [Info()]
    with pytest.raises(ValueError,match='compression ratio'):bulk._check(Z())
    with zipfile.ZipFile(p) as z:bulk._check(z)

def test_cloud_fallback_disclosure(monkeypatch):
    def fail(*args):raise OSError('transport interrupted')
    monkeypatch.setattr(local_ai,'triage',fail)
    r=local_ai.dispatch({'candidates':[]},'openai','model',allow_cloud=True,allow_fallback=True)
    assert r['sent_to_cloud'] is None and r['cloud_disclosure_uncertain'] is True


def test_batch_rollback_after_flush(tmp_path):
    from nilefinreports.globaldb import FIELDS
    base=dict(entity_id='X',name='X',country='US',market='T',ticker='X',taxonomy='tax',concept='Assets',unit='USD',start='',end='2025-12-31',filed='2026-01-01',form='10-K',scope='consolidated',accession='a',value='1',source='https://example.org',locator='0',status='structured_candidate')
    with g.database(tmp_path/'g.db') as c:
        rows=[{**base,'locator':str(i)} for i in range(4100)]
        with pytest.raises(ValueError):g.ingest(c,rows+[{**base,'value':'NaN'}])
        assert g.summary(c)['facts']==0 and g.summary(c)['companies']==0
        assert g.ingest(c,rows)==4100
        assert g.ingest(c,rows)==0
        assert len(g.search(c,'X',limit=100))==100
        assert g.search(c,'missing')==[]


def test_dashboard_full_review_cycle(tmp_path):
    import threading
    from http.server import ThreadingHTTPServer
    from urllib.request import Request,urlopen
    from urllib.error import HTTPError
    from urllib.parse import urlencode
    from nilefinreports.dashboard import handler_factory
    server=ThreadingHTTPServer(('127.0.0.1',0),handler_factory(tmp_path/'db','secret',0));port=server.server_port
    server.RequestHandlerClass=handler_factory(tmp_path/'db','secret',port)
    t=threading.Thread(target=server.serve_forever,daemon=True);t.start();base=f'http://127.0.0.1:{port}'
    def post(action,fields):
        with urlopen(Request(base+'/'+action,data=urlencode({'csrf':'secret',**fields}).encode()),timeout=5) as r:return r.read().decode()
    def get(path):
        with urlopen(base+path,timeout=5) as r:return r.read().decode()
    try:
        post('company',dict(ticker='ABC',ar='شركة',en='Company'))
        f=dict(ticker='ABC',year=2025,kind='consolidated',url='https://example.org/report.pdf')
        post('report',dict(**f,source='IR'));post('review',dict(**f,status='reviewed',note='Manually checked example'))
        assert any(r['status']=='reviewed' for r in json.loads(get('/api/coverage?start=2025&end=2025')))
        assert 'Manually checked example' in get('/api/review-history')
        slot=dict(ticker='ABC',year=2025,kind='standalone');post('exclude',dict(**slot,reason='Documented example'))
        assert any(r['status']=='not_applicable' for r in json.loads(get('/api/coverage?start=2025&end=2025')))
        post('restore',slot);assert any(r['status']=='missing' for r in json.loads(get('/api/coverage?start=2025&end=2025')))
        assert 'dir="rtl"' in get('/?lang=ar') and 'dir="ltr"' in get('/?lang=en')
        assert '20.00%' in post('ratios',dict(revenue='100',net_income='20'))
        assert json.loads(get('/api/inventory'))==[]
        for path,code in [('/missing',404),('/?lang=bad',400),('/?start=1900&end=2025',400)]:
            with pytest.raises(HTTPError) as e:get(path)
            assert e.value.code==code
        with pytest.raises(HTTPError) as e:post('invalid',{})
        assert e.value.code==404
        with pytest.raises(HTTPError) as e:post('ratios',{'assets':'NaN'})
        assert e.value.code==400
    finally:server.shutdown();server.server_close();t.join(3)


def test_collector_transport_response_limits(monkeypatch):
    # Actual loopback HTTP and pinned socket, with only resolution substituted for test isolation.
    import socket,threading
    from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
    from urllib.error import HTTPError
    from nilefinreports import network
    class H(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def do_GET(self):
            if self.path=='/redirect': self.send_response(302);self.send_header('Location','/ok');self.end_headers();return
            if self.path=='/error': self.send_response(503);self.end_headers();return
            self.send_response(200)
            if self.path=='/encoded':self.send_header('Content-Encoding','gzip')
            self.end_headers();self.wfile.write(b'1234567890')
    srv=ThreadingHTTPServer(('127.0.0.1',0),H);port=srv.server_port;t=threading.Thread(target=srv.serve_forever,daemon=True);t.start()
    base=f'http://127.0.0.1:{port}';endpoints=socket.getaddrinfo('127.0.0.1',port,type=socket.SOCK_STREAM)
    try:
        monkeypatch.setattr(network,'resolve_public',lambda url:(url,endpoints))
        c=network.Collector();c.delay=0
        assert c._request(base+'/ok',10)[2]==b'1234567890'
        assert c._request(base+'/redirect',10)[0]==302
        with pytest.raises(ValueError,match='size'):c._request(base+'/ok',9)
        with pytest.raises(ValueError,match='encoding'):c._request(base+'/encoded',10)
        with pytest.raises(HTTPError) as e:c._request(base+'/error',10)
        assert e.value.code==503
    finally:srv.shutdown();srv.server_close();t.join(3)


def test_xbrl_duplicate_context(tmp_path):
    pytest.importorskip('defusedxml')
    p=tmp_path/'x.xml';p.write_text('<xbrl xmlns="http://www.xbrl.org/2003/instance"><context id="a"/><unit id="a"/></xbrl>')
    with pytest.raises(ValueError,match='Duplicate'):list(xbrl.read_instance(p,entity_id='X',name='X',source='https://example.org',accession='x'))
