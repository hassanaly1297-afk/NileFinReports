"""Collect actual restricted-worker coverage in RAM without allowing filesystem opens."""
import base64, io, json, os, subprocess, sys
from pathlib import Path
import coverage
from nilefinreports import pdfwriter as canvas
ROOT=Path(__file__).resolve().parents[1]
(ROOT/'qa').mkdir(exist_ok=True)
CHILD='''import coverage,base64,json,sys,sqlite3.dump,zlib
from nilefinreports.secure_pdf import worker
cov=coverage.Coverage(data_file=None,branch=True,config_file=False,source=['nilefinreports'])
cov.start()
try:
    result=worker(int(sys.argv[1]),int(sys.argv[2]),sys.argv[3]); error=None
except Exception as exc:
    result=None; error=str(exc)
cov.stop()
print(json.dumps({'result':result,'error':error,'coverage':base64.b64encode(cov.get_data().dumps()).decode()}))'''
ref=json.loads((ROOT/'tests/fixtures/ocr-reference.json').read_text())
parent=coverage.Coverage(data_file=str(ROOT/'.coverage'),branch=True,config_file=str(ROOT/'pyproject.toml'))
parent.load()
report={'scope':'Actual restricted worker with in-memory instrumentation; unchanged synthetic fixtures, no real scan benchmark','real_financial_reports_tested':0}
env=dict(os.environ); env['PYTHONPATH']=str(ROOT/'src')
for k in list(env):
    if k.startswith('COVERAGE_'): env.pop(k)
stream=io.BytesIO();c=canvas.Canvas(stream);c.drawString(50,750,'Total assets 1000');c.save()
cases=[('legacy_synthetic_tuned',(ROOT/'tests/fixtures/synthetic_scan.pdf').read_bytes(),2,250,'eng+ara'),('separate_synthetic_stress',(ROOT/'tests/fixtures/stress_scan.pdf').read_bytes(),3,250,'eng+ara'),('native',stream.getvalue(),1,200,'eng'),('corrupt',b'%PDF-1.7\nnot a valid pdf',1,200,'eng')]
for name,raw,pages,dpi,lang in cases:
    p=subprocess.run([sys.executable,'-c',CHILD,str(pages),str(dpi),lang],input=raw,capture_output=True,check=True,timeout=180,env=env,cwd=ROOT)
    data=json.loads(p.stdout); measured=coverage.CoverageData(no_disk=True); measured.loads(base64.b64decode(data.pop('coverage')));parent.get_data().update(measured)
    result=data['result']
    if name in ref:
        assert result['sha256']==ref[name]['sha256']; rows=[]
        for expected in ref[name]['rows']:
            found=[r['number_tokens'] for r in result['candidates'] if r['page']==expected['page'] and r['field']==expected['field']]
            rows.append({**expected,'observed':found,'exact':found==[expected['expected']]})
        report[name]={'sha256':result['sha256'],'rows':rows,'total':len(rows),'correct':sum(r['exact'] for r in rows),'missing':sum(not r['observed'] for r in rows),'wrong_or_ambiguous':sum(bool(r['observed']) and not r['exact'] for r in rows),'restricted_worker':result['restricted_worker']}
    else: report[name]=data
parent.save(); parent.json_report(outfile=str(ROOT/'qa/completion-coverage.json'));parent.xml_report(outfile=str(ROOT/'qa/completion-coverage.xml'))
(ROOT/'qa/completion-restricted-ocr.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
print(json.dumps({k:{'correct':v['correct'],'total':v['total']} for k,v in report.items() if isinstance(v,dict) and 'correct' in v}));parent.report()
