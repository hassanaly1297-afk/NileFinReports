"""Generate local environment inventory and lightweight AST checks (not a vulnerability scanner)."""
import ast,hashlib,importlib.metadata as m,json,platform,re,shutil,sys
from pathlib import Path
from datetime import datetime,timezone

ROOT=Path(__file__).resolve().parents[1]
import argparse
p=argparse.ArgumentParser();p.add_argument('--output',type=Path,default=ROOT/'qa');args=p.parse_args();qa=args.output;qa.mkdir(parents=True,exist_ok=True)
components=[]
for name in ['pypdf','pypdfium2','Pillow','pdfplumber','openpyxl','reportlab','pytest','pytest-cov','coverage','setuptools','defusedxml','lxml','numpy']:
    try:
        d=m.distribution(name); meta=d.metadata
        components.append({'type':'library','name':meta['Name'],'version':d.version,'purl':f'pkg:pypi/{meta["Name"].lower() }@{d.version}',
            'licenses':[{'license':{'name':meta.get('License-Expression') or (meta.get('License') or 'UNKNOWN')[:200]}}]})
    except m.PackageNotFoundError: pass
# Traverse installed dependency metadata, including test tooling; no package install or internet.
from packaging.requirements import Requirement
seen={c['name'].lower().replace('_','-') for c in components}; i=0
while i<len(components):
    c=components[i]; i+=1
    try: reqs=m.requires(c['name']) or []
    except m.PackageNotFoundError: continue
    for raw in reqs:
        req=Requirement(raw)
        if req.marker and not req.marker.evaluate({'extra':''}): continue
        key=req.name.lower().replace('_','-')
        if key in seen: continue
        try: d=m.distribution(req.name)
        except m.PackageNotFoundError: continue
        seen.add(key); meta=d.metadata
        components.append({'type':'library','name':meta['Name'],'version':d.version,'purl':f'pkg:pypi/{key}@{d.version}',
            'licenses':[{'license':{'name':meta.get('License-Expression') or (meta.get('License') or 'UNKNOWN')[:200]}}]})
(qa/'sbom.cdx.json').write_text(json.dumps({'bomFormat':'CycloneDX','specVersion':'1.5','version':1,'metadata':{'timestamp':datetime.now(timezone.utc).isoformat(),'component':{'type':'application','name':'nilefinreports','version':'2.0.0rc15'}},'components':components},indent=2),encoding='utf-8')
findings=[]; files=[]
for p in sorted((ROOT/'src').rglob('*.py')):
    src=p.read_text(encoding='utf-8');tree=ast.parse(src);files.append({'file':str(p.relative_to(ROOT)),'sha256':hashlib.sha256(p.read_bytes()).hexdigest()})
    for node in ast.walk(tree):
        if isinstance(node,ast.Call):
            if isinstance(node.func,ast.Name) and node.func.id in ('eval','exec'):findings.append([p.name,node.lineno,'dynamic code execution'])
            if any(k.arg=='shell' and isinstance(k.value,ast.Constant) and k.value.value is True for k in node.keywords):findings.append([p.name,node.lineno,'shell=True'])
    for n,line in enumerate(src.splitlines(),1):
        if re.search(r'\bsk-(?:proj-)?[A-Za-z0-9_-]{20,}',line): findings.append([p.name,n,'possible hard-coded API key'])
(qa/'local-static.json').write_text(json.dumps({'scope':'src/*.py; only eval/exec, shell=True, apparent OpenAI secrets; NOT CVE scan or penetration test','files':files,'findings':findings,'available_tools':{n:bool(shutil.which(n)) for n in ['bandit','pip-audit','semgrep','docker','ollama','tesseract']},'platform':platform.platform(),'python':sys.version},indent=2),encoding='utf-8')
