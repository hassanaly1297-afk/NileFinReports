"""Measure the Linux cell worker in memory, respecting its no-file-open policy.

Run after normal coverage and measure_completion_coverage.py. Uses locally
installed fonts and a synthetic PDF only; real research documents are not bundled.
"""
import base64
import glob
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import coverage
from PIL import Image, ImageDraw, ImageFont
ROOT=Path(__file__).resolve().parents[1]
CHILD='''import coverage,base64,json,sys,sqlite3.dump,zlib
from nilefinreports.cell_pdf import worker
cov=coverage.Coverage(data_file=None,branch=True,config_file=False,source=['nilefinreports'])
cov.start()
try:
    result=worker(json.loads(sys.argv[1]),180,sys.argv[2]=="preview"); error=None
except Exception as exc:
    result=None; error=str(exc)
cov.stop()
print(json.dumps({'result':result,'error':error,'coverage':base64.b64encode(cov.get_data().dumps()).decode()}))'''

def main():
    fonts=glob.glob('/usr/share/fonts/truetype/noto/NotoNaskhArabic-Regular.ttf')
    if not fonts:raise RuntimeError('Install Noto Naskh Arabic locally for this benchmark')
    env={k:v for k,v in os.environ.items() if not k.startswith('COVERAGE_')}
    env.update(PYTHONPATH=str(ROOT/'src'),OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1',OMP_THREAD_LIMIT='1')
    parent=coverage.Coverage(data_file=str(ROOT/'.coverage'),branch=True,config_file=str(ROOT/'pyproject.toml'));parent.load()
    (ROOT/'qa').mkdir(exist_ok=True)
    ref={'page':1,'field':'assets','period':'2025','bbox':[.1,.2,.45,.3]}
    with tempfile.TemporaryDirectory() as folder:
        p=Path(folder)/'synthetic.pdf'
        with Image.new('RGB',(1000,1000),'white') as image:
            font=ImageFont.truetype(fonts[0],48);draw=ImageDraw.Draw(image)
            for i,c in enumerate('١٢٣٤٥٦'):draw.text((115+i*48,202),c,font=font,fill='black')
            image.save(p,'PDF',resolution=180)
        report={}
        for name,raw,region in [('valid',p.read_bytes(),ref),('preview',p.read_bytes(),ref),('missing_page',p.read_bytes(),{**ref,'page':2}),('corrupt',b'%PDF-1.7\nnot a pdf',ref)]:
            proc=subprocess.run([sys.executable,'-c',CHILD,json.dumps([region]),name],input=raw,capture_output=True,check=True,timeout=180,env=env,cwd=ROOT)
            data=json.loads(proc.stdout);measured=coverage.CoverageData(no_disk=True);measured.loads(base64.b64decode(data.pop('coverage')));parent.get_data().update(measured);report[name]=data
        assert report['valid']['result']['cells'][0]['glyph_candidate']=='123456'
        assert report['missing_page']['error']=='Selected page does not exist' and report['corrupt']['error']
    parent.save();parent.json_report(outfile=str(ROOT/'qa/cell-coverage-combined.json'));parent.xml_report(outfile=str(ROOT/'qa/cell-coverage-combined.xml'))
    (ROOT/'qa/cell-worker-coverage.json').write_text(json.dumps(report,ensure_ascii=False,indent=2));parent.report()

if __name__=='__main__':main()
