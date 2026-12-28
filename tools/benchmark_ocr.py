"""Regression on legacy synthetic scan; separate non-tuned synthetic stress cases."""
import json,tempfile
from pathlib import Path
from nilefinreports import ocr
ROOT=Path(__file__).resolve().parents[1]
(ROOT/'qa').mkdir(exist_ok=True)
legacy=[(1,'assets',['1,250','1,000']),(1,'liabilities',['750']),(1,'equity',['500']),(1,'net_income',['120']),(2,'assets',['1250']),(2,'liabilities',['750']),(2,'equity',['500']),(2,'net_income',['120'])]
def score(result,expected):
    rows=[]
    for page,field,tokens in expected:
        observed=[r['number_tokens'] for r in result['candidates'] if r['page']==page and r['field']==field]
        rows.append({'page':page,'field':field,'expected':tokens,'observed':observed,'exact':observed==[tokens]})
    return {'rows':rows,'exact_rows':sum(r['exact'] for r in rows),'total_rows':len(rows),'sha256':result['sha256']}
result=ocr.extract(ROOT/'tests/fixtures/synthetic_scan.pdf',2,'eng+ara',250,trusted=True)
report={'legacy_synthetic_tuned':score(result,legacy),'real_pdf_ocr':{'tested':0,'reason':'PDF bytes could not be downloaded in local execution environment; web cover inspection is not OCR validation.'}}
# Reuse historical independently generated stress fixture, preserving ground
# truth and preventing a change of renderer from tuning the test input.
expected=[]
for i,values in enumerate(([['83,219.50'],['(4,875)'],['78,344.50'],['−920.25']],
                           [['9876'],['3210'],['6666'],['456']],
                           [['9876'],['3210'],['6666'],['456']]),1):
    expected.extend((i,f,v) for f,v in zip(['assets','liabilities','equity','net_income'],values))
out=ROOT/'tests/fixtures/stress_scan.pdf'
report['separate_synthetic_stress']=score(ocr.extract(out,3,'eng+ara',250,trusted=True),expected)
(ROOT/'qa/ocr-accuracy-v2.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
print({k:(v.get('exact_rows'),v.get('total_rows')) for k,v in report.items()})
