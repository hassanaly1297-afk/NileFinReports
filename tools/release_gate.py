"""Executable local acceptance gate. Never certifies an external test it did not run.
Run against an extracted delivery, with output outside that delivery.
"""
import argparse
import hashlib
import importlib.metadata
import json
import os
import platform
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

MIN_TESTS=429  # Preserve the engineering checkpoint baseline and new regression cases.
REQUIRED=('README.md','README_AR.md','INSTALL_WINDOWS.bat','RUN_WINDOWS.bat','INSTALL_LINUX.sh','RUN_LINUX.sh','LICENSE','CONTRIBUTING.md','SECURITY.md','CODE_OF_CONDUCT.md','CHANGELOG.md','ROADMAP.md','CITATION.cff','THIRD_PARTY_NOTICES.md','pyproject.toml','docs/AR.md','docs/USAGE.md','docs/DEVELOPERS.md','docs/PUBLISH.md','docs/RELEASE_NOTES.md','docs/HUMAN_REVIEW.md','docs/EXTERNAL_COMPLETION.md','.github/workflows/tests.yml','.github/workflows/security.yml','.github/workflows/package.yml','Dockerfile')
SECRETS=re.compile(r'(?:sk-(?:proj-)?[A-Za-z0-9_-]{25,}|gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}|-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----)')
PRIVATE=re.compile(r'(?:/mnt/data/|[A-Za-z]:\\Users\\|/home/[^/\s]+/Documents/)')
# Ignore only transient bytecode and test caches created by acceptance itself.
def files(root):
    for p in sorted(root.rglob('*')):
        rel=p.relative_to(root)
        if any(s in ('__pycache__','.pytest_cache','.git') for s in rel.parts) or p.name.startswith('.coverage'): continue
        if p.is_symlink(): raise ValueError(f'Symlink not allowed: {rel}')
        if p.is_file() and rel.as_posix()!='SHA256SUMS.txt': yield rel.as_posix(),p

def sha(p):
    h=hashlib.sha256()
    with p.open('rb') as stream:
        for block in iter(lambda:stream.read(1048576),b''):h.update(block)
    return h.hexdigest()

def manifest(root):
    return {name:sha(p) for name,p in files(root)}

def verify(root):
    expected={}
    for line in (root/'SHA256SUMS.txt').read_text(encoding='utf-8').splitlines():
        digest,sep,name=line.partition('  ')
        if not sep or not re.fullmatch('[a-f0-9]{64}',digest) or name in expected or not name: raise ValueError('Invalid manifest line')
        expected[name]=digest
    actual=manifest(root)
    return {'pass':expected==actual,'files':len(actual),'missing':sorted(expected.keys()-actual.keys()),'unexpected':sorted(actual.keys()-expected.keys()),'changed':sorted(k for k in expected.keys()&actual.keys() if expected[k]!=actual[k])}

def public_audit(root):
    findings=[]
    for name,p in files(root):
        rel=Path(name)
        if rel.parts[0] in ('data','qa','dist','build') or p.suffix.lower() in ('.sqlite','.db','.duckdb','.parquet','.xlsx','.zip','.whl','.gz','.key','.pem') or p.name=='.env': findings.append([name,'private/generated file type'])
        if p.suffix.lower()=='.pdf' and name not in ('tests/fixtures/synthetic_scan.pdf','tests/fixtures/stress_scan.pdf'): findings.append([name,'unapproved PDF'])
        if p.suffix.lower() in ('.md','.py','.csv','.json','.txt','.toml','.yml','.yaml','.cff','.ps1','.bat','.html','.sh') :
            text=p.read_text(encoding='utf-8-sig',errors='replace')
            if SECRETS.search(text):findings.append([name,'possible secret pattern'])
            if name!='tools/release_gate.py' and PRIVATE.search(text):findings.append([name,'possible personal path'])
    return {'pass':not findings,'findings':findings,'scope':'File types and selected credential/path patterns only; not a complete privacy or licensing audit.'}

def atomic_json(path, value):
    fd, name = tempfile.mkstemp(prefix=path.name+'.', dir=path.parent)
    try:
        with os.fdopen(fd,'w',encoding='utf-8') as stream:
            json.dump(value,stream,indent=2,sort_keys=True);stream.flush();os.fsync(stream.fileno())
        os.replace(name,path)
    finally:
        if os.path.exists(name):os.unlink(name)


def runtime_fingerprint():
    packages=sorted((d.metadata.get('Name',''),d.version) for d in importlib.metadata.distributions())
    return hashlib.sha256(json.dumps([sys.executable,sys.version,platform.platform(),packages],sort_keys=True).encode()).hexdigest()


def junit_cases(path):
    root=ET.parse(path).getroot()
    cases=list(root.iter('testcase'))
    bad=sum(any(c.find(t) is not None for t in ('failure','error','skipped')) for c in cases)
    return cases,bad


def test_batches(root,out,env,binding,timeout=300):
    """Run small deterministic test batches, persist successful evidence; reject modified logs.

    The manifest and runtime binding is checked by run() before reuse. A timeout
    or failure is never reusable. External engines/OS state are not certified.
    """
    stage=out/'test-batches';stage.mkdir(exist_ok=True)
    paths=sorted((root/'tests').glob('test_*.py'))
    if not paths:raise ValueError('No test files')
    results=[];all_cases=[];keys=set();duplicate=False
    groups=[paths[i:i+4] for i in range(0,len(paths),4)]
    for group in groups:
        label=group[0].stem if len(group)==1 else group[0].stem+'--'+group[-1].stem
        log=stage/(label+'.log');xml=stage/(label+'.xml');marker=stage/(label+'.json')
        relative=[p.relative_to(root).as_posix() for p in group]
        identity={'binding':binding,'test_files':relative,'test_sha256':{n:sha(p) for n,p in zip(relative,group)}}
        reused=False
        if marker.is_file():
            try:
                previous=json.loads(marker.read_text(encoding='utf-8'))
                cases,bad=junit_cases(xml)
                reused=previous.get('identity')==identity and previous.get('pass') is True and previous.get('log_sha256')==sha(log) and previous.get('xml_sha256')==sha(xml) and len(cases)>0 and not bad
            except (OSError,ValueError,ET.ParseError,TypeError):reused=False
        if not reused:
            # Do not allow a failed rerun to inherit a previous successful marker/XML.
            marker.unlink(missing_ok=True);xml.unlink(missing_ok=True)
            with log.open('wb') as stream:
                try:
                    result=subprocess.run([sys.executable,'-m','pytest','-q','-p','no:cacheprovider',f'--junitxml={xml}',*relative],cwd=root,env=env,stdout=stream,stderr=subprocess.STDOUT,timeout=timeout)
                    rc=result.returncode
                except subprocess.TimeoutExpired:
                    stream.write(b'\nTEST BATCH TIMEOUT\n');rc=124
            try:cases,bad=junit_cases(xml)
            except (OSError,ET.ParseError):cases,bad=[],1
            state={'identity':identity,'pass':rc==0 and bool(cases) and bad==0,'exit_code':rc,'cases':len(cases),'failed_or_skipped':bad,'log_sha256':sha(log),'xml_sha256':sha(xml) if xml.is_file() else None}
            atomic_json(marker,state)
        else:state=previous
        for c in cases:
            key=(c.get('classname'),c.get('name'))
            duplicate |= key in keys;keys.add(key);all_cases.append(c)
        results.append({'files':identity['test_files'],'pass':state['pass'],'reused':reused,'cases':len(cases),'failed_or_skipped':bad,'exit_code':state['exit_code']})
    suite=ET.Element('testsuite',name='nilefinreports checkpointed tests',tests=str(len(all_cases)))
    for c in all_cases:suite.append(c)
    ET.ElementTree(suite).write(out/'junit.xml',encoding='utf-8',xml_declaration=True)
    failed=sum(x['failed_or_skipped'] for x in results)
    return {'pass':all(r['pass'] for r in results) and len(all_cases)>=MIN_TESTS and not duplicate,'cases':len(all_cases),'failed_or_skipped':failed,'duplicate_test_ids':duplicate,'batches':results,'evidence':'test-batches/, junit.xml'}


def run(root,out,public,expected_manifest_sha256=None,*,resume=False,test_timeout=300):

    root=root.resolve();out=out.resolve()
    if out==root or root in out.parents:raise ValueError('Output must be outside the inspected package')
    out.mkdir(parents=True,exist_ok=True)
    if any(out.iterdir()) and not resume: raise ValueError('Evidence output directory must be empty; stale evidence is not accepted')
    if resume and any(out.iterdir()) and not (out/'checkpoint.json').is_file():raise ValueError('No valid checkpoint; use a new evidence directory')
    gates={};gates['manifest']=verify(root)
    manifest_sha=sha(root/'SHA256SUMS.txt')
    source_digest=hashlib.sha256(json.dumps({n:sha(p) for n,p in files(root) if n.startswith('src/') or n=='pyproject.toml'},sort_keys=True).encode()).hexdigest()
    binding={'manifest_sha256':manifest_sha,'source_tree_sha256':source_digest,'python':sys.version,'platform':platform.platform(),'externally_supplied_manifest_hash':expected_manifest_sha256,'identity_authenticated':False}
    if expected_manifest_sha256 is not None:
        gates['expected_manifest']={'pass':expected_manifest_sha256==manifest_sha}
    missing=[name for name in REQUIRED if not (root/name).is_file() or not (root/name).stat().st_size]
    gates['documentation']={'pass':not missing,'missing':missing}
    if public:gates['public_file_audit']=public_audit(root)
    checkpoint={'manifest_sha256':manifest_sha,'source_tree_sha256':source_digest,'runtime_sha256':runtime_fingerprint(),'public':public,'expected_manifest_sha256':expected_manifest_sha256,'root':str(root)}
    marker=out/'checkpoint.json'
    if marker.exists() and json.loads(marker.read_text(encoding='utf-8'))!=checkpoint:raise ValueError('Checkpoint identity changed; use a new evidence directory')
    atomic_json(marker,checkpoint)
    if not all(g['pass'] for g in gates.values()):
        result={'scope':'Local internal acceptance only','mode':'public' if public else 'private','checks':gates,'binding':binding,'local_acceptance_pass':False,'public_prerelease_local_checks_pass':False if public else None,'stable_pass':False,'warning':'Preflight failed; package code was not executed.'}
        (out/'release-gate.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
        return result
    env={**os.environ,'PYTHONPATH':str(root/'src'),'PYTHONDONTWRITEBYTECODE':'1'}
    version=re.search(r'^version\s*=\s*"([^"]+)"', (root/'pyproject.toml').read_text(), re.MULTILINE).group(1)
    def command(args,log):
        r=subprocess.run([sys.executable,*args],cwd=root,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=300)
        (out/log).write_bytes(r.stdout)
        return r.returncode,r.stdout.decode('utf-8','replace')
    rc,txt=command(['-m','nilefinreports.cli','--version'],'version.txt')
    gates['version']={'pass':rc==0 and txt.strip()==version,'version':version}
    binding['version']=version
    gates['tests']=test_batches(root,out,env,checkpoint,test_timeout)
    with tempfile.TemporaryDirectory() as temp:
        db=Path(temp)/'global.sqlite';export=Path(temp)/'facts.csv'
        commands=[]
        for name in ('global_seed_dated.csv','rc6_verified_additions.csv','completion_additions.csv'):
            r,_=command(['-m','nilefinreports.cli','--db',str(db),'global-import',str(root/'examples'/name),'--format','csv'],f'import-{name}.txt');commands.append(r)
        r,txt=command(['-m','nilefinreports.cli','--db',str(db),'global-quality'],'quality.json');commands.append(r)
        quality=json.loads(txt) if r==0 else {}
        r,_=command(['-m','nilefinreports.cli','--db',str(db),'global-export',str(export)],'export.txt');commands.append(r)
        with sqlite3.connect(db) as c:
            ok=c.execute('PRAGMA integrity_check').fetchone()[0]=='ok' and not c.execute('PRAGMA foreign_key_check').fetchall()
        restored=Path(temp)/'restored.sqlite'
        if export.is_file():
            r,_=command(['-m','nilefinreports.cli','--db',str(restored),'global-import',str(export),'--format','csv'],'reimport.txt');commands.append(r)
        same=False
        if restored.is_file():
            with sqlite3.connect(restored) as c, sqlite3.connect(db) as original:
                same=c.execute('SELECT id FROM global_facts ORDER BY id').fetchall()==original.execute('SELECT id FROM global_facts ORDER BY id').fetchall()
        gates['sample_roundtrip']={'pass':not any(commands) and ok and quality.get('facts')==176 and quality.get('complete_companies')==4 and same,'facts':quality.get('facts'),'complete_companies':quality.get('complete_companies'),'integrity':ok,'roundtrip_fact_ids_match':same}
    # Check delivered databases without writing; not required in public source tree.
    if not public:
        details={}
        for name in ('EGX100.sqlite','Global.sqlite') + tuple(x for x in ('SEC_CompanyFacts_2021_2025.sqlite','EGX100_RESEARCH.sqlite') if (root/'data'/x).is_file()):
            p=root/'data'/name
            if not p.is_file():details[name]={'pass':False,'reason':'missing'};continue
            with sqlite3.connect(p.as_uri()+'?mode=ro',uri=True) as c:
                details[name]={'pass':c.execute('PRAGMA integrity_check').fetchone()[0]=='ok' and not c.execute('PRAGMA foreign_key_check').fetchall(),'sha256':sha(p)}
        gates['delivered_databases']={'pass':all(x['pass'] for x in details.values()),'details':details}
    gates['manifest_after_execution']=verify(root)
    gates['manifest_after_execution']['pass'] = gates['manifest_after_execution']['pass'] and sha(root/'SHA256SUMS.txt')==manifest_sha
    local=all(g['pass'] for g in gates.values())
    stable={k:'not established by this local acceptance run' for k in ('100_percent_line_and_branch_coverage','99_percent_representative_real_scan_OCR','1000_complete_real_companies','full_ixbrl_and_taxonomy_validation','live_model_and_generative_RAG','postgresql_duckdb_parquet','windows_installer_and_macos_docker_runs','current_external_security_scans_and_independent_audit','actual_publication')}
    result={'scope':'Local internal acceptance only','mode':'public' if public else 'private','checks':gates,'binding':binding,'evidence_sha256':{p.relative_to(out).as_posix():sha(p) for p in out.rglob('*') if p.is_file() and p.name!='release-gate.json'},'local_acceptance_pass':local,'public_prerelease_local_checks_pass':local if public else None,'stable_pass':False,'stable_blockers':stable,'warning':'External evidence must be reviewed independently; this tool cannot certify those checks or publish.'}
    (out/'release-gate.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    return result

def main():
    p=argparse.ArgumentParser();p.add_argument('root',type=Path);p.add_argument('--output',type=Path,required=True);p.add_argument('--private',action='store_true');p.add_argument('--stable',action='store_true');p.add_argument('--expected-manifest-sha256');p.add_argument('--resume',action='store_true');p.add_argument('--test-timeout',type=int,default=300);a=p.parse_args()
    result=run(a.root,a.output,not a.private,a.expected_manifest_sha256,resume=a.resume,test_timeout=a.test_timeout); print(json.dumps(result,indent=2))
    return 0 if result['local_acceptance_pass'] and not a.stable else 1

if __name__=='__main__':raise SystemExit(main())
