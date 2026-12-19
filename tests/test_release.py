import hashlib
import io
import json
import threading
from decimal import Decimal
from email.message import Message
from http.server import ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.request import urlopen, Request
from urllib.parse import urlencode
import pytest
from nilefinreports import core, network, analysis
from nilefinreports.dashboard import handler_factory, render
from nilefinreports.cli import main

class FakeCollector:
    def __init__(self,data,kind): self.data=data; self.kind=kind
    def fetch(self,url,limit=2_000_000):
        h=Message(); h['Content-Type']=self.kind
        return url,h,self.data

def test_discover_web_candidates():
    fake=FakeCollector(b'<a href="x.PDF?y=1">Report</a><a href="detail">Annual report 2025</a><a href="javascript:alert(1)">Annual report</a><a href="ignore">Other</a>','text/html; charset=utf-8')
    result=network.discover('https://example.org/ir/',fake)
    assert [r['url'] for r in result]==['https://example.org/ir/detail','https://example.org/ir/x.PDF?y=1']
    assert not result[0]['direct_pdf_hint'] and result[1]['direct_pdf_hint']

def test_discover_wrong_type():
    with pytest.raises(ValueError): network.discover('https://example.org/',FakeCollector(b'foo','application/pdf'))

@pytest.mark.parametrize('url',['http://127.0.0.1','http://169.254.169.254/','http://[::1]/','http://10.0.0.1/','http://example.org:8080/'])
def test_private_block(url):
    with pytest.raises(ValueError): network.public_url(url)

def test_download(tmp_path):
    data=b'%PDF-1.7\nfixture'
    target=tmp_path/'file.pdf'
    result=network.download_pdf('https://example.org/a.pdf',target,FakeCollector(data,'application/pdf'))
    assert target.read_bytes()==data and result['sha256']==hashlib.sha256(data).hexdigest()
    with pytest.raises(ValueError): network.download_pdf('https://example.org/a.pdf',target,FakeCollector(data,'application/pdf'))

def test_download_reject_html(tmp_path):
    target=tmp_path/'file.pdf'
    with pytest.raises(ValueError): network.download_pdf('https://example.org/a.pdf',target,FakeCollector(b'<html>','text/html'))
    assert not target.exists()

def test_robots_disallow(monkeypatch):
    c=network.Collector(); monkeypatch.setattr(network,'public_url',lambda x:x)
    monkeypatch.setattr(c,'_request',lambda *a:(200,{},b'User-agent: *\nDisallow: /private\n'))
    assert not c.allowed('https://example.org/private/report.pdf') and c.allowed('https://example.org/public')

def test_redirect_check(monkeypatch):
    c=network.Collector(); monkeypatch.setattr(c,'allowed',lambda x:True)
    def check(u):
        if '127.0.0.1' in u: raise ValueError('blocked')
        return u
    monkeypatch.setattr(network,'public_url',check)
    monkeypatch.setattr(c,'_request',lambda *a:(302,{'Location':'http://127.0.0.1/'},b''))
    with pytest.raises(ValueError,match='blocked'): c.fetch('https://example.org/')

def test_candidate_lines():
    found=analysis.candidates(['Total assets 1,250 1,000\nTotal liabilities 750\nصافي الربح ١٢٠\nnot a match 10'])
    assert [r['field'] for r in found]==['assets','liabilities','net_income']
    assert found[2]['number_tokens']==['120'] and found[0]['page']==1
    assert all(r['status']=='candidate' for r in found)

def test_extract_blank_pdf(tmp_path):
    from pypdf import PdfWriter
    path=tmp_path/'blank.pdf'; w=PdfWriter(); w.add_blank_page(width=100,height=100); w.write(path)
    r=analysis.extract_pdf(path,trusted=True)
    assert r['total_pages']==1 and r['pages_without_text']==[1] and r['candidates']==[]

def test_extract_invalid_pdf(tmp_path):
    p=tmp_path/'bad.pdf'; p.write_text('bad')
    with pytest.raises(ValueError): analysis.extract_pdf(p,trusted=True)

def test_ratios():
    r=analysis.ratios({'assets':100,'prior_assets':60,'equity':40,'prior_equity':20,'liabilities':60,'net_income':8,'revenue':40,'current_assets':30,'current_liabilities':15,'operating_cash_flow':12})
    assert Decimal(r['return_on_average_assets'])==Decimal('.1') and r['current_ratio']=='2' and r['balance_sheet_difference']=='0'
    assert Decimal(r['net_margin'])==Decimal('.2') and Decimal(r['operating_cash_flow_to_net_income'])==Decimal('1.5')

def test_ratios_missing():
    r=analysis.ratios({'assets':100,'net_income':1,'revenue':0}); assert r['net_margin'] is None and r['return_on_average_assets'] is None

@pytest.mark.parametrize('bad',[{'assets':'NaN'},{'assets':'abc'},{'unknown':0}])
def test_ratios_bad(bad):
    with pytest.raises(ValueError): analysis.ratios(bad)

def test_dashboard_render(tmp_path):
    with core.database(tmp_path/'db') as con:
        core.add_company(con,'ABC','شركة','<script>alert(1)</script>'); result=render(con,'secret',2025,2025)
        assert '&lt;script&gt;' in result and '<script>' not in result and 'Expected slots' in result

def test_dashboard_http(tmp_path):
    # Bind ephemeral loopback port and substitute handler with its actual port.
    server=ThreadingHTTPServer(('127.0.0.1',0),handler_factory(tmp_path/'db','secret',0)); port=server.server_port
    server.RequestHandlerClass=handler_factory(tmp_path/'db','secret',port)
    worker=threading.Thread(target=server.serve_forever,daemon=True); worker.start()
    base=f'http://127.0.0.1:{port}'
    try:
        with urlopen(base,timeout=3) as response: assert b'NileFinReports' in response.read()
        with pytest.raises(HTTPError) as e: urlopen(Request(base+'/company',data=b'csrf=bad'),timeout=3)
        assert e.value.code==403
        with pytest.raises(HTTPError) as e: urlopen(Request(base,headers={'Host':'evil.example'}),timeout=3)
        assert e.value.code==403
        data=urlencode({'csrf':'secret','ticker':'ABC','ar':'شركة','en':'Company'}).encode()
        with urlopen(Request(base+'/company',data=data),timeout=3) as response: assert b'ABC' in response.read()
        with urlopen(base+'/api/coverage?start=2025&end=2025',timeout=3) as response: assert len(json.load(response))==2
        with urlopen(base+'/reports.csv',timeout=3) as response: assert b'ticker,year' in response.read()
    finally: server.shutdown(); server.server_close(); worker.join(3)

def test_cli_ratios(tmp_path,capsys):
    p=tmp_path/'ratios.json'; p.write_text('{"revenue":100,"net_income":20}')
    assert main(['ratios',str(p)])==0
    assert json.loads(capsys.readouterr().out)['net_margin']=='0.2'

def test_extract_text_pdf(tmp_path):
    from pypdf import PdfWriter
    from pypdf.generic import DictionaryObject, NameObject, DecodedStreamObject
    path=tmp_path/'text.pdf'; writer=PdfWriter(); page=writer.add_blank_page(width=400,height=300)
    font=DictionaryObject({NameObject('/Type'):NameObject('/Font'),NameObject('/Subtype'):NameObject('/Type1'),NameObject('/BaseFont'):NameObject('/Helvetica')})
    page[NameObject('/Resources')]=DictionaryObject({NameObject('/Font'):DictionaryObject({NameObject('/F1'):font})})
    content=DecodedStreamObject(); content.set_data(b'BT /F1 12 Tf 30 200 Td (Total assets 1,000 900) Tj ET')
    page[NameObject('/Contents')]=writer._add_object(content); writer.write(path)
    r=analysis.extract_pdf(path,trusted=True)
    assert r['candidates'][0]['field']=='assets' and r['candidates'][0]['number_tokens']==['1,000','900']
