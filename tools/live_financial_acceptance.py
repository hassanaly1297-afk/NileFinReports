"""Opt-in official public-source regression checks; no mocks or PDF redistribution.

All reports below are known development examples, not an independent accuracy
sample. Count candidate recall separately from verified cell-level accuracy.
Local input mode exercises extraction and ingestion only, not application
network discovery/download; the default mode exercises application transports.
"""
import argparse
import json
import tempfile
from pathlib import Path
from decimal import Decimal

from nilefinreports import network, analysis, core, report_library, ocr
from nilefinreports.recognition import decimal_token

SOURCES=(
    ('JUFO','https://www.juhayna.com/annual-reports/'),
    ('JUFO_AR','https://www.juhayna.com/ar/annual-reports/'),
    ('ETEL','https://ir.te.eg/en/FinancialInformation/AnnualReports'),
)
REPORTS=(
    dict(id='JUFO-2024-consolidated',filename='jufo.pdf',page=18,scope='consolidated',unit='millions',
         url='https://www.juhayna.com/app/uploads/2025/11/1749998054_758_24152833_jufoar24englishfinal.pdf',
         values=dict(revenue=['24303','15536'],gross_profit=['7390','3610'],net_income=['2735','1021']),
         chronological_order='prior,current',native_expected=True),
    dict(id='ETEL-2024-consolidated',filename='etel-c.pdf',page=6,printed_page=2,scope='consolidated',unit='thousands',
         url='https://ir.te.eg/IRMedia/Financial_Information/EAS_Consolidated_Statement/2025/EAS_Consolidated_Statement7a64a1df-6064-45ee-9b5c-544641710870.pdf',
         values=dict(revenue=['82036929','56679153'],gross_profit=['30794967','22389172'],net_income=['10111328','11720625']),
         chronological_order='current,prior',native_expected=False),
    dict(id='ETEL-2024-standalone',filename='etel-s.pdf',page=6,printed_page=2,scope='standalone',unit='thousands',
         url='https://ir.te.eg/IRMedia/Financial_Information/EAS_Standalone_Statement/2025/EAS_Standalone_Statementf99fbd8b-8c36-42be-af63-fb6cd99d403f.pdf',
         values=dict(revenue=['60934196','43697048'],gross_profit=['18661263','15284117'],net_income=['2786525','6983818']),
         chronological_order='current,prior',native_expected=False),
)


def score(rows,report):
    expected={f:{Decimal(v) for v in vals} for f,vals in report['values'].items()}
    observed={f:set() for f in expected}
    relevant=[]
    for row in rows:
        if row.get('page')!=report['page'] or row.get('field') not in observed:continue
        relevant.append(row)
        for token in row.get('number_tokens',[]):
            try:observed[row['field']].add(Decimal(decimal_token(token)))
            except (ValueError,ArithmeticError):pass
    total=sum(map(len,expected.values()))
    exact=sum(len(observed[f]&expected[f]) for f in expected)
    extras={f:sorted(map(str,observed[f]-expected[f])) for f in expected}
    order={}
    for f,values in report['values'].items():
        target=list(map(Decimal,values if report['chronological_order']=='current,prior' else reversed(values)))
        for row in relevant:
            if row['field']!=f:continue
            try:observed_order=list(map(lambda t:Decimal(decimal_token(t)),row['number_tokens']))
            except (ValueError,ArithmeticError):continue
            if observed_order==target:break
        else:
            order[f]=False
            continue
        order[f]=True
    return dict(expected_count=total,exact_candidate_count=exact,non_reference_candidates=extras,
                all_candidates_require_review=bool(relevant) and all(r.get('status')=='candidate' for r in relevant),
                physical_order_matches=order,pre_tax_rows=[r['line'] for r in relevant if analysis.pre_tax_label(r['line'])],
                candidates=relevant)


def run(output,local_dir=None):
    evidence={'method':'Development regression candidate recall; NOT independent OCR acceptance.',
              'transport':'local explicitly supplied PDFs; app network NOT VERIFIED' if local_dir else 'application network downloader',
              'sources':[],'reports':[]}
    with tempfile.TemporaryDirectory() as temp:
        base=Path(temp);managed=base/'imported-reports';managed.mkdir()
        if not local_dir:
            for ticker,url in SOURCES:
                item={'ticker':ticker,'page':url}
                try:
                    links=network.discover(url)
                    item.update(candidate_count=len(links),candidates=links[:20])
                    pdfs=[x for x in links if x['direct_pdf_hint']]
                    if pdfs:item['first_pdf_download']=network.download_pdf(pdfs[0]['url'],base/(ticker+'-first.pdf'))
                except Exception as exc:item['error']=f'{type(exc).__name__}: {exc}'
                evidence['sources'].append(item)
        with core.database(base/'registry.sqlite') as con:
            for report in REPORTS:
                item={'reference':{**report,'currency':'EGP','year':2024,'prior_year':2023},
                      'verification_scope':'candidate presence and physical order only; identity, period, scope and units are reference metadata, not inferred approval'}
                try:
                    p=(Path(local_dir) if local_dir else base)/report['filename']
                    download=core.inspect_pdf(p) if local_dir else network.download_pdf(report['url'],p)
                    item['download']=download
                    digest=report_library.import_pdf(con,managed,report['id']+'.pdf',p.read_bytes(),report['url'])
                    item['imported_digest_matches']=digest==download['sha256']
                    item['identity_status']=con.execute('SELECT status FROM local_documents WHERE sha256=?',(digest,)).fetchone()[0]
                    native=analysis.extract_pdf(p,1,trusted=True,start_page=report['page'])
                    scanned=ocr.extract(p,1,'eng',200,trusted=True,hybrid=False,start_page=report['page'])
                    item['native']=score(native['candidates'],report)
                    item['ocr']=score(scanned['candidates'],report)
                    item['total_pages']=scanned['total_pages'];item['pages_ocr_tested']=scanned['pages_processed']
                    # Independent financial check on visually referenced values,
                    # not evidence of automatic selection of values or periods.
                    current={f:v[0] for f,v in report['values'].items()}
                    item['independent_net_margin']=str(Decimal(current['net_income'])/Decimal(current['revenue']))
                    item['application_net_margin']=analysis.ratios(current)['net_margin']
                    item['ratio_match']=item['independent_net_margin']==item['application_net_margin']
                except Exception as exc:item['error']=f'{type(exc).__name__}: {exc}'
                evidence['reports'].append(item)
    def passes(item):
        if item.get('error') or not item.get('imported_digest_matches') or not item.get('ratio_match'):return False
        def perfect(key):
            row=item.get(key,{})
            return (row.get('expected_count')==6 and row.get('exact_candidate_count')==6 and
                    row.get('all_candidates_require_review') and not any(row['non_reference_candidates'].values()) and
                    not row['pre_tax_rows'] and all(row['physical_order_matches'].values()))
        return perfect('ocr') and (not item['reference']['native_expected'] or perfect('native'))
    evidence['regression_pass']=len(evidence['reports'])==len(REPORTS) and all(passes(i) for i in evidence['reports'])
    evidence['application_network_pass']=None if local_dir else len(evidence['sources'])==len(SOURCES) and all(
        'error' not in x and x.get('candidate_count',0)>0 for x in evidence['sources']) and all('error' not in i for i in evidence['reports'])
    Path(output).write_text(json.dumps(evidence,ensure_ascii=False,indent=2),encoding='utf-8')
    return 0 if evidence['regression_pass'] and (local_dir or evidence['application_network_pass']) else 1


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('output')
    parser.add_argument('--local-dir',type=Path,help='Use separately obtained source PDFs; does not verify application network.')
    args=parser.parse_args();raise SystemExit(run(args.output,args.local_dir))
