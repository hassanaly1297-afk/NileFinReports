"""Local per-cell review ledger. Candidate and approved values never enter global facts.
Review is an operator attestation, not independent verification or signed history.
"""
import hashlib
import json
import re
import sqlite3
import struct
import zlib
from contextlib import contextmanager
from datetime import datetime, timezone
from decimal import Decimal
from . import core, analysis, cell_pdf
from .digits import validate_regions


def dump(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False)


@contextmanager
def database(path):
    con=sqlite3.connect(path,timeout=15)
    con.row_factory=sqlite3.Row
    try:
        # An explicit separate database avoids silently changing the Egyptian/global stores.
        tables={r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if tables-{'review_cells','review_events','review_pages','sqlite_sequence'}:raise ValueError('Select a separate cell review database')
        con.executescript('''PRAGMA foreign_keys=ON;
        CREATE TABLE IF NOT EXISTS review_cells(id TEXT PRIMARY KEY,doc_hash TEXT NOT NULL, page INTEGER NOT NULL, context TEXT NOT NULL, candidate TEXT NOT NULL, cell_raster TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS review_pages(doc_hash TEXT NOT NULL,page INTEGER NOT NULL,raster TEXT NOT NULL,PRIMARY KEY(doc_hash,page));
        CREATE TABLE IF NOT EXISTS review_events(id INTEGER PRIMARY KEY AUTOINCREMENT,cell_id TEXT NOT NULL REFERENCES review_cells(id),revision INTEGER NOT NULL,decision TEXT NOT NULL,reviewed TEXT NOT NULL,reviewer TEXT NOT NULL,note TEXT NOT NULL,recorded_at TEXT NOT NULL,UNIQUE(cell_id,revision));
        CREATE INDEX IF NOT EXISTS review_events_latest ON review_events(cell_id,revision DESC);
        CREATE TRIGGER IF NOT EXISTS review_event_immutable_update BEFORE UPDATE ON review_events BEGIN SELECT RAISE(ABORT,'Append a new review event'); END;
        CREATE TRIGGER IF NOT EXISTS review_event_immutable_delete BEFORE DELETE ON review_events BEGIN SELECT RAISE(ABORT,'Append a new review event'); END;''')
        with con:yield con
    finally:con.close()


def text(v,limit):
    if not isinstance(v,str) or not v.strip() or len(v)>limit or '\x00' in v:raise ValueError('Missing or invalid review text')
    return v.strip()


def context(ticker,kind,currency,unit,source):
    if not isinstance(currency,str) or not re.fullmatch('[A-Z]{3}',currency):raise ValueError('Currency must be a three-letter uppercase code')
    if unit not in ('units','thousands','millions'):raise ValueError('Choose units, thousands or millions')
    return {'ticker':core.ticker(ticker),'statement_type':core.statement_type(kind),'currency':currency,'unit':unit,'source':core.report_url(source)}


def intake(con,pdf,regions,ctx,dpi=180):
    ctx=context(ctx['ticker'],ctx['statement_type'],ctx['currency'],ctx['unit'],ctx['source'])
    regions=validate_regions(regions)
    result=cell_pdf.extract(pdf,regions,dpi,previews=True)
    digest=result['sha256']; ids=[]
    con.execute('SAVEPOINT cell_intake')
    try:
        for page,raster in result['page_previews'].items():
            con.execute('INSERT OR IGNORE INTO review_pages VALUES (?,?,?)',(digest,int(page),dump(raster)))
        for row in result['cells']:
            ident=hashlib.sha256(dump([digest,ctx,row['page'],row['field'],row['period'],row['bbox']]).encode()).hexdigest()
            candidate={k:row[k] for k in ('page','field','period','bbox','glyph_candidate','tesseract_candidate','agreement','glyph_details','abstention_reason')}
            candidate['tesseract_english_candidate']=row.get('tesseract_english_candidate')
            candidate['tesseract_grouped_candidate']=row.get('tesseract_grouped_candidate')
            con.execute('INSERT OR IGNORE INTO review_cells VALUES (?,?,?,?,?,?)',(ident,digest,row['page'],dump(ctx),dump(candidate),dump(row['preview'])))
            ids.append(ident)
        con.execute('RELEASE cell_intake')
    except BaseException:
        con.execute('ROLLBACK TO cell_intake');con.execute('RELEASE cell_intake');raise
    return {'document_sha256':digest,'cell_ids':ids,'status':'pending_manual_review'}


def get(con,ident):
    if not isinstance(ident,str) or not re.fullmatch('[a-f0-9]{64}',ident):raise ValueError('Invalid cell identity')
    r=con.execute('SELECT id,doc_hash,page,context,candidate FROM review_cells WHERE id=?',(ident,)).fetchone()
    if r is None:raise ValueError('Unknown cell')
    events=[{**dict(e),'reviewed':json.loads(e['reviewed'])} for e in con.execute('SELECT revision,decision,reviewed,reviewer,note,recorded_at FROM review_events WHERE cell_id=? ORDER BY revision',(ident,))]
    return {**dict(r),'context':json.loads(r['context']),'candidate':json.loads(r['candidate']),'revision':len(events),'status':events[-1]['decision'] if events else 'pending','history':events}


def decide(con,ident,revision,decision,reviewer,note,*,value='',field='',period='',currency='',unit='',confirmed=False):
    if type(revision) is not int or revision<0 or decision not in ('accepted','rejected'):raise ValueError('Invalid decision or revision')
    reviewer=text(reviewer,100);note=text(note,2000)
    if confirmed is not True:raise ValueError('Explicit original-page confirmation required')
    reviewed={}
    if decision=='accepted':
        if not isinstance(value,str) or not re.fullmatch(r'-?[0-9]{1,30}(\.[0-9]{1,15})?',value):raise ValueError('Use a signed decimal string without grouping separators')
        if field not in analysis.LABELS or not isinstance(period,str) or not re.fullmatch('[0-9]{4}',period) or not 1900<=int(period)<=2100:raise ValueError('Confirm financial field and fiscal year')
        if not isinstance(currency,str) or not re.fullmatch('[A-Z]{3}',currency) or unit not in ('units','thousands','millions'):raise ValueError('Confirm currency and unit')
        reviewed=dict(value=format(Decimal(value),'f'),field=field,period=period,currency=currency,unit=unit)
    # Lock before reading revision; two stale tabs cannot overwrite each other.
    con.execute('BEGIN IMMEDIATE')
    try:
        record=get(con,ident)
        if record['revision']!=revision:raise ValueError('Stale review; reload before deciding')
        con.execute('INSERT INTO review_events(cell_id,revision,decision,reviewed,reviewer,note,recorded_at) VALUES (?,?,?,?,?,?,?)',(ident,revision+1,decision,dump(reviewed),reviewer,note,datetime.now(timezone.utc).isoformat()))
        con.commit()
    except BaseException:
        con.rollback();raise
    return get(con,ident)


def list_cells(con,limit=100):
    if type(limit) is not int or not 1<=limit<=1000:raise ValueError('Invalid limit')
    return [get(con,r[0]) for r in con.execute('SELECT id FROM review_cells ORDER BY id LIMIT ?',(limit,))]


def approved(con):
    result=[]
    for (ident,) in con.execute("SELECT cell_id FROM review_events e WHERE decision='accepted' AND revision=(SELECT MAX(revision) FROM review_events WHERE cell_id=e.cell_id) ORDER BY cell_id"):
        row=get(con,ident)
        result.append(dict(cell_id=ident,document_sha256=row['doc_hash'],page=row['page'],bbox=row['candidate']['bbox'],context=row['context'],decision=row['history'][-1]))
    groups={}
    for row in result:
        ctx=row['context']; reviewed=row['decision']['reviewed']
        # Same issuer, statement scope, fiscal year and field can have multiple
        # reviewer attestations. Do not choose one revision/document implicitly.
        key=(ctx['ticker'],ctx['statement_type'],reviewed['period'],reviewed['field'])
        groups.setdefault(key,[]).append(row)
    conflicts=[]; eligible=[]
    for key,rows in groups.items():
        if len(rows)>1:
            # Even equal numbers may come from different fiscal dates/filings.
            # Require explicit reconciliation, rather than silently double count.
            conflicts.append({'ticker':key[0],'statement_type':key[1],'period':key[2],
                              'field':key[3],'cell_ids':[r['cell_id'] for r in rows],
                              'reason':'Multiple accepted attestations; reconcile using source documents'})
        else:
            eligible.extend(rows)
    return {'status':'manual_review_attestation','point_in_time':False,'warning':'No independent verification. Fiscal year, units and values are reviewer declarations. Not imported into dated financial facts. Multiple attestations for one field/year/scope are withheld pending reconciliation.','figures':eligible,'conflicts':conflicts,'withheld_count':sum(len(c['cell_ids']) for c in conflicts)}


def image(con,ident,kind):
    row=get(con,ident)
    if kind=='cell':
        obj=con.execute('SELECT cell_raster FROM review_cells WHERE id=?',(ident,)).fetchone()[0];limits=(800,180)
    elif kind=='page':
        obj=con.execute('SELECT raster FROM review_pages WHERE doc_hash=? AND page=?',(row['doc_hash'],row['page'])).fetchone()[0];limits=(600,850)
    else:raise ValueError('Choose page or cell preview')
    w,h,raw=cell_pdf.validate_raster(json.loads(obj),*limits)
    # Construct a simple PNG from validated raw pixels, never serve PDF-provided bytes.
    def chunk(name,data):return struct.pack('>I',len(data))+name+data+struct.pack('>I',zlib.crc32(name+data)&0xffffffff)
    pixels=b''.join(b'\0'+raw[i*w:(i+1)*w] for i in range(h))
    return b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',w,h,8,0,0,0,0))+chunk(b'IDAT',zlib.compress(pixels))+chunk(b'IEND',b'')
