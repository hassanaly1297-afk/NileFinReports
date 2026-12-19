import json, sqlite3
from pathlib import Path
from decimal import Decimal
import pytest
from nilefinreports import globaldb as g, connectors, xbrl, advanced, cli, recognition

BASE=dict(entity_id='SEC:0000000001',name='Test & Co',country='US',market='NYSE',ticker='TEST',taxonomy='us-gaap',concept='Assets',unit='USD',start='',end='2024-12-31',filed='2025-02-01',form='10-K',scope='unknown',accession='0000000001-25-000001',value='100.125',source='https://www.sec.gov/test',locator='facts/0',status='structured_candidate')

def row(**kw): return {**BASE,**kw}

def test_database_dedup_restatement_asof(tmp_path):
    with g.database(tmp_path/'g.sqlite') as c:
        assert g.ingest(c,[row(),row()])==1
        assert g.ingest(c,[row(filed='2025-03-01',value='99',accession='0000000001-25-000002')])==1
        assert g.summary(c)=={'companies':1,'facts':2,'periods':1,'candidate_facts':2}
        assert g.search(c,'TEST','Assets','2025-02-02')[0]['value']=='100.125'
        assert len(g.search(c,"' OR 1=1 --"))==0
        assert len(g.search(c,'US'))==2
        assert c.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
        assert g.search(c,as_of='2024-12-31')==[]

def test_atomic_rollback(tmp_path):
    with g.database(tmp_path/'g.sqlite') as c:
        with pytest.raises(ValueError):g.ingest(c,[row(),row(country='GB')])
        assert g.summary(c)['facts']==0
        assert g.summary(c)['companies']==0
        assert g.ingest(c,[row(country='',ticker='')])==1
        assert g.ingest(c,[row(value='42')])==1
        assert g.search(c,'TEST')[0]['country']=='US'

@pytest.mark.parametrize('kwargs',[{'value':'NaN'},{'value':'1e101'},{'value':'blah'},{'unit':''},{'start':'2025-01-01'},{'filed':'2024-01-01'},{'end':'20241231'},{'source':'javascript:alert(1)'},{'scope':'both'},{'status':'verified'},{'name':'x'*2001},{'name':'x\x00'}])
def test_bad_fact(kwargs):
    with pytest.raises(ValueError):g.validate(row(**kwargs))

def test_export_and_html(tmp_path):
    with g.database(tmp_path/'g.sqlite') as c:
        g.ingest(c,[row(name='<script>alert(1)</script>',locator='=1+1')])
        html=g.render(c,'ar');assert 'dir="rtl"' in html and '<script>alert' not in html
        with pytest.raises(ValueError):g.render(c,'xx')
        with pytest.raises(ValueError):g.search(c,limit=0)
        p=tmp_path/'facts.csv';g.export(c,p)
        assert list(g.csv_rows(p))[0]['locator']=="'=1+1"
        with pytest.raises(FileExistsError):g.export(c,p)
        with pytest.raises(ValueError):g.validate({})
    p.write_text('a,b\n1,2\n');
    with pytest.raises(ValueError):list(g.csv_rows(p))

def sec_payload():
    return {'cik':1,'entityName':'Test','facts':{'us-gaap':{'Assets':{'units':{'USD':[{'val':100,'end':'2024-12-31','filed':'2025-02-01','accn':'0000000001-25-000001','form':'10-K'},{'val':500,'form':'8-K'}]}}}}}

def test_sec_local(tmp_path):
    p=tmp_path/'sec.json';p.write_text(json.dumps(sec_payload())); rows=list(connectors.load_sec(p,ticker='TEST'))
    assert len(rows)==1 and rows[0]['scope']=='unknown' and rows[0]['locator']=='companyfacts/us-gaap/Assets/USD/0'
    assert g.validate(rows[0])['value']=='100'
    for bad in ({},{'cik':1,'entityName':'Test'}):
        with pytest.raises(ValueError):list(connectors.companyfacts(bad))
    bad=sec_payload();bad['facts']['us-gaap']['Assets']['units']['USD'][0]['accn']='bad'
    with pytest.raises(ValueError):list(connectors.companyfacts(bad))

def test_sec_fetch_policy(monkeypatch):
    with pytest.raises(ValueError):connectors.SECConnector('bad')
    c=connectors.SECConnector('research@example.org')
    with pytest.raises(ValueError):c.fetch('https://example.org/file')
    monkeypatch.setattr(c,'allowed',lambda _:False)
    with pytest.raises(ValueError):c.get(1)
    monkeypatch.setattr(c,'allowed',lambda _:True)
    monkeypatch.setattr(c,'_request',lambda *a:(302,{},b''))
    with pytest.raises(ValueError):c.get(1)
    monkeypatch.setattr(c,'_request',lambda *a:(200,{},json.dumps(sec_payload()).encode()))
    assert c.get(1)['cik']==1
    with pytest.raises(ValueError):c.get(2)
    with pytest.raises(ValueError):c.get('a')

XBRL='''<xbrl xmlns="http://www.xbrl.org/2003/instance" xmlns:g="http://example.org/gaap" xmlns:iso4217="http://www.xbrl.org/2003/iso4217"><context id="c"><entity><identifier scheme="urn:entity">A</identifier></entity><period><instant>2024-12-31</instant></period></context><unit id="u"><measure>iso4217:USD</measure></unit><g:Assets contextRef="c" unitRef="u" id="f">100.01</g:Assets><g:Missing contextRef="no" unitRef="u">5</g:Missing></xbrl>'''

def test_xbrl(tmp_path):
    pytest.importorskip('defusedxml')
    p=tmp_path/'x.xml';p.write_text(XBRL)
    kw=dict(entity_id='X:A',name='A',source='https://example.org/x.xml',accession='a')
    rows=list(xbrl.read_instance(p,**kw)); assert len(rows)==1 and rows[0]['value']=='100.01' and 'context:c' in rows[0]['locator']
    assert g.validate(rows[0])['end']=='2024-12-31'
    p.write_text('<!DOCTYPE x [<!ENTITY e SYSTEM "file:///etc/passwd">]><x>&e;</x>')
    with pytest.raises(ValueError):list(xbrl.read_instance(p,**kw))
    p.write_text('<html/>')
    with pytest.raises(ValueError):list(xbrl.read_instance(p,**kw))
    with pytest.raises(ValueError):list(xbrl.read_instance(p,**{**kw,'name':''}))

def test_metrics():
    v={'assets':100,'prior_assets':100,'liabilities':50,'current_assets':30,'current_liabilities':10,'retained_earnings':20,'ebit':10,'market_equity':50,'revenue':100,'prior_revenue':80,'net_income':10,'operating_cash_flow':12}
    p=dict(annual_comparable=True,public_manufacturing=True,values=v)
    r=advanced.metrics(p);assert Decimal(r['altman_z_public_manufacturing'])==Decimal('2.45'); assert Decimal(r['revenue_growth'])==Decimal('.25');assert Decimal(r['total_accruals_to_average_assets'])==Decimal('-.02');assert r['piotroski_f_score'] is None
    assert advanced.metrics({**p,'public_manufacturing':False})['altman_z_public_manufacturing'] is None
    assert advanced.metrics({**p,'values':{}})['net_margin'] is None
    with pytest.raises(ValueError):advanced.metrics({**p,'annual_comparable':False})
    with pytest.raises(ValueError):advanced.metrics({**p,'values':{'unknown':1}})

def test_cli_global(tmp_path,capsys):
    db=tmp_path/'g.sqlite'; base=['--db',str(db)]
    f=Path(__file__).resolve().parents[1]/'examples/global_seed.csv'
    assert cli.main(base+['global-import',str(f),'--format','csv'])==0
    assert cli.main(base+['global-summary'])==0
    assert cli.main(base+['global-search','--entity','AAPL'])==0
    assert cli.main(base+['global-html',str(tmp_path/'out.html'),'--lang','ar'])==0
    assert cli.main(base+['global-export',str(tmp_path/'out.csv')])==0
    assert 'AAPL' in capsys.readouterr().out

def test_ocr_adjacent_minus():
    words=[dict(text='−',bbox=[0,0,7,10],confidence=80),dict(text='٩٢٠٫٢٥',bbox=[8,0,35,10],confidence=90)]
    assert recognition.numeric_words(words)[0]['value']=='-920.25'
    words[1]['bbox']=[100,0,125,10]
    assert recognition.numeric_words(words)[0]['value']=='920.25'

def test_evidence_retrieval(tmp_path):
    from nilefinreports.retrieval import answer
    with g.database(tmp_path/'g.sqlite') as c:
        assert answer(c,'TEST','assets','2024-12-31')['status']=='not_found'
        g.ingest(c,[row()]); result=answer(c,'TEST','assets','2024-12-31')
        assert result['status']=='evidence_found_review_required' and result['evidence'][0]['value']=='100.125'
        g.ingest(c,[row(value='99',filed='2025-03-01')]); assert answer(c,'TEST','assets','2024-12-31')['status']=='multiple_contexts_or_conflicts'
        assert answer(c,'TEST','assets','2024-12-31','2025-02-15')['status']=='evidence_found_review_required'
        with pytest.raises(ValueError):answer(c,'TEST','malicious prompt','2024-12-31')
