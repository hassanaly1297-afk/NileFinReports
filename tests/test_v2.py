import csv,json,sqlite3,shutil
from pathlib import Path
from decimal import Decimal
from urllib.error import HTTPError
import pytest
from nilefinreports import core,registry,local_ai,analysis,finance,exports,tables,recognition
from nilefinreports.dashboard import render
from nilefinreports.cli import main

@pytest.mark.parametrize('raw,expected',[('١٢٣٬٤٥٦٫٧٥','123456.75'),('۱۲۳٬۴۵۶٫۷۵','123456.75'),('(۱٬۰۰۰)','-1000'),('−٢٥','-25'),('1,200.20','1200.20'),('0','0')])
def test_decimal(raw,expected): assert recognition.decimal_token(raw)==expected

@pytest.mark.parametrize('raw',['1,2','1 2','NaN','2025/12/31','1e3','12.3.4','--1'])
def test_ambiguous(raw):
    with pytest.raises(ValueError): recognition.decimal_token(raw)

@pytest.fixture
def db(tmp_path):
    with core.database(tmp_path/'data.sqlite') as c:
        core.add_company(c,'ABC','اسم','Company'); core.add_report(c,'ABC',2025,'standalone','https://example.com/a.pdf','source'); yield c

@pytest.fixture
def extraction(): return {'candidates':analysis.candidates(['Total assets 100 50\nNet profit 25'])}

def test_local_ai(extraction):
    def transport(payload):
        assert payload['stream'] is False and 'Total assets' not in payload['messages'][1]['content']
        return {'message':{'content':json.dumps({'items':[{'id':1,'priority':'review_first'},{'id':0,'priority':'review_later'}]})}}
    r=local_ai.local_triage(extraction,'qwen2.5:7b',transport)
    assert not r['sent_to_cloud'] and r['suggestions'][0]['tokens']==['25']

@pytest.mark.parametrize('items',[[{'id':0,'priority':'review_first'}],[{'id':0,'priority':'review_first'}]*2,[{'id':0,'priority':'review_first','value':9},{'id':1,'priority':'review_later'}],[{'id':True,'priority':'review_first'},{'id':0,'priority':'review_later'}]])
def test_local_reject(extraction,items):
    with pytest.raises(ValueError): local_ai.local_triage(extraction,'local',lambda p:{'message':{'content':json.dumps({'items':items})}})

def test_rules(extraction):
    r=local_ai.dispatch(extraction,'rules'); assert r['suggestions'][0]['priority']=='review_first'

def test_fallback(extraction,monkeypatch):
    def fail(*a): raise OSError('not connected')
    monkeypatch.setattr(local_ai,'ollama_request',fail)
    with pytest.raises(OSError): local_ai.dispatch(extraction,'ollama','model')
    assert local_ai.dispatch(extraction,'ollama','model',allow_fallback=True)['fallback_from']=='ollama'
    with pytest.raises(ValueError): local_ai.dispatch(extraction,'openai','model',allow_fallback=True)

def test_inventory(tmp_path):
    p=tmp_path/'import.csv'
    with p.open('w',encoding='utf-8',newline='') as f:
        w=csv.writer(f);w.writerow(registry.R22_FIELDS);w.writerow(['AAA','اسم','Name',2025,'المستقلة','مطابق سابقًا','https://example.org/a.pdf#page=2','historic evidence','https://example.org'])
    with core.database(tmp_path/'db') as c:
        assert registry.import_r22(c,p)=={'مطابق سابقًا':1}
        row=registry.inventory_rows(c)[0]; assert row['primary_url'].endswith('#page=2')
        assert c.execute('select status from reports').fetchone()[0]=='candidate'
        with pytest.raises(ValueError): registry.import_r22(c,p)

@pytest.mark.parametrize('status,expected',[(404,'unavailable'),(403,'access_error'),(200,'pdf_header'),(201,'not_pdf')])
def test_observations(db,status,expected):
    class Collector:
        def fetch(self,url,limit):
            if status in (403,404): raise HTTPError(url,status,'error',{},None)
            return url,{},b'%PDF-1.7' if status==200 else b'html'
    r=registry.check_report(db,'ABC',2025,'standalone','https://example.com/a.pdf',Collector())
    assert r['state']==expected and not r['verified_identity']
    assert db.execute('select status from reports').fetchone()[0]=='candidate'

@pytest.mark.parametrize('fmt',['csv','json','xlsx','pdf'])
def test_export(db,tmp_path,fmt):
    path=tmp_path/('export.'+fmt);assert exports.export(db,path,fmt,2025,2025)==2
    assert path.stat().st_size>20
    with pytest.raises(ValueError): exports.export(db,path,fmt,2025,2025)
    if fmt=='xlsx':
        from openpyxl import load_workbook
        assert load_workbook(path).active.max_row==3
    if fmt=='pdf':
        from pypdf import PdfReader
        assert 'ABC' in PdfReader(path).pages[0].extract_text()

def test_formula_and_xss(db):
    assert exports.safe_cell(' =cmd')=="' =cmd"
    db.execute("update reports set url='javascript:alert(1)'")
    html=render(db,'token',2025,2025,lang='ar');assert 'dir="rtl"' in html and 'href="javascript:' not in html

def test_pagination(db):
    for i in range(120): core.add_company(db,f'T{i}','اسم','Company')
    html=render(db,'token',2025,2025,page_number=2); assert 'Page 2 / 3' in html
    with pytest.raises(ValueError): render(db,'token',2025,2025,lang='xx')

def test_table_coordinates(tmp_path):
    from nilefinreports.pdfwriter import Canvas
    p=tmp_path/'table.pdf'; c=Canvas(str(p));c.drawString(50,700,'Total assets 1250');c.save()
    r=tables.extract(p,trusted=True);assert r['pages'][0]['words'][0]['text']=='Total' and len(r['pages'][0]['words'][0]['bbox'])==4
    assert r['status']=='candidate'

def test_accounting_reference():
    # Reference figures from Juhayna consolidated 2025 p.6, official PDF.
    r=analysis.ratios({'revenue':'29984446222','gross_profit':'6880884167','net_income':'1910094835'})
    assert Decimal(r['gross_margin'])==Decimal(6880884167)/Decimal(29984446222)
    assert Decimal(r['net_margin'])==Decimal(1910094835)/Decimal(29984446222)
    r=analysis.ratios({'opening_cash':'10','closing_cash':'20','operating_cash_flow':'30','investing_cash_flow':'-12','financing_cash_flow':'-8'})
    assert r['cash_flow_difference']=='0'
    assert not analysis.candidates(['Net profit before income tax 100'])

def test_compare():
    packet={'ticker':'ABC','year':2024,'statement_type':'standalone','currency':'EGP','unit':'thousands','status':'manual_transcription','figures':{'revenue':{'value':'10'}}}
    out=finance.compare([packet,{**packet,'year':2025,'unit':'millions'}]); assert out['comparisons'][1]['values_in_units']['revenue']=='10000000'
    with pytest.raises(ValueError):finance.compare([packet,packet])
    with pytest.raises(ValueError):finance.compare([packet,{**packet,'year':2025,'currency':'USD'}])

def test_restore(tmp_path):
    db=tmp_path/'original';backup=tmp_path/'backup'
    with core.database(db) as c:core.add_company(c,'ABC','اسم','Company')
    with core.database(db) as c:core.backup_database(c,backup)
    db.unlink();shutil.copy(backup,db)
    with core.database(db) as c:assert c.execute('pragma integrity_check').fetchone()[0]=='ok' and c.execute('select count(*) from companies').fetchone()[0]==1
