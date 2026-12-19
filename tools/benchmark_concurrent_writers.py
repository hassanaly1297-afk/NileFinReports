"""Controlled concurrent SQLite writer check on a fresh synthetic database only."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sqlite3
import time
from threading import Barrier
from nilefinreports import globaldb as g
def records(start, stop):
    for i in range(start, stop):
        e = i % 1000
        yield dict(entity_id=f'TEST:{e}',name=f'Synthetic {e}',country='XX',market='TEST',ticker=f'T{e}',taxonomy='test-only',concept=f'field{i//1000}',unit='USD',start='',end='2025-12-31',filed='2026-01-01',form='TEST',scope='unknown',accession='synthetic',value=str(i),source='https://example.org/synthetic',locator=f'row:{i}',status='structured_candidate')


def run(path, writers=4, per_writer=10000):
    path = Path(path)
    if path.exists():
        raise FileExistsError('Use a new synthetic database')
    if not 2 <= writers <= 8 or not 1 <= per_writer <= 250000:
        raise ValueError('Invalid benchmark size')
    with g.database(path) as c:
        journal = c.execute('PRAGMA journal_mode=WAL').fetchone()[0]
    def phase():
        barrier = Barrier(writers, timeout=30)
        def worker(i):
            with g.database(path) as c:
                c.execute('PRAGMA busy_timeout=120000')
                barrier.wait()
                start = time.perf_counter()
                c.execute('BEGIN IMMEDIATE')
                waited = time.perf_counter() - start
                added = g.ingest(c, records(i * per_writer, (i + 1) * per_writer))
                c.commit()
                return {'writer': i, 'added': added, 'lock_wait_seconds': waited, 'elapsed_seconds': time.perf_counter() - start}
        with ThreadPoolExecutor(max_workers=writers) as pool:
            return list(pool.map(worker, range(writers)))
    start = time.perf_counter(); initial = phase(); elapsed = time.perf_counter() - start
    retry = phase()
    with sqlite3.connect(path.resolve().as_uri()+'?mode=ro', uri=True) as c:
        count, distinct = c.execute('SELECT count(*),count(DISTINCT locator) FROM global_facts').fetchone()
        integrity = c.execute('PRAGMA integrity_check').fetchone()[0]
        fk = len(c.execute('PRAGMA foreign_key_check').fetchall())
    passed = count == distinct == writers * per_writer and sum(x['added'] for x in initial) == count and all(x['added'] == 0 for x in retry) and integrity == 'ok' and fk == 0
    return {'pass':passed,'synthetic_only':True,'writers':writers,'per_writer':per_writer,'records':count,'distinct_locators':distinct,'insert_wall_seconds':elapsed,'journal':journal,'integrity':integrity,'foreign_key_errors':fk,'initial':initial,'retry':retry,'scope':'Concurrent connections with SQLite serialized write transactions, not parallel writes or PostgreSQL parity.'}


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__); p.add_argument('path',type=Path); p.add_argument('--writers',type=int,default=4);p.add_argument('--per-writer',type=int,default=10000); a=p.parse_args()
    r=run(a.path,a.writers,a.per_writer); print(json.dumps(r,indent=2)); raise SystemExit(0 if r['pass'] else 1)
