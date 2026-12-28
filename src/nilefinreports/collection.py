"""Local financial-report catalog. Identity suggestions are never verification.

No filesystem write, no cloud request, no PDF rendering by default. Keep source
snapshots and local files separate from final human approval.
"""
import csv
import hashlib
import io
import json
import os
import re
import stat
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from . import core

MAX_PDF = 100_000_000
MAX_FILES = 25_000
CASE_FIELDS = ('ticker','year','statement_type','historical_status','latest_status',
               'url','relative_path','sha256','evidence','snapshot')

def now():
    return datetime.now(timezone.utc).isoformat()

def schema(con):
    con.execute("""CREATE TABLE IF NOT EXISTS research_cases (
        ticker TEXT NOT NULL REFERENCES companies(ticker),year INTEGER NOT NULL,
        statement_type TEXT NOT NULL,historical_status TEXT NOT NULL,
        latest_status TEXT NOT NULL,url TEXT NOT NULL,relative_path TEXT NOT NULL,
        sha256 TEXT NOT NULL,evidence TEXT NOT NULL,snapshot TEXT NOT NULL,
        PRIMARY KEY(ticker,year,statement_type,snapshot))""")
    con.execute("""CREATE TABLE IF NOT EXISTS local_documents (
        sha256 TEXT PRIMARY KEY,bytes INTEGER NOT NULL,ticker TEXT NOT NULL,
        year INTEGER,statement_type TEXT NOT NULL,frequency TEXT NOT NULL,
        evidence TEXT NOT NULL,status TEXT NOT NULL DEFAULT 'candidate',
        review_note TEXT NOT NULL DEFAULT '',recorded_at TEXT NOT NULL)""")
    con.execute("""CREATE TABLE IF NOT EXISTS local_locations (
        root TEXT NOT NULL,relative_path TEXT NOT NULL,sha256 TEXT NOT NULL
        REFERENCES local_documents(sha256),bytes INTEGER NOT NULL,mtime_ns INTEGER NOT NULL,
        PRIMARY KEY(root,relative_path))""")
    con.execute("""CREATE TABLE IF NOT EXISTS local_review_events (
        id INTEGER PRIMARY KEY,sha256 TEXT NOT NULL,old_status TEXT NOT NULL,
        new_status TEXT NOT NULL,ticker TEXT NOT NULL,year INTEGER NOT NULL,
        statement_type TEXT NOT NULL,frequency TEXT NOT NULL,note TEXT NOT NULL,
        reviewer TEXT NOT NULL,recorded_at TEXT NOT NULL)""")

def normalize(value):
    value=str(value).casefold().translate(str.maketrans('أإآىة٠١٢٣٤٥٦٧٨٩','ااايه0123456789'))
    value=re.sub(r'[\u064b-\u065f\u0640]','',value)
    return ' '.join(re.findall(r'[^\W_]+',value))

def classify(relative,companies,text=''):
    """Use basename and path hierarchy first. Conflicting content stays unknown."""
    relative=Path(relative)
    n=normalize(relative.stem)
    p=normalize(relative.as_posix())
    t=normalize(text[:100000])
    company_hits=[]
    for c in companies:
        ticker=c['ticker']; symbol=normalize(ticker)
        labels=[normalize(c[k]) for k in ('name_ar','name_en')]
        aliases=[name for name in labels if len(name)>=6]
        if (' '+symbol+' ' in ' '+n+' ' or any(' '+name+' ' in ' '+n+' ' for name in aliases)):
            company_hits.append(ticker)
    content_hits=[]
    if t:
        for c in companies:
            labels=[normalize(c[k]) for k in ('name_ar','name_en')]
            if any(len(a)>=8 and ' '+a+' ' in ' '+t+' ' for a in labels):content_hits.append(c['ticker'])
    # Content can name subsidiaries/comparatives; do not silently override path.
    if len(company_hits)==1 and content_hits and company_hits[0] not in content_hits:
        company_hits=[]
    elif not company_hits and len(content_hits)==1:
        company_hits=content_hits
    years=[int(x) for x in re.findall(r'\b(?:19|20)\d{2}\b',n)]
    folders=[int(normalize(x)) for x in relative.parts[:-1] if re.fullmatch(r'(?:19|20)\d{2}',normalize(x))]
    years=set(years+folders)
    types=[]
    for kind,aliases in [('standalone',('standalone','separate','مستقله','المستقله','فرديه')),('consolidated',('consolidated','مجمعه','المجمعه','موحده','الموحده'))]:
        if any(' '+a+' ' in ' '+p+' ' for a in aliases):types.append(kind)
    # Title wording only supports the suggestion, never certifies it.
    content_types=[]
    for kind,aliases in [('standalone',('separate financial statements','standalone financial statements','القوائم الماليه المستقله')),('consolidated',('consolidated financial statements','القوائم الماليه المجمعه','القوائم الماليه الموحده'))]:
        if any(' '+a+' ' in ' '+t[:10000]+' ' for a in aliases):content_types.append(kind)
    if len(content_types)>1 or (len(types)==1 and content_types and types[0] not in content_types):types=[]
    elif not types and len(content_types)==1:types=content_types
    # Annual cannot be inferred just because a filename contains a year; use
    # annual hierarchy/explicit wording and length-of-year confirmation at review.
    quarterly=bool(re.search(r'\b(q[1-4]|quarterly|quarter|interim|ربع|ربعيه|الربع|الربعيه|مرحليه|المرحليه)\b',p))
    annual=bool(re.search(r'\b(annual|سنويه|السنويه|السنه)\b',p)) or bool(folders and types and not quarterly)
    frequency='quarterly' if quarterly and not annual else 'annual_candidate' if annual and not quarterly else 'unknown'
    return {'ticker':company_hits[0] if len(company_hits)==1 else '',
            'year':next(iter(years)) if len(years)==1 else None,
            'statement_type':types[0] if len(types)==1 else 'unknown',
            'frequency':frequency,
            'evidence':json.dumps({'path_company_matches':company_hits,'years':sorted(years),
                                   'path_or_content_types':types,'content_matches':content_hits,
                                   'content_type_matches':content_types,'classification':'candidate only'},
                                  ensure_ascii=False)}

def linklike(p):
    try:
        info=p.lstat()
    except FileNotFoundError:
        return False
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info,'st_file_attributes',0) & getattr(stat,'FILE_ATTRIBUTE_REPARSE_POINT',0))

def checked_root(root):
    p=Path(root).absolute()
    if '..' in p.parts or any(linklike(a) for a in (p,*p.parents)) or not p.is_dir() or p==Path(p.anchor):
        raise ValueError('Select an existing non-symlink directory below the filesystem root')
    return p.resolve()

def checked_path(root,relative):
    rel=Path(relative)
    if rel.is_absolute() or '..' in rel.parts or not rel.parts:
        raise ValueError('Unsafe relative path')
    p=root/rel
    if any(linklike(x) for x in (p,*p.parents) if x==root or root in x.parents):
        raise ValueError('Linked paths not allowed')
    if not p.is_file() or root not in p.resolve().parents:raise ValueError('File not found inside authorized root')
    return p

def open_bytes(path,keep=False):
    # Linux uses the existing descriptor-based O_NOFOLLOW implementation.
    if os.name=='posix' and os.path.exists('/proc/self/fd'):
        from .secure_pdf import open_regular
        fd=open_regular(path)
    else:fd=os.open(path,os.O_RDONLY|getattr(os,'O_BINARY',0)|getattr(os,'O_NOFOLLOW',0))
    with os.fdopen(fd,'rb') as f:
        before=os.fstat(f.fileno())
        if not stat.S_ISREG(before.st_mode) or not 5<=before.st_size<=MAX_PDF:
            raise ValueError('Unsupported PDF size/type')
        first=f.read(1024)
        if b'%PDF-' not in first[:1024]:raise ValueError('Missing PDF header')
        h=hashlib.sha256(first); data=bytearray(first) if keep else None; total=len(first)
        for block in iter(lambda:f.read(1048576),b''):
            total+=len(block)
            if total>MAX_PDF:raise ValueError('PDF grew beyond size limit')
            h.update(block)
            if keep:data.extend(block)
        after=os.fstat(f.fileno())
        if (before.st_size,before.st_mtime_ns)!=(after.st_size,after.st_mtime_ns) or total!=before.st_size:
            raise ValueError('File changed while scanning')
        return h.hexdigest(),total,after.st_mtime_ns,bytes(data) if keep else None

def scan(con,root,limit=MAX_FILES,*,trusted_text=False):
    root=checked_root(root)
    if not 1<=limit<=MAX_FILES:raise ValueError('Invalid file count limit')
    schema(con); companies=[dict(r) for r in con.execute('SELECT * FROM companies')]
    counts=Counter(); errors=[]; visited=0
    for folder,dirs,files in os.walk(root,followlinks=False):
        dirs[:]=sorted(d for d in dirs if not linklike(Path(folder)/d))
        for name in sorted(files):
            if not name.lower().endswith('.pdf'):continue
            if visited>=limit:counts['limit_reached']=1;return {'counts':dict(counts),'errors':errors}
            visited+=1; relative=(Path(folder)/name).relative_to(root).as_posix()
            try:
                path=checked_path(root,relative)
                # Always hash; mtime/size alone cannot detect tampering with preserved timestamps.
                dig,size,mtime,_=open_bytes(path)
                old=con.execute('SELECT sha256 FROM local_locations WHERE root=? AND relative_path=?',(str(root),relative)).fetchone()
                if old and old['sha256']==dig:counts['unchanged']+=1;continue
                existing=con.execute('SELECT 1 FROM local_documents WHERE sha256=?',(dig,)).fetchone()
                if not existing:
                    text=''
                    if trusted_text:
                        try:
                            from pypdf import PdfReader
                            if size<=25_000_000:
                                reader=PdfReader(path)
                                if not reader.is_encrypted:text='\n'.join((page.extract_text() or '')[:20000] for page in reader.pages[:3])
                        except Exception:counts['text_parse_failed']+=1
                    suggested=classify(relative,companies,text)
                    con.execute("""INSERT INTO local_documents(sha256,bytes,ticker,year,statement_type,frequency,evidence,recorded_at) VALUES (?,?,?,?,?,?,?,?)""",
                                (dig,size,suggested['ticker'],suggested['year'],suggested['statement_type'],suggested['frequency'],suggested['evidence'],now()))
                    counts['new_documents']+=1
                    if not suggested['ticker'] or suggested['year'] is None or suggested['statement_type']=='unknown':counts['unresolved_identity']+=1
                else:counts['duplicate_content']+=1
                con.execute("""INSERT INTO local_locations VALUES (?,?,?,?,?)
                    ON CONFLICT(root,relative_path) DO UPDATE SET sha256=excluded.sha256,bytes=excluded.bytes,mtime_ns=excluded.mtime_ns""",(str(root),relative,dig,size,mtime))
                counts['changed_location' if old else 'new_locations']+=1
            except (ValueError,OSError,RuntimeError) as exc:
                counts['skipped']+=1
                if len(errors)<100: errors.append({'path':relative,'reason':str(exc)[:300]})
    return {'counts':dict(counts),'errors':errors}

def decide(con,digest,ticker,year,kind,frequency,decision,reviewer,note):
    schema(con)
    ticker=core.ticker(ticker); year=core.year_value(year);kind=core.statement_type(kind)
    if frequency not in ('annual','quarterly') or decision not in ('reviewed','rejected') or not reviewer.strip() or not note.strip():
        raise ValueError('Reviewer, original-document evidence, scope and period required')
    if not con.execute('SELECT 1 FROM companies WHERE ticker=?',(ticker,)).fetchone():raise ValueError('Unknown company')
    old=con.execute('SELECT status FROM local_documents WHERE sha256=?',(digest,)).fetchone()
    if not old:raise ValueError('Unknown file digest')
    con.execute('UPDATE local_documents SET ticker=?,year=?,statement_type=?,frequency=?,status=?,review_note=? WHERE sha256=?',
                (ticker,year,kind,frequency,decision,note,digest))
    con.execute('INSERT INTO local_review_events(sha256,old_status,new_status,ticker,year,statement_type,frequency,note,reviewer,recorded_at) VALUES (?,?,?,?,?,?,?,?,?,?)',
                (digest,old['status'],decision,ticker,year,kind,frequency,note,reviewer,now()))

def local_rows(con):
    schema(con)
    return [dict(r) for r in con.execute('''SELECT d.*,l.relative_path,l.root FROM local_documents d
        JOIN local_locations l USING(sha256) ORDER BY d.ticker,d.year,d.statement_type,l.relative_path''')]

def fetch_local(con,digest,root):
    if not re.fullmatch('[0-9a-f]{64}',digest):raise ValueError('Invalid file ID')
    root=checked_root(root);schema(con)
    rows=con.execute('SELECT relative_path FROM local_locations WHERE sha256=? AND root=? ORDER BY relative_path',(digest,str(root))).fetchall()
    for r in rows:
        try:
            path=checked_path(root,r['relative_path']); actual,_,_,data=open_bytes(path,keep=True)
            if actual==digest:return data
        except (OSError,ValueError):continue
    raise ValueError('No unchanged registered PDF inside selected root; rescan')

def import_cases(con,path):
    schema(con);counts=Counter()
    with open(path,encoding='utf-8-sig',newline='') as f:
        reader=csv.DictReader(f)
        if not set(CASE_FIELDS).issubset(reader.fieldnames or []):raise ValueError('Invalid case inventory columns')
        for r in reader:
            key=(core.ticker(r['ticker']),core.year_value(r['year']),core.statement_type(r['statement_type']))
            if len(r['snapshot'])>200 or not r['snapshot'].strip():raise ValueError('Snapshot ID required')
            if r['sha256'] and not re.fullmatch('[0-9a-f]{64}',r['sha256']):raise ValueError('Invalid SHA256')
            if r['url']:core.report_url(r['url'])
            data=(*key,*(r[k] for k in CASE_FIELDS[3:]))
            # Keep the SQL structure literal; all imported values remain bound parameters.
            prior=con.execute('''SELECT ticker, year, statement_type, historical_status,
                latest_status, url, relative_path, sha256, evidence, snapshot
                FROM research_cases WHERE ticker=? AND year=? AND statement_type=? AND snapshot=?''',
                (*key,r['snapshot'])).fetchone()
            if prior:
                if tuple(prior)!=data:raise ValueError('Existing snapshot conflicts; give a new snapshot ID')
                counts['unchanged']+=1;continue
            con.execute('INSERT INTO research_cases VALUES (?,?,?,?,?,?,?,?,?,?)',data)
            counts['imported']+=1
    return dict(counts)

def create_project_cases(con,name,tickers,years,scopes):
    """Create a named, bounded research inventory without asserting evidence.

    Re-running a project is idempotent; existing decisions and evidence survive.
    The caller must explicitly enter a project name and registered companies.
    """
    schema(con)
    name=str(name).strip()
    if not name or len(name)>100 or any(ord(c)<32 for c in name):
        raise ValueError('Project name required (maximum 100 characters)')
    symbols=sorted({core.ticker(t) for t in tickers})
    periods=sorted({core.year_value(y) for y in years})
    kinds=sorted({core.statement_type(k) for k in scopes})
    total=len(symbols)*len(periods)*len(kinds)
    if not 1<=total<=10000:
        raise ValueError('Select between 1 and 10000 research cases')
    registered={r[0] for r in con.execute('SELECT ticker FROM companies')}
    if not set(symbols)<=registered:
        raise ValueError('Every company must be registered first')
    snapshot='project:'+name
    created=0
    for symbol in symbols:
        for year in periods:
            for kind in kinds:
                result=con.execute("""INSERT OR IGNORE INTO research_cases
                    (ticker,year,statement_type,historical_status,latest_status,url,
                    relative_path,sha256,evidence,snapshot)
                    VALUES (?,?,?,'missing','missing','','','','',?)""",
                    (symbol,year,kind,snapshot))
                created+=result.rowcount
    return {'snapshot':snapshot,'created':created,'unchanged':total-created,'total':total}

def research_rows(con):
    schema(con)
    cases=[dict(r) for r in con.execute('SELECT * FROM research_cases ORDER BY ticker,year,statement_type,snapshot')]
    names={r['ticker']:dict(r) for r in con.execute('SELECT * FROM companies')}
    for r in cases:r.update(name_ar=names[r['ticker']]['name_ar'],name_en=names[r['ticker']]['name_en'])
    return cases

def csv_text(rows,fields):
    out=io.StringIO();w=csv.DictWriter(out,fieldnames=fields,extrasaction='ignore');w.writeheader()
    for r in rows:
        safe={}
        for k in fields:
            value=r.get(k,'')
            if isinstance(value,str) and (value.lstrip().startswith(('=','+','-','@')) or value.startswith(('\t','\r','\n'))):value="'"+value
            safe[k]=value
        w.writerow(safe)
    return '\ufeff'+out.getvalue()
