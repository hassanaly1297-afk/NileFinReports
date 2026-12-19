"""Local synthetic stress test; separate from the real financial databases."""
import json,time,tempfile,resource,sqlite3,platform
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from nilefinreports import globaldb as g
from benchmark_global import records

def run(n):
    with tempfile.TemporaryDirectory(prefix='nfr-load-') as td:
        p=Path(td)/'test.sqlite';t=time.perf_counter()
        with g.database(p) as c:
            c.execute('PRAGMA journal_mode=WAL')
            added=g.ingest(c,records(n));counts=g.summary(c)
        insert=time.perf_counter()-t
        t=time.perf_counter()
        def query(worker):
            with sqlite3.connect(f'{p.as_uri()}?mode=ro',uri=True) as c:
                c.row_factory=sqlite3.Row
                return sum(len(g.search(c,f'T{i}',limit=100)) for i in range(worker,1000,4))
        with ThreadPoolExecutor(max_workers=4) as pool: matches=sum(pool.map(query,range(4)))
        elapsed=time.perf_counter()-t
        with sqlite3.connect(p) as c:
            integrity=c.execute('PRAGMA integrity_check').fetchone()[0]
            fk=len(c.execute('PRAGMA foreign_key_check').fetchall())
        return dict(synthetic_only=True,records=added,companies=counts['companies'],insert_seconds=round(insert,3),queries=1000,concurrent_readers=4,query_seconds=round(elapsed,3),matches=matches,db_bytes=p.stat().st_size,integrity=integrity,foreign_key_errors=fk,peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,platform=platform.platform(),sqlite=sqlite3.sqlite_version)
if __name__=='__main__':
    import sys
    print(json.dumps(run(int(sys.argv[1]) if len(sys.argv)>1 else 1000000),indent=2))
