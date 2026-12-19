"""Resumable synthetic performance test. Never use a real database path."""
import argparse, json, time, sqlite3, platform, resource
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from nilefinreports import globaldb as g

TARGET=1_000_000

def records(start,stop):
    for i in range(start,stop):
        e=i%1000
        yield dict(entity_id=f'TEST:{e}',name=f'Synthetic {e}',country='XX',market='TEST',ticker=f'T{e}',taxonomy='test-only',concept=f'field{i//1000}',unit='USD',start='',end='2025-12-31',filed='2026-01-01',form='TEST',scope='unknown',accession='synthetic',value=str(i),source='https://example.org/synthetic',locator=f'row:{i}',status='structured_candidate')

def stage(path,size=100000):
    with g.database(path) as c:
        c.execute('PRAGMA journal_mode=WAL')
        c.execute('CREATE TABLE IF NOT EXISTS synthetic_checkpoint(step INTEGER PRIMARY KEY, stop INTEGER NOT NULL, seconds REAL NOT NULL, rss INTEGER NOT NULL)')
        start=c.execute('SELECT COALESCE(MAX(stop),0) FROM synthetic_checkpoint').fetchone()[0]
        count=c.execute('SELECT count(*) FROM global_facts').fetchone()[0]
        if start!=count or c.execute("SELECT count(*) FROM global_entities WHERE country<>'XX' OR market<>'TEST'").fetchone()[0]: raise ValueError('Not a clean synthetic checkpoint database')
        if start>=TARGET: return {'complete':True,'count':count}
        stop=min(TARGET,start+size); t=time.perf_counter()
        # One transaction covers both facts and checkpoint; recover from interruption without double counting.
        c.execute('BEGIN IMMEDIATE')
        added=g.ingest(c,records(start,stop))
        if added!=stop-start: raise RuntimeError('Unexpected record count')
        c.execute('INSERT INTO synthetic_checkpoint VALUES (?,?,?,?)',(start,stop,time.perf_counter()-t,resource.getrusage(resource.RUSAGE_SELF).ru_maxrss))
        c.commit(); elapsed=time.perf_counter()-t
        # Record actual elapsed including commit; durable checkpoint remains valid if interrupted here.
        c.execute('UPDATE synthetic_checkpoint SET seconds=? WHERE step=?',(elapsed,start));c.commit()
        return {'start':start,'stop':stop,'seconds':elapsed,'added':added}

def finish(path):
    with g.database(path) as c:
        steps=[dict(r) for r in c.execute('SELECT * FROM synthetic_checkpoint ORDER BY step')]
        counts=g.summary(c)
        if counts['facts']!=TARGET or counts['companies']!=1000 or not steps or steps[-1]['stop']!=TARGET: raise ValueError('Not complete')
        integrity=c.execute('PRAGMA integrity_check').fetchone()[0]; fk=len(c.execute('PRAGMA foreign_key_check').fetchall())
        distinct=c.execute('SELECT count(DISTINCT locator) FROM global_facts').fetchone()[0]
        if integrity!='ok' or fk or distinct!=TARGET: raise ValueError('Integrity failed')
    def query(worker):
        with sqlite3.connect(f'{path.resolve().as_uri()}?mode=ro',uri=True) as c:
            c.row_factory=sqlite3.Row
            return sum(len(g.search(c,f'T{i}',limit=100)) for i in range(worker,1000,4))
    t=time.perf_counter()
    with ThreadPoolExecutor(max_workers=4) as pool: matches=sum(pool.map(query,range(4)))
    elapsed=time.perf_counter()-t
    seconds=sum(s['seconds'] for s in steps)
    return dict(synthetic_only=True,records=counts['facts'],companies=counts['companies'],distinct_locators=distinct,insert_seconds=seconds,records_per_second=TARGET/seconds,steps=steps,queries=1000,concurrent_readers=4,query_seconds=elapsed,matches=matches,db_bytes=path.stat().st_size,integrity=integrity,foreign_key_errors=fk,peak_rss_kib=max(s['rss'] for s in steps),platform=platform.platform(),sqlite=sqlite3.sqlite_version)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('path',type=Path);p.add_argument('--batch',type=int,default=100000);p.add_argument('--finish',action='store_true');a=p.parse_args()
    if not 1<=a.batch<=200000: p.error('batch must be 1–200000')
    print(json.dumps(finish(a.path) if a.finish else stage(a.path,a.batch),indent=2))
