"""Independent global fact store. Exact decimal values, versioned sources, no inferred scope."""
import csv
import gzip
import hashlib
import html
import json
import re
import sqlite3
from contextlib import contextmanager
from functools import lru_cache
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from .core import report_url

FIELDS = ('entity_id','name','country','market','ticker','taxonomy','concept','unit','start','end','filed','form','scope','accession','value','source','locator','status')
STATUSES = ('source_transcription','structured_candidate','derived_from_source')

@contextmanager
def database(path):
    con = sqlite3.connect(path, timeout=15)
    con.row_factory = sqlite3.Row
    try:
        existing={r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if existing and not {'global_entities','global_facts'} <= existing:
            raise ValueError('Select a separate global database; existing database has a different schema')
        if existing & {'companies','reports','review_cells','review_events'}:
            raise ValueError('Select a separate global database; registry or review data must remain separate')
        con.executescript('''PRAGMA foreign_keys=ON;
        CREATE TABLE IF NOT EXISTS global_entities(entity_id TEXT PRIMARY KEY, name TEXT NOT NULL,country TEXT NOT NULL,market TEXT NOT NULL,ticker TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS global_facts(id TEXT PRIMARY KEY,entity_id TEXT NOT NULL REFERENCES global_entities(entity_id),taxonomy TEXT NOT NULL,concept TEXT NOT NULL,unit TEXT NOT NULL,start TEXT NOT NULL,end TEXT NOT NULL,filed TEXT NOT NULL,form TEXT NOT NULL,scope TEXT NOT NULL,accession TEXT NOT NULL,value TEXT NOT NULL,source TEXT NOT NULL,locator TEXT NOT NULL,status TEXT NOT NULL,acquired_at TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS fact_lookup ON global_facts(entity_id,concept,end,filed);
        CREATE INDEX IF NOT EXISTS entity_search ON global_entities(ticker,country);
        CREATE INDEX IF NOT EXISTS fact_period_order ON global_facts(entity_id,end DESC,filed DESC,id);
        CREATE INDEX IF NOT EXISTS entity_country ON global_entities(country);''')
        with con: yield con
    finally: con.close()

def numeric(v):
    try: n = Decimal(str(v))
    except InvalidOperation as exc: raise ValueError('Invalid financial value') from exc
    if not n.is_finite() or abs(n.adjusted())>100 or len(n.as_tuple().digits)>100: raise ValueError('Invalid financial precision')
    return format(n,'f')

def validate(row, *, url_validator=report_url):
    if not isinstance(row,dict) or set(row)!=set(FIELDS): raise ValueError('Invalid fact schema')
    if any(row[k] is None or isinstance(row[k],(dict,list,tuple,bool)) for k in FIELDS): raise ValueError('Invalid fact field type; use empty text for unknown optional fields')
    r={k:str(row[k]).strip() for k in FIELDS}
    if any(len(v)>2000 or '\x00' in v for v in r.values()): raise ValueError('Fact field exceeds limits')
    if not all(r[k] for k in ('entity_id','name','taxonomy','concept','unit','end','accession','source','locator')): raise ValueError('Missing fact provenance')
    if r['scope'] not in ('unknown','consolidated','standalone') or r['status'] not in STATUSES: raise ValueError('Invalid scope or status')
    for k in ('start','end','filed'):
        if r[k] or k=='end':
            if date.fromisoformat(r[k]).isoformat()!=r[k]: raise ValueError('Use ISO dates')
    if r['start'] and r['start']>r['end'] or r['filed'] and r['filed']<r['end']: raise ValueError('Inconsistent dates')
    r['source']=url_validator(r['source']); r['value']=numeric(r['value'])
    return r

def ingest(con, rows):
    count=0; stamp=datetime.now(timezone.utc).isoformat(); known={}; batch=[]
    # Cache successful pure URL validation within this import only. Invalid URLs
    # still raise, and network DNS/SSRF checks are never cached here.
    checked_url=lru_cache(maxsize=4096)(report_url)
    def flush():
        nonlocal count
        before=con.total_changes
        con.executemany('INSERT OR IGNORE INTO global_facts VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',batch)
        count+=con.total_changes-before
        batch.clear()
    # Savepoint ensures callers cannot accidentally commit partially imported batches.
    con.execute('SAVEPOINT ingest_facts')
    try:
        for raw in rows:
            r=validate(raw,url_validator=checked_url)
            ent=tuple(r[k] for k in FIELDS[:5])
            old=known.get(ent[0])
            if old is None: old=con.execute('SELECT * FROM global_entities WHERE entity_id=?',(ent[0],)).fetchone()
            if old and any(old[k] and r[k] and old[k]!=r[k] for k in ('country','market','ticker')): raise ValueError('Conflicting entity identity')
            if old:
                merged={k:old[k] or r[k] for k in ('country','market','ticker')}
                if any(old[k]!=merged[k] for k in merged): con.execute('UPDATE global_entities SET country=?,market=?,ticker=? WHERE entity_id=?',(*merged.values(),ent[0]))
            else:
                con.execute('INSERT INTO global_entities VALUES (?,?,?,?,?)',ent)
                merged={k:r[k] for k in ('country','market','ticker')}
            if len(known)>=4096 and ent[0] not in known: known.clear()
            known[ent[0]]=merged
            vals=[r[k] for k in FIELDS[5:]]
            key=hashlib.sha256(json.dumps([ent[0],*vals],ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
            batch.append((key,ent[0],*vals,stamp))
            if len(batch)>=4096: flush()
        if batch: flush()
        con.execute('RELEASE ingest_facts')
    except BaseException:
        con.execute('ROLLBACK TO ingest_facts'); con.execute('RELEASE ingest_facts'); raise
    return count

def csv_rows(path):
    """Canonical CSV or gzip CSV. Bound both stored and decoded bytes.
    The gzip support does not assume any third-party schema or license.
    """
    p=Path(path)
    limit=100_000_000
    if not p.is_file() or p.stat().st_size>limit: raise ValueError('CSV exceeds 100 MB or is not a regular file')
    opener=gzip.open if p.suffix.lower()=='.gz' else open
    def bounded_lines(f):
        total=0
        while True:
            line=f.readline(1_000_001)
            if not line: return
            total+=len(line)
            if len(line)>1_000_000 or total>limit: raise ValueError('Decoded CSV exceeds size limit')
            yield line.decode('utf-8-sig' if total==len(line) else 'utf-8')
    try:
        with opener(p,'rb') as f:
            reader=csv.DictReader(bounded_lines(f))
            if set(reader.fieldnames or [])!=set(FIELDS) or len(reader.fieldnames or [])!=len(FIELDS): raise ValueError('CSV fields must match fact schema')
            for row in reader:
                if None in row or any(v is None for v in row.values()): raise ValueError('Invalid CSV row')
                yield row
    except (EOFError, gzip.BadGzipFile, csv.Error, UnicodeError) as exc:
        raise ValueError('Invalid or truncated CSV stream') from exc

def search(con,entity='',concept='',as_of='',limit=100):
    if type(limit) is not int or not 1<=limit<=10000: raise ValueError('Invalid limit')
    if as_of and date.fromisoformat(as_of).isoformat()!=as_of: raise ValueError('Use ISO as-of date')
    conditions=[]; params=[]
    if entity:
        ids=[r[0] for r in con.execute('SELECT entity_id FROM global_entities WHERE entity_id=? UNION SELECT entity_id FROM global_entities WHERE ticker=? UNION SELECT entity_id FROM global_entities WHERE country=?',(entity,entity,entity))]
        if not ids: return []
        if len(ids)==1:
            conditions.append('f.entity_id=?'); params.append(ids[0])
        else:
            conditions.append('f.entity_id IN (SELECT entity_id FROM global_entities WHERE entity_id=? OR ticker=? OR country=?)'); params.extend([entity]*3)
    if concept: conditions.append('f.concept=?'); params.append(concept)
    if as_of: conditions.append("f.filed<>'' AND f.filed<=?"); params.append(as_of)
    where=' WHERE '+' AND '.join(conditions) if conditions else ''
    # Only fixed SQL fragments above; all user inputs are bound parameters.
    return [dict(r) for r in con.execute('SELECT f.*,e.name,e.country,e.market,e.ticker FROM global_facts f JOIN global_entities e USING(entity_id)'+where+' ORDER BY end DESC,filed DESC,id LIMIT ?',(*params,limit))]  # nosec B608 - fixed fragments, bound values

def summary(con):
    return {k:con.execute(sql).fetchone()[0] for k,sql in {'companies':'SELECT count(*) FROM global_entities','facts':'SELECT count(*) FROM global_facts','periods':'SELECT count(*) FROM (SELECT DISTINCT entity_id,start,end FROM global_facts)','candidate_facts':"SELECT count(*) FROM global_facts WHERE status='structured_candidate'"}.items()}

def export(con,path):
    """CSV export streams all facts; spreadsheet formula protection on text."""
    with open(path,'x',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=FIELDS); writer.writeheader()
        for row in con.execute('SELECT f.*,e.name,e.country,e.market,e.ticker FROM global_facts f JOIN global_entities e USING(entity_id) ORDER BY f.id'):
            writer.writerow({k: ("'"+row[k] if k!='value' and row[k].lstrip().startswith(('=','+','-','@')) else row[k]) for k in FIELDS})

def render(con,lang='en',entity='',concept=''):
    if lang not in ('en','ar'): raise ValueError('Invalid language')
    esc=lambda x:html.escape(str(x),quote=True)
    rows=search(con,entity,concept,limit=1000); s=summary(con)
    ar=lang=='ar'; title='البيانات المالية العالمية' if ar else 'Global financial facts'
    cols=('ticker','country','concept','start','end','unit','value','status','source','locator')
    body=''.join('<tr>'+''.join('<td>'+esc(r[k])+'</td>' for k in cols)+'</tr>' for r in rows)
    return f'''<!doctype html><html lang="{lang}" dir="{'rtl' if ar else 'ltr'}"><meta charset="utf-8"><title>{title}</title><style>body{{font:16px system-ui;margin:2rem;color:#163247}}table{{border-collapse:collapse;width:100%;font-size:13px}}td,th{{border:1px solid #ddd;padding:8px;overflow-wrap:anywhere}}th{{background:#e8f1f5}}@media(prefers-color-scheme:dark){{body{{background:#15202a;color:#eee}}th{{background:#304555}}}}</style><h1>{title}</h1><p>{esc(s)}</p><p>{'القيم مرشحة أو منقولة من المصدر؛ لا تمثل اعتمادًا محاسبيًا.' if ar else 'Source transcriptions or candidates, not accounting certification.'}</p><table><thead><tr>{''.join('<th>'+k+'</th>' for k in cols)}</tr></thead><tbody>{body}</tbody></table></html>'''
