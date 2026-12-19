"""Import research inventory without elevating inherited claims to verified facts."""
import csv
import json
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError
from collections import Counter
from . import core, network

R22_FIELDS=('الرمز','الشركة','English','السنة','النوع','الحالة','الرابط الأساسي','الدليل','المصادر الإضافية')

def schema(con):
    con.execute('''CREATE TABLE IF NOT EXISTS inventory (
        ticker TEXT NOT NULL REFERENCES companies(ticker), year INTEGER NOT NULL,
        statement_type TEXT NOT NULL, prior_status TEXT NOT NULL, primary_url TEXT NOT NULL,
        evidence TEXT NOT NULL, sources TEXT NOT NULL, imported_at TEXT NOT NULL,
        PRIMARY KEY(ticker,year,statement_type))''')
    con.execute('''CREATE TABLE IF NOT EXISTS observations (
        ticker TEXT NOT NULL, year INTEGER NOT NULL, statement_type TEXT NOT NULL,
        url TEXT NOT NULL, state TEXT NOT NULL, detail TEXT NOT NULL, observed_at TEXT NOT NULL,
        PRIMARY KEY(ticker,year,statement_type,url),
        FOREIGN KEY(ticker,year,statement_type,url) REFERENCES reports(ticker,year,statement_type,url))''')


def import_r22(con,path):
    schema(con)
    counts=Counter()
    with open(path,encoding='utf-8-sig',newline='') as f:
        reader=csv.DictReader(f)
        if not set(R22_FIELDS).issubset(reader.fieldnames or []): raise ValueError('Invalid R22 columns')
        for row in reader:
            t=core.ticker(row['الرمز']); y=core.year_value(row['السنة']); kind={'المستقلة':'standalone','المجمعة':'consolidated'}.get(row['النوع'])
            kind=core.statement_type(kind); key=(t,y,kind)
            if con.execute('SELECT 1 FROM inventory WHERE ticker=? AND year=? AND statement_type=?',key).fetchone():
                raise ValueError('Inventory slot already exists; use a fresh import database')
            core.add_company(con,t,row['الشركة'],row['English'] or t)
            prior=row['الحالة']; url=row['الرابط الأساسي'].strip(); note=row['الدليل']; sources=row['المصادر الإضافية'].splitlines()
            con.execute('INSERT INTO inventory VALUES (?,?,?,?,?,?,?,?)',(*key,prior,url,note,json.dumps(sources,ensure_ascii=False),datetime.now(timezone.utc).isoformat()))
            counts[prior]+=1
            if url:
                core.add_report(con,*key,url,'Imported R22; '+prior)
                con.execute('UPDATE reports SET note=? WHERE ticker=? AND year=? AND statement_type=? AND url=? AND status=\'candidate\'', (note,*key,core.report_url(url)))
    return dict(counts)


def inventory_rows(con):
    schema(con)
    return [dict(r) for r in con.execute('SELECT * FROM inventory ORDER BY ticker,year,statement_type')]


def check_report(con,ticker,year,kind,url,collector=None):
    schema(con); key=(core.ticker(ticker),core.year_value(year),core.statement_type(kind),core.report_url(url))
    if not con.execute('SELECT 1 FROM reports WHERE ticker=? AND year=? AND statement_type=? AND url=?',key).fetchone(): raise ValueError('Unknown registered report')
    try:
        final,headers,data=(collector or network.Collector()).fetch(key[3],limit=25_000_000)
        state='pdf_header' if b'%PDF-' in data[:1024] else 'not_pdf'
        import hashlib
        detail=json.dumps({'final_url':final,'bytes':len(data),'sha256':hashlib.sha256(data).hexdigest()})
    except HTTPError as exc:
        state='unavailable' if exc.code in (404,410) else 'access_error'; detail=f'HTTP {exc.code}'
    except (OSError,ValueError) as exc:
        state='access_error'; detail=str(exc)[:500]
    con.execute('INSERT INTO observations VALUES (?,?,?,?,?,?,?) ON CONFLICT(ticker,year,statement_type,url) DO UPDATE SET state=excluded.state,detail=excluded.detail,observed_at=excluded.observed_at',(*key,state,detail,datetime.now(timezone.utc).isoformat()))
    return {'state':state,'detail':detail,'verified_identity':False}
