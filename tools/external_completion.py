"""User-run completion launcher. No publication, credentials in logs, or default downloads."""
import argparse
import hashlib
import importlib.util
import json
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path
import webbrowser

SOURCES={'sec':'https://www.sec.gov/Archives/edgar/daily-index/xbrl/companyfacts.zip','fsds':'https://www.sec.gov/data-research/sec-markets-data/financial-statement-data-sets','snapshot':'https://zenodo.org/records/22832210'}

def diagnostics():
    return {'platform':platform.platform(),'python':sys.version,'modules':{x:importlib.util.find_spec(x) is not None for x in ('nilefinreports','pypdfium2','numpy','arelle','duckdb','pyarrow','psycopg','pytest','coverage')},'commands':{x:bool(shutil.which(x)) for x in ('tesseract','docker','ollama','bandit','semgrep','pip-audit','git','gh')},'sources':SOURCES,'warning':'Presence is not functional acceptance; no remote tests run by diagnostics.'}

def choose_file():
    import tkinter as tk
    from tkinter import filedialog
    win=tk.Tk();win.withdraw()
    try:return filedialog.askopenfilename(title='Select local SEC ZIP or SequelSEC CSV.gz',filetypes=[('Data archive','*.zip *.gz *.csv'),('All files','*')])
    finally:win.destroy()

def check_root(root):
    root=Path(root).resolve()
    if not (root/'pyproject.toml').is_file() or not (root/'src/nilefinreports').is_dir():raise ValueError('Point --root to the extracted GitHub source folder')
    return root

def source_command(root, *args):
    # Isolated interpreter prevents an older installed copy or PYTHONPATH from
    # taking priority over the exact source selected by the user.
    script="import runpy,sys; sys.path.insert(0,sys.argv.pop(1)); runpy.run_module('nilefinreports.cli',run_name='__main__')"
    return [sys.executable,'-I','-c',script,str(root/'src'),*args]


def source_identity(root):
    h=hashlib.sha256()
    for file in sorted((root/'src'/'nilefinreports').glob('*.py')):
        h.update(file.name.encode()+b'\0'+file.read_bytes()+b'\0')
    h.update((root/'pyproject.toml').read_bytes())
    return h.hexdigest()


def run_logged(cmd,root,out,label):
    out.mkdir(parents=True,exist_ok=True)
    target=out/(label+'.log')
    with target.open('x',encoding='utf-8') as stream:
        p=subprocess.run(cmd,cwd=root,stdout=stream,stderr=subprocess.STDOUT,check=False)
    return {'command':label,'exit_code':p.returncode,'log':str(target),'sha256':hashlib.sha256(target.read_bytes()).hexdigest()}

def consent(action,yes):
    if not yes and input(action+' [type YES to proceed] ').strip()!='YES':raise ValueError('Cancelled; no action taken')

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',type=Path,default=Path.cwd());p.add_argument('--output',type=Path,default=Path('external-evidence'));p.add_argument('--yes',action='store_true',help='Explicitly consent to selected action; never publishes')
    s=p.add_subparsers(dest='action',required=True)
    s.add_parser('doctor');a=s.add_parser('source');a.add_argument('source',choices=SOURCES)
    a=s.add_parser('import');a.add_argument('--file',type=Path);a.add_argument('--format',choices=('sec','snapshot','fsds'),required=True);a.add_argument('--db',type=Path,required=True);a.add_argument('--batch',type=int,default=100);a.add_argument('--start',type=int,default=2021);a.add_argument('--end',type=int,default=2025)
    s.add_parser('install');s.add_parser('test');s.add_parser('security');s.add_parser('windows');s.add_parser('docker');s.add_parser('advanced-deps')
    args=p.parse_args(argv)
    if args.action=='doctor':print(json.dumps(diagnostics(),indent=2));return 0
    if args.action=='source':
        consent('Open the official source in your browser. Downloads may be large.',args.yes);print(SOURCES[args.source]);return 0 if webbrowser.open(SOURCES[args.source]) else 1
    root=check_root(args.root);out=args.output.resolve()
    if out==root or root in out.parents:raise ValueError('Evidence folder must be outside source folder')
    if out.exists() and any(out.iterdir()):raise ValueError('Use a new empty evidence directory for each run')
    py=sys.executable; commands=[]
    if args.action=='import':
        f=args.file or choose_file()
        if not f:raise ValueError('No file selected')
        f=Path(f).resolve(); db=args.db.resolve()
        if not f.is_file():raise ValueError('Data file not found')
        consent(f'Import {f.name} ({f.stat().st_size:,} bytes) into {db.name}; requires disk space, no upload',args.yes)
        if db==f or root==db or root in db.parents:raise ValueError('Select a database outside source, distinct from input archive')
        prefix=source_command(root,'--db',str(db))
        if args.format=='sec':commands=[('import-sec',prefix+['global-sec-resume',str(f),'--max-companies',str(args.batch),'--start',str(args.start),'--end',str(args.end)])]
        elif args.format=='snapshot':commands=[('import-snapshot',prefix+['global-snapshot-import',str(f)])]
        else:commands=[('import-fsds',prefix+['global-import',str(f),'--format','sec-fsds'])]
        if args.format!='snapshot':commands.append(('quality',prefix+['global-quality','--start',str(args.start),'--end',str(args.end)]))
    elif args.action=='install':
        if sys.prefix==sys.base_prefix:raise ValueError('Activate a project virtual environment first; do not install into system Python')
        consent('Install project and dev dependencies from configured package index into current Python environment',args.yes);commands=[('install',[py,'-m','pip','install',str(root)+'[dev]'])]
    elif args.action=='advanced-deps':
        if sys.prefix==sys.base_prefix:raise ValueError('Activate a project virtual environment first')
        consent('Install OPTIONAL investigation packages (potentially large); does not establish integration',args.yes);commands=[('advanced-deps',[py,'-m','pip','install','arelle-release','duckdb','pyarrow','psycopg[binary]','docling'])]
    elif args.action=='test':commands=[('tests',[py,'-m','pytest','-q','-p','no:cacheprovider',f'--junitxml={out/"junit.xml"}'])]
    elif args.action=='security':
        consent('Run installed scanners; vulnerability databases may require internet',args.yes);commands=[('bandit',[py,'-m','bandit','-r','src','-ll']),('pip-audit',[py,'-m','pip_audit']),('semgrep',['semgrep','scan','--config','p/python','--error','src'])]
    elif args.action=='windows':
        if os.name!='nt':raise ValueError('Windows runner required')
        consent('Build unsigned Windows portable with dependency installation',args.yes);commands=[('windows',['powershell','-NoProfile','-File',str(root/'BUILD_WINDOWS_EXE.ps1'),'-PythonExe',py])]
    elif args.action=='docker':
        consent('Build Docker image (may download layers); run isolated smoke',args.yes);commands=[('docker-build',['docker','build','-t','nilefinreports:local',str(root)]),('docker-version',['docker','run','--rm','nilefinreports:local','--version'])]
    results=[]
    for label,cmd in commands:
        try:r=run_logged(cmd,root,out,label)
        except OSError as e:r={'command':label,'exit_code':127,'error':type(e).__name__}
        results.append(r);print(json.dumps(r));
        if r['exit_code']!=0 and args.action!='security':break
    if args.action=='import' and args.format=='snapshot' and results and results[-1]['exit_code']==0:
        digest=json.loads((out/'import-snapshot.log').read_text())['digest']
        r=run_logged(prefix+['global-snapshot-quality',digest,'--start',str(args.start),'--end',str(args.end)],root,out,'snapshot-quality')
        results.append(r);print(json.dumps(r))
    out.mkdir(parents=True,exist_ok=True)
    with (out/'run.json').open('x',encoding='utf-8') as f:json.dump({'results':results,'platform':platform.platform(),'source_tree_sha256':source_identity(root),'warning':'Self-run logs, not independent attestation or Stable approval.'},f,indent=2)
    return 0 if all(r['exit_code']==0 for r in results) else 1

if __name__=='__main__':
    try:raise SystemExit(main())
    except (ValueError,OSError) as e:print(str(e),file=sys.stderr);raise SystemExit(2)
