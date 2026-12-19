"""Release audit regressions. No credentials or network required."""
import hashlib
import json
import threading
from http.server import ThreadingHTTPServer
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from pathlib import Path

import pytest
from nilefinreports import analytics, core, globaldb, recognition, workspace
from nilefinreports.dashboard import handler_factory
from nilefinreports.cli import main


@pytest.mark.parametrize('kind', ['duckdb','parquet'])
def test_analytical_snapshot_exact(tmp_path, kind):
    duckdb = pytest.importorskip('duckdb')
    db = Path(workspace.prepare(tmp_path/'demo', demo=True)['global'])
    before = hashlib.sha256(db.read_bytes()).hexdigest()
    dst = tmp_path/f"facts.{kind}"
    result = analytics.snapshot(db,dst,kind)
    assert result['rows']==176 and len(result['canonical_sha256'])==64
    with duckdb.connect(str(dst) if kind=='duckdb' else ':memory:', read_only=kind=='duckdb') as c:
        query = 'SELECT id,value,source,locator,status,filed FROM facts ORDER BY id' if kind=='duckdb' else 'SELECT id,value,source,locator,status,filed FROM read_parquet(?) ORDER BY id'
        actual = c.execute(query, [] if kind=='duckdb' else [str(dst)]).fetchall()
    with globaldb.database(db) as c:
        expected = [tuple(r) for r in c.execute('SELECT id,value,source,locator,status,filed FROM global_facts ORDER BY id')]
    assert actual==expected
    assert hashlib.sha256(db.read_bytes()).hexdigest()==before
    with pytest.raises(FileExistsError): analytics.snapshot(db,dst,kind)


def test_analytical_cli_empty_and_wrong_schema(tmp_path,capsys):
    pytest.importorskip('duckdb')
    paths = workspace.prepare(tmp_path/'empty')
    assert main(['--db',paths['global'],'global-analytics-export',str(tmp_path/'empty.parquet'),'--format','parquet'])==0
    assert json.loads(capsys.readouterr().out)['rows']==0
    with pytest.raises(ValueError,match='global fact'):analytics.snapshot(paths['registry'],tmp_path/'wrong.duckdb','duckdb')
    with pytest.raises(ValueError):analytics.snapshot(tmp_path/'missing',tmp_path/'bad','duckdb')
    with pytest.raises(ValueError):analytics.snapshot(paths['global'],tmp_path/'bad','csv')


def test_tsv_missing_config_plaintext_rejected(monkeypatch):
    from types import SimpleNamespace
    args=[]
    def run(command, **kwargs):
        args.extend(command)
        return SimpleNamespace(returncode=0,stdout=b'Total assets 1250\n')
    monkeypatch.setattr(recognition.subprocess,'run',run)
    with pytest.raises(ValueError,match='did not produce TSV'):
        recognition.read_tsv('tesseract','page.png','eng')
    assert 'tessedit_create_tsv=1' in args


def test_tsv_bad_row_rejected():
    with pytest.raises(ValueError,match='Malformed'):
        recognition.parse_tsv(b'5\t1\t2\n')


def test_arabic_workflow_preserves_language(tmp_path):
    paths=workspace.prepare(tmp_path/'demo')
    server=ThreadingHTTPServer(('127.0.0.1',0),handler_factory(paths['registry'],'test-token',0,paths['global'],paths['review']))
    port=server.server_port
    server.RequestHandlerClass=handler_factory(paths['registry'],'test-token',port,paths['global'],paths['review'])
    t=threading.Thread(target=server.serve_forever,daemon=True);t.start()
    base=f'http://127.0.0.1:{port}'
    try:
        with urlopen(base+'/?lang=ar',timeout=4) as r: page=r.read().decode()
        assert 'name="lang" value="ar"' in page and 'href="/cells?lang=ar"' in page
        request=Request(base+'/company',data=urlencode({'csrf':'test-token','lang':'ar','ticker':'AR','ar':'شركة','en':'Demo'}).encode())
        with urlopen(request,timeout=4) as r:
            assert r.url.endswith('/?lang=ar')
            assert 'dir="rtl"' in r.read().decode()
        request=Request(base+'/ratios',data=urlencode({'csrf':'test-token','lang':'ar','assets':'100','liabilities':'20','equity':'80'}).encode())
        with urlopen(request,timeout=4) as r: assert '/?lang=ar' in r.read().decode()
    finally:
        server.shutdown();server.server_close();t.join(3)

def test_geometry_grouping_preserves_columns_and_provenance():
    def word(token,x,wide):
        return {'token':token,'value':token,'bbox':[x,10,x+wide,30],'confidence':90}
    rows=[word('32',0,20),word('864',25,30),word('916',60,30),
          word('26',160,20),word('300',185,30),word('761',220,30)]
    joined=recognition.join_grouped_integers(rows)
    assert [r['token'] for r in joined]==['32864916','26300761']
    assert joined[0]['grouped_source_tokens']==['32','864','916']
    assert recognition.join_grouped_integers([word('16.695',0,50),word('800',55,30)])[0]['token']=='16.695'
    assert recognition.join_grouped_integers([word('12',0,20),word('345',100,30)])[0]['token']=='12'
