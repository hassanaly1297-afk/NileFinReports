"""Exercise installed wheel in an isolated venv, using only bundled public examples.
Writes evidence outside source; uses a real local HTTP server, not a mocked handler.
"""
import argparse,csv,hashlib,io,json,os,re,socket,subprocess,sys,tempfile,time,venv
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import build_opener,ProxyHandler,Request
from urllib.error import HTTPError,URLError


def run(wheel,out):
    wheel=Path(wheel).resolve();out=Path(out).resolve();out.mkdir(parents=True,exist_ok=True)
    if any(out.iterdir()):raise ValueError('Use a new evidence directory')
    checks={};commands=[];env={k:v for k,v in os.environ.items() if k not in ('PYTHONPATH','PYTHONHOME')};env.update(PYTHONUTF8='1',PYTHONDONTWRITEBYTECODE='1',PIP_DISABLE_PIP_VERSION_CHECK='1')
    result={'wheel':wheel.name,'sha256':hashlib.sha256(wheel.read_bytes()).hexdigest(),'checks':checks,'commands':commands,'pass':False,'scope':'Installed wheel, real HTTP, synthetic registry and bundled public financial sample; not an independent browser or security audit.'}
    try:
        with tempfile.TemporaryDirectory(prefix='nilefin-install-') as tmp:
            work=Path(tmp);venv.EnvBuilder(with_pip=True).create(work/'venv')
            py=work/'venv'/('Scripts/python.exe' if os.name=='nt' else 'bin/python')
            cli=[str(py),'-I','-m','nilefinreports.cli']
            def cmd(label,args):
                r=subprocess.run(args,cwd=work,env=env,text=True,encoding='utf-8',stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=120)
                (out/f'{label}.txt').write_text(r.stdout,encoding='utf-8');commands.append({'step':label,'exit_code':r.returncode})
                if r.returncode:raise RuntimeError(f'{label} failed; see its log')
                return r.stdout
            def check(label,condition):
                checks[label]=bool(condition)
                if not condition:raise RuntimeError(f'{label} failed')
            cmd('install',[str(py),'-I','-m','pip','install','--no-index','--no-deps',str(wheel)])
            cmd('pip-check',[str(py),'-I','-m','pip','check'])
            version=cmd('version',cli+['--version']).strip();check('installed_version',version in wheel.name)
            clean=work/'empty';demo=work/'demo';cmd('empty-workspace',cli+['workspace',str(clean),'--init-only']);cmd('demo-workspace',cli+['workspace',str(demo),'--demo','--init-only'])
            gdb=demo/'global.sqlite';db=demo/'reports.sqlite'
            check('empty_db',json.loads(cmd('empty-summary',cli+['--db',str(clean/'global.sqlite'),'global-summary']))['facts']==0)
            check('demo_data',json.loads(cmd('demo-summary',cli+['--db',str(gdb),'global-summary']))['facts']==176)
            # Import a separately labelled synthetic user record via canonical CSV.
            exported=work/'sample.csv';cmd('export-original',cli+['--db',str(gdb),'global-export',str(exported)])
            with exported.open(encoding='utf-8-sig',newline='') as f:r=next(csv.DictReader(f))
            r.update(entity_id='TEST:NEW',name='Synthetic user company',country='XX',market='TEST',ticker='USERFIN',taxonomy='test-only',concept='revenue',unit='USD',start='2024-01-01',end='2024-12-31',filed='2025-01-31',form='TEST',scope='consolidated',accession='test-user-filing',value='250',source='https://example.org/synthetic',locator='Synthetic row',status='structured_candidate')
            user=work/'user.csv'
            with user.open('w',encoding='utf-8',newline='') as f:w=csv.DictWriter(f,fieldnames=list(r));w.writeheader();w.writerow(r)
            args=cli+['--db',str(gdb),'global-import',str(user),'--format','csv']
            check('csv_import',json.loads(cmd('user-import',args))['inserted']==1)
            check('csv_idempotence',json.loads(cmd('user-reimport',args))['inserted']==0)
            opener=build_opener(ProxyHandler({}))
            with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
            base=f'http://127.0.0.1:{port}'
            def request(path,data=None,headers=None):
                req=Request(base+path,data=urlencode(data).encode() if data is not None else None,headers=headers or {})
                with opener.open(req,timeout=10) as response:return response.read().decode('utf-8-sig')
            def start(log):
                stream=(out/log).open('wb')
                proc=subprocess.Popen(cli+['workspace',str(demo),'--port',str(port)],cwd=work,env=env,stdout=stream,stderr=subprocess.STDOUT)
                stream.close()
                for _ in range(100):
                    if proc.poll() is not None:break
                    try:return proc,request('/')
                    except (OSError,URLError):time.sleep(.1)
                proc.terminate();proc.wait(timeout=10);raise RuntimeError('Installed dashboard did not start')
            def stop(proc):
                proc.terminate()
                try:proc.wait(timeout=10)
                except subprocess.TimeoutExpired:proc.kill();proc.wait()
            proc,page=start('dashboard-first.log')
            try:
                check('dashboard_start','NileFinReports' in page and '/global?' in page and '/cells' in page)
                token=re.search(r'name="csrf" value="([a-f0-9]+)"',page).group(1)
                request('/company',{'csrf':token,'ticker':'NEW','ar':'Synthetic Arabic name','en':'Synthetic English name'})
                report={'csrf':token,'ticker':'NEW','year':'2025','kind':'consolidated','url':'https://example.org/test-report.pdf','source':'Synthetic test'}
                request('/report',report)
                request('/review',{**report,'status':'reviewed','note':'Synthetic workflow, not an actual filing'})
                coverage=json.loads(request('/api/coverage?start=2025&end=2025'))
                check('registry_add_review',any(x['ticker']=='NEW' and x['status']=='reviewed' for x in coverage))
                page=request('/ratios',{'csrf':token,'assets':'100','liabilities':'60','equity':'40','revenue':'250','net_income':'25'})
                check('ratio_in_ui','Calculated ratios' in page and '10.00%' in page and 'Balance sheet difference' in page and '0.00' in page and '<pre>' not in page)
                check('global_search',len(json.loads(request('/api/global?entity=USERFIN'))['facts'])==1)
                check('point_in_time',not json.loads(request('/api/global?entity=USERFIN&as_of=2024-01-01'))['facts'])
                check('arabic_rtl','dir="rtl"' in request('/global?lang=ar&entity=USERFIN'))
                check('review_view','Financial cell review' in request('/cells'))
                check('csv_export',len(list(csv.DictReader(io.StringIO(request('/global.csv?entity=USERFIN')))))==1)
                try:request('/company',{'csrf':'invalid','ticker':'BLOCK','ar':'X','en':'X'})
                except HTTPError as e:check('csrf_rejected',e.code==403)
                else:check('csrf_rejected',False)
                try:request('/',headers={'Host':'not-local.example'})
                except HTTPError as e:check('host_rejected',e.code==403)
                else:check('host_rejected',False)
            finally:stop(proc)
            proc,page=start('dashboard-restart.log')
            try:check('restart_persistence',any(x['ticker']=='NEW' and x['status']=='reviewed' for x in json.loads(request('/api/coverage?start=2025&end=2025'))) and len(json.loads(request('/api/global?entity=USERFIN'))['facts'])==1)
            finally:stop(proc)
            for name,kind in [('reports.sqlite','registry'),('global.sqlite','global'),('cell-reviews.sqlite','review')]:
                backup=work/f'backup-{name}';restore=work/f'restore-{name}'
                cmd('backup-'+kind,cli+['copy-db',str(demo/name),str(backup),'--kind',kind]);cmd('restore-'+kind,cli+['copy-db',str(backup),str(restore),'--kind',kind])
            check('restored_global_count',json.loads(cmd('restored-summary',cli+['--db',str(work/'restore-global.sqlite'),'global-summary']))['facts']==177)
            check('restored_registry_count',json.loads(cmd('restored-coverage',cli+['--db',str(work/'restore-reports.sqlite'),'coverage','--start','2025','--end','2025']))['reviewed']==1)
            result['version']=version;result['pass']=all(checks.values())
    except Exception as exc:result['error']=f'{type(exc).__name__}: {exc}'
    (out/'installed-smoke.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    return result

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('wheel',type=Path);p.add_argument('--output',type=Path,required=True);a=p.parse_args();r=run(a.wheel,a.output);print(json.dumps(r,indent=2));raise SystemExit(0 if r['pass'] else 1)
