"""Discover and process the remaining SEC archives from explicitly selected folders.

No publication or automatic approval. No changes to input folders or databases.
A download is opt-in and uses the official SEC domain with a declared user agent.
"""
import argparse
from collections import Counter, defaultdict
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
import urllib.request
import zipfile
from expand_plan import read, quarter, sha
from match_primary_statements import validate_archive
from continuation_audit import verify_delta
from release_gate import atomic_json

PATTERN=re.compile(r'^(20\d{2}q[1-4])(?:\s*\(\d+\))?\.zip$',re.I)
URL='https://www.sec.gov/files/dera/data/financial-statement-data-sets/'
MAX_BYTES=512*1024**2


def discover(roots,wanted):
    found=defaultdict(set)
    for root in roots:
        root=Path(root).resolve(strict=True)
        if not root.is_dir():raise ValueError('Search root must be a directory')
        if root==Path(root.anchor):raise ValueError('Select project/download folders, not an entire drive')
        for folder,dirs,files in os.walk(root,followlinks=False):
            dirs[:]=[d for d in dirs if not d.startswith('.') and not Path(folder,d).is_symlink()]
            for name in files:
                m=PATTERN.fullmatch(name)
                if m and m[1].lower() in wanted:
                    p=Path(folder,name)
                    if p.is_file() and not p.is_symlink():found[m[1].lower()].add(p.resolve())
    return {q:sorted(paths) for q,paths in found.items()}


def download(q,cache,agent):
    if not re.fullmatch(r'20\d{2}q[1-4]',q):raise ValueError('Invalid quarter')
    if not agent or '@' not in agent or '\n' in agent or '\r' in agent:raise ValueError('Provide a descriptive SEC user agent including a contact email')
    cache.mkdir(exist_ok=True,parents=True);target=cache/(q+'.zip')
    if target.exists():return target
    if shutil.disk_usage(cache).free<2*MAX_BYTES:raise OSError('Insufficient disk space for SEC archive')
    tmp=cache/(q+'.partial')
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self,*args,**kwargs):return None
    opener=urllib.request.build_opener(NoRedirect())
    req=urllib.request.Request(URL+q+'.zip',headers={'User-Agent':agent,'Accept-Encoding':'identity'})
    try:
        with opener.open(req,timeout=45) as response,tmp.open('xb') as stream:
            size=0
            while True:
                block=response.read(1024*1024)
                if not block:break
                size+=len(block)
                if size>MAX_BYTES:raise ValueError('Download exceeds size limit')
                stream.write(block)
        validate_archive(tmp,q);tmp.replace(target);return target
    finally:
        # Only the newly created partial is removed by the caller on explicit retry.
        time.sleep(1)


def execute(db,plan,roots,out,through='2026q3',download_missing=False,agent='',timeout=900):
    db,plan,out=map(lambda p:Path(p).resolve(),(db,plan,out))
    roots=[Path(p).resolve() for p in roots]
    if any(out==r or r in out.parents for r in roots):raise ValueError('Keep evidence output outside scanned input folders')
    wanted=Counter(quarter(r['filed']) for r in read(plan));out.mkdir(parents=True,exist_ok=True)
    binding={'db_sha256':sha(db),'plan_sha256':sha(plan),'published_through':through,'matcher_sha256':sha(Path(__file__).with_name('match_primary_statements.py'))}
    marker=out/'identity.json'
    if marker.exists() and json.loads(marker.read_text())!=binding:raise ValueError('Output belongs to another plan')
    if not marker.exists() and any(out.iterdir()):raise ValueError('Use an empty output folder')
    atomic_json(marker,binding)
    found=discover(roots,wanted);matches=out/'matches';matches.mkdir(exist_ok=True);cache=out/'downloads';cache.mkdir(exist_ok=True)
    report=[]
    for q,count in sorted(wanted.items()):
        row={'quarter':q,'periods':count,'status':'missing','files':[]}
        if q>through:row['status']='outside_confirmed_publication_scope';report.append(row);continue
        candidates=list(found.get(q,[]));cached=cache/(q+'.zip')
        if cached.is_file():candidates.append(cached)
        if not candidates and download_missing:
            try:candidates=[download(q,cache,agent)]
            except (OSError,ValueError,zipfile.BadZipFile) as e:row['download_error']=type(e).__name__
        valid={}
        for p in candidates:
            try:
                a=validate_archive(p,q);valid.setdefault(a['archive_sha256'],p);row['files'].append({'name':p.name,'sha256':a['archive_sha256'],'valid':True})
            except (OSError,ValueError,zipfile.BadZipFile,UnicodeError) as e:row['files'].append({'name':p.name,'valid':False,'error':type(e).__name__})
        if len(valid)>1:row['status']='conflicting_archives_no_automatic_selection'
        elif len(valid)==1:
            digest,p=next(iter(valid.items()));dest=matches/('expanded-'+q)
            try:
                if dest.exists():
                    summary=json.loads((dest/'match_summary.json').read_text());
                    if summary['archive_sha256']!=digest:raise ValueError('Archive changed')
                    # Match evidence hashes and binding before reuse.
                    if summary['review_sha256']!=binding['plan_sha256'] or summary['db_sha256']!=binding['db_sha256']:raise ValueError('Binding changed')
                    if summary['period_matches_sha256']!=sha(dest/'period_matches.csv'):raise ValueError('Period evidence changed')
                    f=dest/'fact_evidence.csv';actual=sha(f) if f.is_file() else None
                    if summary['fact_evidence_sha256']!=actual:raise ValueError('Fact evidence changed')
                    row['status']='existing_delta_checked'
                else:
                    with (out/(q+'.log')).open('wb') as stream:
                        result=subprocess.run([sys.executable,str(Path(__file__).with_name('match_primary_statements.py')),str(db),str(plan),str(p),str(dest),'--quarter',q],stdout=stream,stderr=subprocess.STDOUT,timeout=timeout)
                    row['status']='processed' if result.returncode==0 else 'matcher_failed'
            except (OSError,ValueError,KeyError,subprocess.TimeoutExpired) as e:row['status']='failed_or_incomplete';row['error']=type(e).__name__
        elif candidates:row['status']='no_valid_archive'
        report.append(row);atomic_json(out/'inventory.json',report)
    successful=[r for r in report if r['status'] in ('processed','existing_delta_checked')]
    try:validation=verify_delta(db,plan,matches) if successful else None
    except (OSError,ValueError,KeyError) as e:validation={'pass':False,'error':type(e).__name__}
    result={'inventory':report,'validation':validation,'all_in_scope_processed':bool(validation and validation['pass']) and all(r['status'] in ('processed','existing_delta_checked','outside_confirmed_publication_scope') for r in report),'original_filing_verified':False}
    atomic_json(out/'batch_report.json',result);return result


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--db',required=True);p.add_argument('--plan',required=True);p.add_argument('--search',action='append',required=True);p.add_argument('--output',required=True);p.add_argument('--published-through',default='2026q3');p.add_argument('--download',action='store_true');p.add_argument('--user-agent',default='');p.add_argument('--timeout',type=int,default=900);a=p.parse_args()
    r=execute(a.db,a.plan,a.search,a.output,a.published_through,a.download,a.user_agent,a.timeout);print(json.dumps(r,indent=2));return 0 if r['all_in_scope_processed'] else 1
if __name__=='__main__':raise SystemExit(main())
