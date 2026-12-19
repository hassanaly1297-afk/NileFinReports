"""Offline SEC Financial Statement Data Sets ZIP reader; never extracts archive paths.
NUM qtrs is preserved in the locator, not converted to a fabricated start date.
Only entity-wide facts without segments or co-registrants are accepted.
"""
import csv, io, re, zipfile, stat
from datetime import datetime
from pathlib import Path
from .connectors import FORMS, companyfacts
import json
from decimal import Decimal

MAX_MEMBER=512*1024*1024
MAX_TOTAL=2*1024**3
# Company Facts is a single multi-gigabyte official archive; entries are streamed.
MAX_COMPANYFACTS_STORED=4*1024**3
MAX_COMPANYFACTS_EXPANDED=32*1024**3
MAX_COMPANYFACTS_MEMBERS=50_000
MAX_COMPANYFACTS_MEMBER=100_000_000

def _archive(path, max_stored=MAX_TOTAL):
    if Path(path).stat().st_size>max_stored: raise ValueError('Archive too large')
    try: return zipfile.ZipFile(path)
    except zipfile.BadZipFile as exc: raise ValueError("Invalid ZIP archive") from exc

def _check(z, *, max_total=MAX_TOTAL, max_members=20000, max_member=MAX_MEMBER):
    infos=z.infolist()
    if len(infos)>max_members or sum(i.file_size for i in infos)>max_total: raise ValueError('Archive limits exceeded')
    if len({i.filename for i in infos})!=len(infos): raise ValueError('Duplicate archive member')
    for i in infos:
        if i.file_size>1_000_000 and i.file_size>2000*max(1,i.compress_size): raise ValueError('Archive compression ratio exceeds limit')
        if i.file_size>max_member or stat.S_ISLNK(getattr(i,'external_attr',0)>>16) or i.flag_bits&1 or i.filename.startswith(('/', '\\')) or '..' in i.filename.replace('\\','/').split('/') or re.match(r'^[A-Za-z]:',i.filename): raise ValueError('Unsafe archive member')

def _rows(z,name,fields):
    with z.open(name) as binary, io.TextIOWrapper(binary,encoding='utf-8-sig',newline='') as f:
        reader=csv.DictReader(f,delimiter='\t')
        if not fields.issubset(reader.fieldnames or []): raise ValueError('Missing SEC fields: '+name)
        for i,r in enumerate(reader,2):
            if None in r or any(r[k] is None for k in fields): raise ValueError('Invalid TSV row')
            yield i,r

def _date(s):
    return datetime.strptime(s,'%Y%m%d').date().isoformat()

def fsds(path):
    """SUB/NUM original archive: keep reporting period and qtrs, including amendments."""
    with _archive(path) as z:
        _check(z)
        subs={}
        for _,r in _rows(z,'sub.txt',{'adsh','cik','name','form','filed'}):
            if r['form'] not in FORMS: continue
            if not re.fullmatch(r'\d{10}-\d{2}-\d{6}',r['adsh']) or not re.fullmatch(r'\d{1,10}',r['cik']): raise ValueError('Invalid SEC identity')
            if r['adsh'] in subs: raise ValueError('Duplicate accession')
            subs[r['adsh']]=r
        for i,r in _rows(z,'num.txt',{'adsh','tag','version','ddate','qtrs','uom','value','coreg'}):
            sub=subs.get(r['adsh'])
            if not sub or not r['value'] or r['coreg'].strip() or (r.get('segments') or '').strip(): continue
            if not re.fullmatch(r'\d+',r['qtrs']): raise ValueError('Invalid qtrs')
            acc=r['adsh']; cik=int(sub['cik'])
            yield dict(entity_id=f'SEC:{cik:010d}',name=sub['name'],country='',market='',ticker='',taxonomy=r['version'],concept=r['tag'],unit=r['uom'],start='',end=_date(r['ddate']),filed=_date(sub['filed']),form=sub['form'],scope='unknown',accession=acc,value=r['value'],source=f'https://www.sec.gov/Archives/edgar/data/{cik}/{acc.replace("-","")}/{acc}-index.html',locator=f'SEC FSDS {Path(path).name}/num.txt:{i};qtrs:{r["qtrs"]};start date unavailable',status='structured_candidate')

def companyfacts_zip(path):
    """Offline SEC companyfacts.zip; files streamed one company at a time."""
    with _archive(path, MAX_COMPANYFACTS_STORED) as z:
        _check(z,max_total=MAX_COMPANYFACTS_EXPANDED,max_members=MAX_COMPANYFACTS_MEMBERS,max_member=MAX_COMPANYFACTS_MEMBER)
        for member in sorted(z.namelist()):
            if not re.fullmatch(r'(?:companyfacts/)?CIK\d{10}\.json',member): continue
            if z.getinfo(member).file_size>100_000_000: raise ValueError('Company facts file exceeds 100 MB')
            with z.open(member) as f: obj=json.load(f,parse_float=Decimal)
            if str(obj.get('cik','')).zfill(10)!=Path(member).stem[3:]: raise ValueError('CIK mismatch')
            yield from companyfacts(obj)
