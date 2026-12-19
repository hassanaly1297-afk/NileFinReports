import json,tempfile,time,platform,sqlite3
from pathlib import Path
from nilefinreports import globaldb as g

def records(n):
    for i in range(n):
        entity=i%1000
        yield dict(entity_id=f'TEST:{entity}',name=f'Synthetic {entity}',country='XX',market='TEST',ticker=f'T{entity}',taxonomy='test-only',concept=f'field{i//1000}',unit='USD',start='',end='2025-12-31',filed='2026-01-01',form='TEST',scope='unknown',accession='synthetic',value=str(i),source='https://example.org/synthetic',locator=f'row:{i}',status='structured_candidate')

def run(n=100000):
    with tempfile.TemporaryDirectory() as t:
        p=Path(t)/'synthetic.sqlite';start=time.perf_counter()
        with g.database(p) as c:
            inserted=g.ingest(c,records(n)); elapsed=time.perf_counter()-start
            s=time.perf_counter();queries=[len(g.search(c,f'T{i}',limit=100)) for i in range(1000)];search_seconds=time.perf_counter()-s
            counts=g.summary(c); integrity=c.execute('PRAGMA integrity_check').fetchone()[0]
        return {'synthetic_only':True,'records':inserted,'companies':counts['companies'],'insert_seconds':elapsed,'queries':len(queries),'query_seconds':search_seconds,'matches':sum(queries),'database_bytes':p.stat().st_size,'integrity':integrity,'platform':platform.platform(),'sqlite_version':sqlite3.sqlite_version,'concurrency':'single-process sequential; not a distributed load test'}
if __name__=='__main__': print(json.dumps(run(),indent=2))
