import csv, io, sqlite3, threading
from pathlib import Path
from urllib.request import urlopen
from urllib.error import HTTPError
from http.server import ThreadingHTTPServer
import pytest
from nilefinreports import globaldb as g
from nilefinreports.dashboard import handler_factory, global_csv
ROOT=Path(__file__).resolve().parents[1]

@pytest.mark.parametrize('date',['20250101','2025-W01-1','2025-02-30'])
def test_noncanonical_asof(tmp_path,date):
    with g.database(tmp_path/'d') as c:
        with pytest.raises(ValueError): g.search(c,as_of=date)

@pytest.mark.parametrize('limit',[True,False,1.5,0,10001])
def test_invalid_limits(tmp_path,limit):
    with g.database(tmp_path/'d') as c:
        with pytest.raises(ValueError): g.search(c,limit=limit)

def test_global_export_formula_and_numeric():
    row=next(g.csv_rows(ROOT/'examples/global_seed.csv'))
    row.update(name='\t=1+1',ticker='@SUM(1)',value='-123.45')
    r=next(csv.DictReader(io.StringIO(global_csv([row]).lstrip('\ufeff'))))
    assert r['name']=="'\t=1+1" and r['ticker']=="'@SUM(1)" and r['value']=='-123.45'
    row['value']='=1+1'
    assert next(csv.DictReader(io.StringIO(global_csv([row]).lstrip('\ufeff'))))['value']=="'=1+1"

def test_global_filtered_download(tmp_path):
    db=tmp_path/'global.sqlite'
    with g.database(db) as c: g.ingest(c,g.csv_rows(ROOT/'examples/global_seed_dated.csv'))
    srv=ThreadingHTTPServer(('127.0.0.1',0),handler_factory(tmp_path/'local.sqlite','test',0,db))
    port=srv.server_port; srv.RequestHandlerClass=handler_factory(tmp_path/'local.sqlite','test',port,db)
    thread=threading.Thread(target=srv.serve_forever,daemon=True);thread.start()
    base=f'http://127.0.0.1:{port}'
    try:
        with urlopen(base+'/global?lang=ar&entity=AAPL&concept=revenue') as resp:
            h=resp.read().decode(); assert 'global.csv?' in h and 'dir="rtl"' in h and 'rel="noopener noreferrer"' in h
        with urlopen(base+'/global.csv?entity=AAPL&concept=revenue&as_of=2026-01-01') as resp:
            assert resp.headers['Content-Disposition']=='attachment; filename="global-facts.csv"'
            rows=list(csv.DictReader(io.StringIO(resp.read().decode('utf-8-sig'))))
            assert rows and all(r['ticker']=='AAPL' and r['concept']=='revenue' and r['filed']<='2026-01-01' for r in rows)
        with urlopen(base+'/global.csv?entity=AAPL&as_of=1900-01-01') as resp:
            assert not list(csv.DictReader(io.StringIO(resp.read().decode('utf-8-sig'))))
        with pytest.raises(HTTPError) as exc:urlopen(base+'/global.csv?as_of=20250101')
        assert exc.value.code==400
    finally: srv.shutdown();srv.server_close();thread.join(3)
