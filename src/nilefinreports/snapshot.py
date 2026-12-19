"""SequelSEC 2026-09-18 snapshot adapter. Never insert into dated global_facts.

Input schema is documented by the publisher. All values remain descriptive,
including reported numbers without the original filing date. Derived values retain
formula and quality; no inference of disclosure dates or taxonomy tags.
"""
import csv
import gzip
import hashlib
import json
import re
import sqlite3
from datetime import date
from decimal import Decimal, localcontext
from collections import defaultdict
from pathlib import Path
from .globaldb import numeric

FIELDS=('cik','ticker','metric','fiscal_year','fiscal_period','start_date','end_date','value','unit','quality','formula')
CORE=('assets','liabilities','equity','revenue','net_income','ocf')
SOURCE='https://zenodo.org/records/22832210'
LICENSE='CC-BY-4.0'
SNAPSHOT='2026-09-18'
MAX_DECODED=2*1024**3
MAX_COMPRESSED=512*1024**2


def rows(path):
    p=Path(path)
    if not p.is_file() or p.stat().st_size>MAX_COMPRESSED:
        raise ValueError('Snapshot missing or exceeds stored size limit')
    opener=gzip.open if p.suffix.lower()=='.gz' else open
    def lines(stream):
        total=0
        while True:
            line=stream.readline(65537)
            if not line: return
            total+=len(line)
            if len(line)>65536 or total>MAX_DECODED:
                raise ValueError('Snapshot exceeds decoded limit')
            yield line.decode('utf-8-sig' if total==len(line) else 'utf-8')
    try:
        with opener(p,'rb') as stream:
            reader=csv.DictReader(lines(stream))
            if len(reader.fieldnames or [])!=len(FIELDS) or set(reader.fieldnames or [])!=set(FIELDS):
                raise ValueError('Unexpected SequelSEC fields')
            for i,row in enumerate(reader,2):
                if None in row or any(v is None for v in row.values()):
                    raise ValueError('Malformed snapshot row')
                yield i,row
    except (OSError,EOFError,UnicodeError,csv.Error) as exc:
        raise ValueError('Unreadable snapshot') from exc


def validate(row):
    r={k:row[k].strip() for k in FIELDS}
    if any(len(v)>2000 or '\x00' in v for v in r.values()): raise ValueError('Invalid snapshot field')
    if not re.fullmatch(r'[0-9]{1,10}',r['cik']) or int(r['cik'])==0: raise ValueError('Invalid CIK')
    r['cik']=r['cik'].zfill(10)
    if not re.fullmatch(r'[a-z][a-z0-9_]{0,99}',r['metric']): raise ValueError('Invalid metric')
    if not re.fullmatch(r'[0-9]{4}',r['fiscal_year']) or not 1900<=int(r['fiscal_year'])<=2100: raise ValueError('Invalid fiscal year')
    if r['fiscal_period'] not in ('FY','Q1','Q2','Q3','Q4','TTM'): raise ValueError('Invalid fiscal period')
    for k in ('start_date','end_date'):
        if (k=='end_date' or r[k]) and date.fromisoformat(r[k]).isoformat()!=r[k]: raise ValueError('Invalid date')
    if r['start_date'] and r['start_date']>r['end_date']: raise ValueError('Reversed dates')
    if r['end_date']>SNAPSHOT: raise ValueError('Period ends after snapshot')
    if r['quality'] not in ('reported','derived') or (r['quality']=='derived')!=bool(r['formula']): raise ValueError('Invalid derivation provenance')
    if not r['unit']: raise ValueError('Missing unit')
    r['value']=numeric(r['value'])
    return r


def initialize(c):
    c.execute('''CREATE TABLE IF NOT EXISTS descriptive_snapshot_imports (
        digest TEXT PRIMARY KEY, source TEXT NOT NULL, snapshot_date TEXT NOT NULL, license TEXT NOT NULL, filename TEXT NOT NULL)''')
    c.execute('''CREATE TABLE IF NOT EXISTS descriptive_snapshot_facts (
        digest TEXT NOT NULL REFERENCES descriptive_snapshot_imports(digest), row_number INTEGER NOT NULL,
        cik TEXT NOT NULL, ticker TEXT NOT NULL, metric TEXT NOT NULL, fiscal_year TEXT NOT NULL, fiscal_period TEXT NOT NULL,
        start_date TEXT NOT NULL, end_date TEXT NOT NULL, value TEXT NOT NULL, unit TEXT NOT NULL, quality TEXT NOT NULL, formula TEXT NOT NULL,
        PRIMARY KEY(digest,cik,metric,fiscal_year,fiscal_period), UNIQUE(digest,row_number))''')
    c.execute('CREATE INDEX IF NOT EXISTS descriptive_snapshot_lookup ON descriptive_snapshot_facts(digest,cik,fiscal_year,fiscal_period)')


def import_snapshot(c,path):
    """Atomic import; duplicate file is idempotent, conflicting rows rejected."""
    p=Path(path)
    if not p.is_file() or p.stat().st_size>MAX_COMPRESSED: raise ValueError('Snapshot missing or exceeds stored size limit')
    with p.open('rb') as f:
        h=hashlib.sha256()
        for block in iter(lambda:f.read(1048576),b''): h.update(block)
    digest=h.hexdigest()
    initialize(c)
    if c.execute('SELECT 1 FROM descriptive_snapshot_imports WHERE digest=?',(digest,)).fetchone():
        return {'inserted':0,'digest':digest,'point_in_time':False}
    c.execute('SAVEPOINT descriptive_import')
    n=0
    try:
        c.execute('INSERT INTO descriptive_snapshot_imports VALUES (?,?,?,?,?)',(digest,SOURCE,SNAPSHOT,LICENSE,p.name))
        batch=[]
        for i,raw in rows(p):
            r=validate(raw)
            batch.append((digest,i,*(r[k] for k in FIELDS)))
            if len(batch)>=4096:
                c.executemany('INSERT INTO descriptive_snapshot_facts VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)',batch);n+=len(batch);batch.clear()
        if batch:
            c.executemany('INSERT INTO descriptive_snapshot_facts VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)',batch);n+=len(batch)
        if not n: raise ValueError('Empty snapshot')
        # Ensure the exact input file has not changed during ingestion.
        with p.open('rb') as f:
            again=hashlib.sha256()
            for block in iter(lambda:f.read(1048576),b''): again.update(block)
        if again.hexdigest()!=digest: raise ValueError('Snapshot changed during import')
        c.execute('RELEASE descriptive_import')
    except BaseException as exc:
        c.execute('ROLLBACK TO descriptive_import');c.execute('RELEASE descriptive_import')
        if isinstance(exc,sqlite3.IntegrityError): raise ValueError('Duplicate or conflicting snapshot row') from exc
        raise
    return {'inserted':n,'digest':digest,'point_in_time':False}


def query(c,digest,cik,limit=100):
    if not re.fullmatch(r'[a-f0-9]{64}',digest) or not re.fullmatch(r'[0-9]{1,10}',cik) or type(limit) is not int or not 1<=limit<=10000:
        raise ValueError('Invalid snapshot query')
    initialize(c)
    items=[dict(r) for r in c.execute('SELECT * FROM descriptive_snapshot_facts WHERE digest=? AND cik=? ORDER BY fiscal_year DESC,fiscal_period,metric LIMIT ?',(digest,cik.zfill(10),limit))]
    return {'point_in_time':False,'source':SOURCE,'license':LICENSE,'warning':'Latest/revised descriptive snapshot. Original filing dates unavailable. Do not use for historical backtesting. Derived figures are not reported facts.','facts':items}


def quality_report(c,digest,start=2021,end=2025):
    """Six reported annual USD core metrics in each specified fiscal year.
    A conservative descriptive coverage count, not original-filing verification.
    """
    if not re.fullmatch(r'[a-f0-9]{64}',digest) or type(start) is not int or type(end) is not int or not 1900<=start<=end<=2100: raise ValueError('Invalid coverage request')
    initialize(c)
    companies=c.execute('SELECT COUNT(DISTINCT cik) FROM descriptive_snapshot_facts WHERE digest=?',(digest,)).fetchone()[0]
    facts=c.execute('SELECT COUNT(*) FROM descriptive_snapshot_facts WHERE digest=?',(digest,)).fetchone()[0]
    # Stream one issuer/year group at a time; never count label presence alone.
    from itertools import groupby
    rows=c.execute("""SELECT cik,fiscal_year,metric,start_date,end_date,value FROM descriptive_snapshot_facts
        WHERE digest=? AND fiscal_year BETWEEN ? AND ? AND fiscal_period='FY' AND quality='reported' AND unit='USD'
        AND metric IN ('assets','liabilities','equity','revenue','net_income','ocf') ORDER BY cik,fiscal_year,metric""",(digest,str(start),str(end)))
    complete_years=defaultdict(int); valid_periods=0
    for (cik,year),group in groupby(rows,lambda r:(r[0],r[1])):
        metrics={r[2]:r for r in group}
        if set(metrics)!=set(CORE) or len({r[4] for r in metrics.values()})!=1:continue
        flow=[metrics[k] for k in ('revenue','net_income','ocf')]
        if any(not r[3] for r in flow) or len({r[3] for r in flow})!=1:continue
        if not 350<=(date.fromisoformat(flow[0][4])-date.fromisoformat(flow[0][3])).days+1<=380:continue
        if any(metrics[k][3] for k in ('assets','liabilities','equity')):continue
        with localcontext() as ctx:
            ctx.prec=320
            if Decimal(metrics['assets'][5])!=Decimal(metrics['liabilities'][5])+Decimal(metrics['equity'][5]):continue
        complete_years[cik]+=1;valid_periods+=1
    complete=sum(n==end-start+1 for n in complete_years.values())
    return {'companies':companies,'facts':facts,'complete_companies':complete,'complete_periods':valid_periods,'start':start,'end':end,'point_in_time':False,'criterion':'Six reported USD annual metrics, same end, coherent annual flow starts, instant balances and exact accounting equation; no original filing date evidence.'}
