"""Re-score unchanged historical synthetic fixtures against their recorded references."""
import json
from pathlib import Path
from nilefinreports import ocr
root=Path(__file__).resolve().parents[1]
reference=json.loads((root/'tests/fixtures/ocr-reference.json').read_text())
out={'scope':'Historical synthetic fixtures, not an independent real-financial-PDF benchmark','real_financial_reports_tested':0}
for name,filename in [('legacy_synthetic_tuned','synthetic_scan.pdf'),('separate_synthetic_stress','stress_scan.pdf')]:
    expected=reference[name]['rows']; report=ocr.extract(root/'tests/fixtures'/filename,max(r['page'] for r in expected),'eng+ara',250,trusted=True)
    rows=[]
    for ref in expected:
        observed=[r['number_tokens'] for r in report['candidates'] if r['page']==ref['page'] and r['field']==ref['field']]
        rows.append({'page':ref['page'],'field':ref['field'],'expected':ref['expected'],'observed':observed,'exact':observed==[ref['expected']]})
    out[name]={'sha256':report['sha256'],'same_fixture_as_rc3':report['sha256']==reference[name]['sha256'],'rows':rows,'total':len(rows),'correct':sum(r['exact'] for r in rows),'missing':sum(not r['observed'] for r in rows),'wrong_or_ambiguous':sum(bool(r['observed']) and not r['exact'] for r in rows),'network_denied':report['network_denied']}
print(json.dumps(out,ensure_ascii=False,indent=2))
