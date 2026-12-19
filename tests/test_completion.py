import csv,gzip,sqlite3,hashlib,json
from pathlib import Path
import pytest
from nilefinreports import globaldb as g,snapshot,retrieval
from nilefinreports.cli import main
ROOT=Path(__file__).resolve().parents[1]

def snapshot_rows():
    for year in range(2021,2026):
        for metric in snapshot.CORE:
            yield dict(cik='123',ticker='TEST',metric=metric,fiscal_year=str(year),fiscal_period='FY',start_date=f'{year}-01-01' if metric in ('revenue','net_income','ocf') else '',end_date=f'{year}-12-31',value='200' if metric=='assets' else '100',unit='USD',quality='reported',formula='')

def write_snapshot(p,rows):
    with gzip.open(p,'wt',encoding='utf-8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=snapshot.FIELDS);w.writeheader();w.writerows(rows)


def test_snapshot_separated_quality_and_cli(tmp_path,capsys):
    p=tmp_path/'snapshot.csv.gz'; db=tmp_path/'global.sqlite'
    rows=list(snapshot_rows());rows.append({**rows[0],'metric':'fcf','quality':'derived','formula':'ocf - capex'})
    write_snapshot(p,rows)
    assert main(['--db',str(db),'global-snapshot-import',str(p)])==0
    result=json.loads(capsys.readouterr().out);digest=result['digest'];assert result['inserted']==31 and result['point_in_time'] is False
    assert digest==hashlib.sha256(p.read_bytes()).hexdigest()
    with g.database(db) as c:
        assert g.summary(c)['facts']==0
        assert snapshot.import_snapshot(c,p)['inserted']==0
        assert retrieval.answer(c,'SEC:0000000123','assets','2025-12-31','2026-01-01')['status']=='not_found'
        assert g.search(c,as_of='2026-12-15')==[]
        q=snapshot.query(c,digest,'123'); assert q['point_in_time'] is False
        assert [r for r in q['facts'] if r['metric']=='fcf'][0]['formula']=='ocf - capex'
        assert snapshot.quality_report(c,digest)['complete_companies']==1
        assert snapshot.quality_report(c,digest,2020,2025)['complete_companies']==0
    assert main(['--db',str(db),'global-snapshot-search',digest,'123','--limit','2'])==0
    assert len(json.loads(capsys.readouterr().out)['facts'])==2
    assert main(['--db',str(db),'global-snapshot-quality',digest])==0
    assert json.loads(capsys.readouterr().out)['complete_companies']==1

@pytest.mark.parametrize('patch',[{'cik':'0'},{'metric':'evil!'}, {'fiscal_year':'9999'}, {'fiscal_period':'H1'}, {'end_date':'2025-2-1'}, {'start_date':'2026-01-01'}, {'end_date':'2027-01-01'}, {'quality':'derived'}, {'formula':'x'}, {'unit':''}, {'value':'NaN'}, {'ticker':'x'*2001}])
def test_snapshot_invalid_atomic(tmp_path,patch):
    p=tmp_path/'bad.gz';rows=list(snapshot_rows());rows[-1].update(patch);write_snapshot(p,rows)
    with g.database(tmp_path/'d') as c:
        with pytest.raises(ValueError):snapshot.import_snapshot(c,p)
        assert c.execute('select count(*) from descriptive_snapshot_facts').fetchone()[0]==0
        assert c.execute('select count(*) from descriptive_snapshot_imports').fetchone()[0]==0

@pytest.mark.parametrize('mode',['duplicate','empty','header','truncated','missing','badutf8'])
def test_snapshot_bad_stream(tmp_path,mode):
    p=tmp_path/'bad.gz';rows=list(snapshot_rows())
    if mode=='duplicate':write_snapshot(p,rows+[rows[-1]])
    elif mode=='empty':write_snapshot(p,[])
    elif mode=='header':p.write_bytes(gzip.compress(b'bad,header\n1,2\n'))
    elif mode=='truncated':write_snapshot(p,rows);p.write_bytes(p.read_bytes()[:-8])
    elif mode=='badutf8':p.write_bytes(gzip.compress(b'\xff'))
    with g.database(tmp_path/'d') as c:
        with pytest.raises(ValueError):snapshot.import_snapshot(c,p)
        snapshot.initialize(c);assert c.execute('select count(*) from descriptive_snapshot_facts').fetchone()[0]==0


def test_snapshot_conflicting_periods_not_complete(tmp_path):
    p=tmp_path/'s.gz';rows=list(snapshot_rows());rows[0]['end_date']='2021-12-30';write_snapshot(p,rows)
    with g.database(tmp_path/'d') as c:
        r=snapshot.import_snapshot(c,p);assert snapshot.quality_report(c,r['digest'])['complete_companies']==0
        with pytest.raises(ValueError):snapshot.query(c,'bad','123')
        with pytest.raises(ValueError):snapshot.quality_report(c,r['digest'],2025,2021)


def test_real_complete_reference_and_components(tmp_path):
    with g.database(tmp_path/'d') as c:
        for name,n in [('global_seed_dated.csv',90),('rc6_verified_additions.csv',26),('completion_additions.csv',60)]:
            assert g.ingest(c,g.csv_rows(ROOT/'examples'/name))==n
        for ticker in ('AMZN','GOOGL','MSFT','AAPL'):
            for year in range(2021,2026):
                rows={r['concept']:r for r in c.execute('SELECT f.* FROM global_facts f JOIN global_entities e USING(entity_id) WHERE e.ticker=? AND substr(end,1,4)=? AND scope=\'consolidated\' AND unit=\'USD\'',(ticker,str(year)))}
                assert all(k in rows for k in ('assets','equity','liabilities','revenue','net_income','operating_cash_flow'))
                value=lambda k:int(rows[k]['value'])
                assert value('assets')==value('liabilities')+value('equity')
                if ticker=='AMZN':
                    assert rows['liabilities']['status']=='derived_from_source'
                    assert value('liabilities')==sum(value(k) for k in ('current_liabilities','long_term_lease_liabilities','long_term_debt','other_long_term_liabilities'))
        assert retrieval.answer(c,'GOOGL','assets','2021-12-31','2023-02-02')['status']=='not_found'
        assert retrieval.answer(c,'GOOGL','assets','2021-12-31','2023-02-03')['evidence'][0]['value']=='359268000000'
        assert g.summary(c)['facts']==176


def test_cached_url_still_rejects_unsafe(tmp_path):
    row=next(g.csv_rows(ROOT/'examples/global_seed_dated.csv'))
    with g.database(tmp_path/'d') as c:
        with pytest.raises(ValueError):g.ingest(c,[row,row,{**row,'source':'https://user:password@example.org/'}])
        assert g.summary(c)['facts']==0
        assert g.ingest(c,[row,row])==1


def test_global_browser_readonly_and_temporal_filter(tmp_path):
    from nilefinreports.dashboard import handler_factory
    from http.server import ThreadingHTTPServer
    from urllib.request import urlopen,Request
    from urllib.error import HTTPError
    import threading
    db=tmp_path/'global.sqlite'
    with g.database(db) as c:
        assert g.ingest(c,g.csv_rows(ROOT/'examples/completion_additions.csv'))==60
    digest=hashlib.sha256(db.read_bytes()).hexdigest()
    egx=tmp_path/'egx.sqlite'
    srv=ThreadingHTTPServer(('127.0.0.1',0),handler_factory(egx,'test',0,db));port=srv.server_port
    srv.RequestHandlerClass=handler_factory(egx,'test',port,db)
    t=threading.Thread(target=srv.serve_forever,daemon=True);t.start(); base=f'http://127.0.0.1:{port}'
    try:
        with urlopen(base+'/?lang=ar') as r: assert '/global?lang=ar' in r.read().decode()
        with urlopen(base+'/global?lang=ar&entity=AMZN&concept=liabilities') as r:
            h=r.read().decode();assert 'dir="rtl"' in h and 'derived_from_source' in h and '2026-02-06' in h
        with urlopen(base+'/api/global?entity=AMZN&concept=assets&as_of=2023-02-02') as r:assert json.load(r)['facts']==[]
        with urlopen(base+'/api/global?entity=AMZN&concept=assets&as_of=2023-02-03') as r:assert len(json.load(r)['facts'])==2
        with pytest.raises(HTTPError) as exc:urlopen(base+'/global?lang=bad')
        assert exc.value.code==400
        with pytest.raises(HTTPError) as exc:urlopen(Request(base+'/global',headers={'Host':'evil.test'}))
        assert exc.value.code==403
    finally:srv.shutdown();srv.server_close();t.join(3)
    assert hashlib.sha256(db.read_bytes()).hexdigest()==digest


@pytest.mark.parametrize('inline',[False,True])
def test_sec_issuer_and_unit_namespace(tmp_path,inline):
    from nilefinreports import xbrl
    from nilefinreports.inline import read_inline
    context='<x:context id="c"><x:entity><x:identifier scheme="http://www.sec.gov/CIK">0000000123</x:identifier></x:entity><x:period><x:instant>2024-12-31</x:instant></x:period></x:context>'
    unit='<x:unit id="u"><x:measure xmlns:currency="http://www.xbrl.org/2003/iso4217">currency:USD</x:measure></x:unit>'
    ns='xmlns:x="http://www.xbrl.org/2003/instance" xmlns:g="http://example.org/gaap" xmlns:ix="http://www.xbrl.org/2013/inlineXBRL"'
    if inline:doc=f'<html {ns}><body>{context}{unit}<ix:nonFraction name="g:Assets" contextRef="c" unitRef="u">100</ix:nonFraction></body></html>';read=read_inline
    else:doc=f'<x:xbrl {ns}>{context}{unit}<g:Assets contextRef="c" unitRef="u">100</g:Assets></x:xbrl>';read=xbrl.read_instance
    p=tmp_path/'x.xml';p.write_text(doc)
    kw=dict(entity_id='SEC:0000000123',name='Test company',source='https://example.org',accession='test')
    row=list(read(p,**kw))[0];assert row['unit']=='USD' and row['value']=='100'
    with pytest.raises(ValueError,match='issuer mismatch'):list(read(p,**{**kw,'entity_id':'SEC:0000000124'}))
    p.write_text(doc.replace('http://www.sec.gov/CIK','urn:other'))
    with pytest.raises(ValueError,match='issuer mismatch'):list(read(p,**kw))


@pytest.mark.skipif(__import__('sys').platform!='linux',reason='Linux descriptor-relative path policy')
def test_parent_symlink_rejected(tmp_path):
    from nilefinreports.secure_pdf import extract
    p=tmp_path/'actual';p.mkdir();(p/'a.pdf').write_bytes(b'%PDF-1.7')
    link=tmp_path/'link';link.symlink_to(p,target_is_directory=True)
    with pytest.raises(OSError):extract(link/'a.pdf')
    with pytest.raises(ValueError,match='parent traversal'):extract(p/'..'/'actual'/'a.pdf')

@pytest.mark.parametrize('change',[{'restricted_worker':False},{'sha256':'bad'},{'pages_processed':2},{'page_texts':['x','y']},{'page_methods':['malicious']},{'candidates':[{}]}])
def test_bad_worker_response(change):
    from nilefinreports.secure_pdf import validate_response
    r={'restricted_worker':True,'sha256':'a'*64,'total_pages':1,'pages_processed':1,'page_texts':['Total assets 100'],'page_methods':['native_text'],'candidates':[{'status':'candidate','sha256':'a'*64,'page':1,'field':'assets','number_tokens':['100']}]}
    assert validate_response(r,'a'*64,1)==r
    with pytest.raises(ValueError):validate_response({**r,**change},'a'*64,1)
