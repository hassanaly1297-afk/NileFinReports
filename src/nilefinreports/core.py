"""SQLite registry. A candidate link is not evidence of a valid report."""
import csv
from datetime import datetime, timezone
from urllib.parse import urldefrag
import hashlib
import html
import re
import sqlite3
from contextlib import contextmanager, closing
from pathlib import Path
from urllib.parse import urlsplit, urljoin
from html.parser import HTMLParser

TYPES = ('standalone', 'consolidated')
STATUSES = ('candidate', 'reviewed', 'rejected')
FIELDS = ('ticker','year','statement_type','url','source','status','note')

@contextmanager
def database(path):
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.execute('PRAGMA foreign_keys=ON')
    con.execute('PRAGMA busy_timeout=5000')
    try:
        existing={r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if existing & {'global_entities','global_facts','review_cells','review_events','review_pages'}:
            raise ValueError('Select a separate registry database; global and review data must remain separate')
        with con:
            con.executescript('''CREATE TABLE IF NOT EXISTS companies (
                ticker TEXT PRIMARY KEY, name_ar TEXT NOT NULL, name_en TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS reports (
                ticker TEXT NOT NULL REFERENCES companies(ticker),
                year INTEGER NOT NULL CHECK(year BETWEEN 1900 AND 2100),
                statement_type TEXT NOT NULL CHECK(statement_type IN ('standalone','consolidated')),
                url TEXT NOT NULL, source TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'candidate'
                CHECK(status IN ('candidate','reviewed','rejected')), note TEXT NOT NULL DEFAULT '',
                PRIMARY KEY(ticker,year,statement_type,url));
            CREATE TABLE IF NOT EXISTS exclusions (
                ticker TEXT NOT NULL REFERENCES companies(ticker),
                year INTEGER NOT NULL CHECK(year BETWEEN 1900 AND 2100),
                statement_type TEXT NOT NULL CHECK(statement_type IN ('standalone','consolidated')),
                reason TEXT NOT NULL, PRIMARY KEY(ticker,year,statement_type));
            CREATE TABLE IF NOT EXISTS review_history (
                id INTEGER PRIMARY KEY, ticker TEXT NOT NULL, year INTEGER NOT NULL,
                statement_type TEXT NOT NULL, url TEXT NOT NULL, old_status TEXT NOT NULL,
                new_status TEXT NOT NULL, old_note TEXT NOT NULL, new_note TEXT NOT NULL,
                recorded_at TEXT NOT NULL);''')
            yield con
    finally:
        con.close()

def ticker(value):
    value = value.strip().upper()
    if not re.fullmatch(r'[A-Z0-9][A-Z0-9._-]{0,29}',value):
        raise ValueError('Invalid ticker')
    return value

def year_value(value):
    if isinstance(value, bool) or not re.fullmatch(r"[0-9]{4}", str(value)):
        raise ValueError("Expected a four-digit year")
    n = int(value)
    if not 1900 <= n <= 2100:
        raise ValueError('Year outside 1900–2100')
    return n

def report_url(value):
    if not isinstance(value, str): raise ValueError("URL must be text")
    value = value.strip()
    p = urlsplit(value)
    _ = p.port
    if (p.scheme not in ('http','https') or not p.hostname or p.username or p.password
            or "\\" in value or any(c.isspace() or ord(c)<32 or ord(c)==127 for c in value)):
        raise ValueError('Use a public HTTP(S) URL without credentials')
    return urldefrag(value)[0]

def statement_type(value):
    if value not in TYPES:
        raise ValueError('Expected standalone or consolidated')
    return value

def add_company(con, symbol, ar, en):
    if not ar.strip() or not en.strip():
        raise ValueError('Both Arabic and English names are required')
    con.execute('INSERT INTO companies VALUES (?,?,?) ON CONFLICT(ticker) DO UPDATE SET name_ar=excluded.name_ar,name_en=excluded.name_en', (ticker(symbol),ar.strip(),en.strip()))

def add_report(con, symbol, year, kind, url, source):
    if not con.in_transaction: con.execute("BEGIN IMMEDIATE")
    if con.execute("SELECT 1 FROM exclusions WHERE ticker=? AND year=? AND statement_type=?", (ticker(symbol),year_value(year),statement_type(kind))).fetchone():
        raise ValueError("Restore excluded slot before adding a report")
    if not source.strip():
        raise ValueError('Source is required')
    con.execute('INSERT OR IGNORE INTO reports(ticker,year,statement_type,url,source) VALUES (?,?,?,?,?)', (ticker(symbol),year_value(year),statement_type(kind),report_url(url),source.strip()))

def review_report(con, symbol, year, kind, url, status, note):
    if status not in ('reviewed','rejected') or not note.strip():
        raise ValueError('Manual decision and evidence note required')
    key = (ticker(symbol),year_value(year),statement_type(kind),report_url(url))
    if not con.in_transaction: con.execute("BEGIN IMMEDIATE")
    if status=="reviewed" and con.execute("SELECT 1 FROM exclusions WHERE ticker=? AND year=? AND statement_type=?", key[:3]).fetchone():
        raise ValueError("Restore excluded slot before reviewing a report")
    # Old databases may contain fragment-bearing URLs; preserve exact stored evidence.
    raw_url = url.strip()
    if raw_url != key[3]:
        exact_key = (*key[:3], raw_url)
        if con.execute('SELECT 1 FROM reports WHERE ticker=? AND year=? AND statement_type=? AND url=?',exact_key).fetchone(): key = exact_key
    prior = con.execute('SELECT status,note FROM reports WHERE ticker=? AND year=? AND statement_type=? AND url=?',key).fetchone()
    if prior is None: raise ValueError('Report not found')
    con.execute('UPDATE reports SET status=?,note=? WHERE ticker=? AND year=? AND statement_type=? AND url=?', (status,note.strip(),*key))
    con.execute('INSERT INTO review_history(ticker,year,statement_type,url,old_status,new_status,old_note,new_note,recorded_at) VALUES (?,?,?,?,?,?,?,?,?)', (*key,prior['status'],status,prior['note'],note.strip(),datetime.now(timezone.utc).isoformat()))

def set_exclusion(con, symbol, year, kind, reason=None):
    key = (ticker(symbol), year_value(year), statement_type(kind))
    if not con.in_transaction: con.execute("BEGIN IMMEDIATE")
    if reason is None:
        con.execute('DELETE FROM exclusions WHERE ticker=? AND year=? AND statement_type=?',key)
    else:
        if not reason.strip(): raise ValueError('Documented non-applicability reason required')
        if con.execute("SELECT 1 FROM reports WHERE ticker=? AND year=? AND statement_type=? AND status!='rejected'",key).fetchone():
            raise ValueError('Resolve existing candidate/reviewed reports before excluding slot')
        con.execute('INSERT INTO exclusions VALUES (?,?,?,?) ON CONFLICT(ticker,year,statement_type) DO UPDATE SET reason=excluded.reason', (*key,reason.strip()))

def backup_database(con, destination):
    if con.in_transaction: raise ValueError("Commit pending writes before backup")
    path = Path(destination)
    with path.open('xb'):
        pass
    try:
        with closing(sqlite3.connect(path)) as target:
            con.backup(target)
            if target.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                raise ValueError('Backup integrity check failed')
    except BaseException:
        path.unlink(missing_ok=True)
        raise

def import_csv(con, path, kind):
    if kind not in ("companies", "reports"): raise ValueError("Unknown CSV kind")
    fields = ('ticker','name_ar','name_en') if kind=='companies' else ('ticker','year','statement_type','url','source')
    count=0
    with open(path,encoding='utf-8-sig',newline='') as f:
        reader=csv.DictReader(f)
        if not set(fields).issubset(reader.fieldnames or []):
            raise ValueError(f'Missing columns: {fields}')
        for row in reader:
            if any(row.get(k) is None for k in fields): raise ValueError(f"Incomplete CSV row {reader.line_num}")
            if kind=='companies': add_company(con, *(row[k] for k in fields))
            else: add_report(con, *(row[k] for k in fields))
            count+=1
    return count

def coverage(con, start, end):
    start,end=year_value(start),year_value(end)
    if start>end: raise ValueError('Start year must not exceed end year')
    companies=list(con.execute('SELECT * FROM companies ORDER BY ticker'))
    rows=list(con.execute('SELECT * FROM reports WHERE year BETWEEN ? AND ? ORDER BY ticker,year,statement_type,url',(start,end)))
    indexed={}
    for r in rows: indexed.setdefault((r['ticker'],r['year'],r['statement_type']),[]).append(dict(r))
    exclusions={(r["ticker"],r["year"],r["statement_type"]):r["reason"] for r in con.execute("SELECT * FROM exclusions WHERE year BETWEEN ? AND ?",(start,end))}
    result=[]
    for c in companies:
        for y in range(start,end+1):
            for k in TYPES:
                links=indexed.get((c['ticker'],y,k),[])
                status='reviewed' if any(r['status']=='reviewed' for r in links) else 'candidate' if any(r['status']=='candidate' for r in links) else 'missing'
                reason=exclusions.get((c['ticker'],y,k))
                if reason and status=='missing': status='not_applicable'
                result.append({**dict(c),'year':y,'statement_type':k,'status':status,'links':links,'exclusion_reason':reason})
    return result

def export_csv(con, path):
    with open(path,'x',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=FIELDS); writer.writeheader()
        for row in con.execute('SELECT * FROM reports ORDER BY ticker,year,statement_type,url'):
            # Avoid spreadsheet formula injection in untrusted text fields.
            writer.writerow({k:("'"+str(row[k]) if str(row[k]).lstrip().startswith(('=','+','-','@','\t','\r','\n')) else row[k]) for k in FIELDS})

def export_html(con, directory, start, end):
    rows=coverage(con,start,end); directory=Path(directory); directory.mkdir(parents=True,exist_ok=True)
    esc=lambda x: html.escape(str(x),quote=True)
    pages=[]
    for kind in TYPES:
        for y in range(int(start),int(end)+1):
            rel=Path(kind)/str(y)/'index.html'; target=directory/rel; target.parent.mkdir(parents=True,exist_ok=True)
            selected=[r for r in rows if r['year']==y and r['statement_type']==kind]
            body=[]
            for r in selected:
                links=''.join(f'<li><a rel="noreferrer noopener" href="{esc(safe_href(link["url"]))}">{esc(link["source"])}</a> — {esc(link["status"])} {esc(link["note"])}</li>' for link in r['links'])
                body.append(f'<tr><td>{esc(r["ticker"])}</td><td>{esc(r["name_ar"])}</td><td>{esc(r["name_en"])}</td><td>{esc(r["status"])}</td><td>{esc(r["exclusion_reason"] or "")}<ul>{links}</ul></td></tr>')
            title=f'{y} — {kind}'
            target.write_text(page(title,f'<p><a href="../../index.html">Home</a> | Reviewed: {sum(r["status"]=="reviewed" for r in selected)} / {sum(r["status"]!="not_applicable" for r in selected)} applicable slots</p><table><thead><tr><th>Ticker</th><th>Arabic</th><th>English</th><th>Status</th><th>Sources</th></tr></thead><tbody>'+''.join(body)+'</tbody></table>'),encoding='utf-8')
            pages.append(f'<li><a href="{rel.as_posix()}">{title}</a></li>')
    directory.joinpath('index.html').write_text(page('NileFinReports — coverage','<p>Candidate links are unverified. Reviewed means a manual evidence note was recorded, not an independent audit. Missing means no accepted or candidate link in this registry; it does not imply non-publication.</p><ul>'+''.join(pages)+'</ul>'),encoding='utf-8')

def safe_href(url):
    """Revalidate URLs on rendering, including legacy or externally modified DBs."""
    try: return report_url(url)
    except (ValueError,TypeError): return '#'

def page(title,body):
    return f'<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{html.escape(title)}</title><style>body{{font:16px system-ui;max-width:1100px;margin:40px auto;padding:0 16px;color:#17324a}}table{{border-collapse:collapse;width:100%}}th,td{{border:1px solid #ccc;padding:9px;text-align:start;overflow-wrap:anywhere}}th{{background:#eaf1f5}}a{{color:#075b99}}</style><h1>{html.escape(title)}</h1>{body}</html>'

class LinkParser(HTMLParser):
    def __init__(self,base): super().__init__(convert_charrefs=True); self.base=base; self.links=set()
    def handle_starttag(self,tag,attrs):
        if tag!='a': return
        href=dict(attrs).get('href')
        if not href: return
        try:
            url=report_url(urljoin(self.base,href))
            if urlsplit(url).path.lower().endswith('.pdf'): self.links.add(url)
        except ValueError: pass

def discover_html(path,base):
    parser=LinkParser(report_url(base)); parser.feed(Path(path).read_text(encoding='utf-8-sig')); return sorted(parser.links)

def inspect_pdf(path):
    """Inspect local bytes only; no claim about issuer, year, or authenticity."""
    h=hashlib.sha256(); size=0
    with open(path,'rb') as f:
        first=f.read(1024); h.update(first); size+=len(first)
        for chunk in iter(lambda:f.read(65536),b''): h.update(chunk); size+=len(chunk)
    return {'pdf_header':b'%PDF-' in first,'bytes':size,'sha256':h.hexdigest()}
