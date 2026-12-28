"""Opt-in real public-source checks; no mocks or report redistribution.

Ground truth is frozen before execution from Juhayna 2024 English annual
report, printed page 18, group consolidated performance (EGP millions).
Candidate recall is not cell-level extraction accuracy.
"""
import json
import sys
import tempfile
from pathlib import Path
from decimal import Decimal
from nilefinreports import network, analysis, page_batches

SOURCES = (
    ('JUFO','https://www.juhayna.com/annual-reports/'),
    ('JUFO_AR','https://www.juhayna.com/ar/annual-reports/'),
    ('ETEL','https://ir.te.eg/en/FinancialInformation/AnnualReports'),
)
JUFO = 'https://www.juhayna.com/app/uploads/2025/11/1749998054_758_24152833_jufoar24englishfinal.pdf'
EXPECTED = {'revenue':'24303','gross_profit':'7390','net_income':'2735'}


def main(output):
    evidence={'sources':[], 'downloads':[], 'ground_truth':{'url':JUFO,'printed_page':18,'currency':'EGP','unit':'millions','values':EXPECTED}}
    with tempfile.TemporaryDirectory() as temp:
        for ticker, url in SOURCES:
            item={'ticker':ticker,'page':url}
            try:
                links=network.discover(url)
                item.update(candidate_count=len(links), candidates=links[:20])
                # At most one explicit PDF per company page; not verified identity.
                pdfs=[x for x in links if x['direct_pdf_hint']]
                if pdfs:
                    link=pdfs[0]['url'];p=Path(temp)/(ticker+'.pdf')
                    result=network.download_pdf(link,p)
                    item['download']=result
                    # No automatic approval; downloaded documents remain candidates.
            except Exception as exc: item['error']=f'{type(exc).__name__}: {exc}'
            evidence['sources'].append(item)
        try:
            p=Path(temp)/'juhayna2024.pdf'
            result=network.download_pdf(JUFO,p)
            # Public official source is explicitly selected for trusted native parsing.
            pages=page_batches.run(lambda start,n:analysis.extract_pdf(p,n,trusted=True,start_page=start),result['sha256'])
            result['pages_processed']=pages['pages_processed']
            result['total_pages']=pages['total_pages']
            from nilefinreports.recognition import decimal_token
            def matches(tokens, value):
                for token in tokens:
                    try:
                        if Decimal(decimal_token(token))==Decimal(value):return True
                    except (ValueError,ArithmeticError):pass
                return False
            # Printed page numbers can differ from physical PDF page indexes
            # (especially two-page spreads). Record the literal evidence locations,
            # retaining the predeclared printed page as a separate reference.
            from pypdf import PdfReader
            page_locations={}
            for index,page in enumerate(PdfReader(p).pages,1):
                text=analysis.normalize(page.extract_text() or '')
                if all(any(Decimal(decimal_token(t))==Decimal(value) for t in analysis.NUMBER.findall(text)) for value in EXPECTED.values()):
                    page_locations[index]=True
            result['physical_pages_containing_all_expected_values']=list(page_locations)
            found={}
            for field,value in EXPECTED.items():
                found[field]=any(row['field']==field and row['page'] in page_locations and matches(row['number_tokens'],value) for row in pages['candidates'])
            result['candidate_recall']=found
            from nilefinreports import core, report_library, ocr
            managed=Path(temp)/'imported-reports';managed.mkdir()
            with core.database(Path(temp)/'registry.sqlite') as con:
                digest=report_library.import_pdf(con,managed,'JUFO 2024 annual consolidated.pdf',p.read_bytes(),result['url'])
                result['imported_digest_matches']=digest==result['sha256']
                result['identity_status']=con.execute('SELECT status FROM local_documents WHERE sha256=?',(digest,)).fetchone()[0]
            try:
                physical=next(iter(page_locations),18)
                scanned=ocr.extract(p,1,'eng',200,trusted=True,hybrid=False,start_page=physical)
                result['ocr_physical_page']=physical
                result['ocr_page_18_candidate_recall']={
                    field:any(row['field']==field and row['page']==physical and matches(row['number_tokens'],value) for row in scanned['candidates'])
                    for field,value in EXPECTED.items()
                }
                result['ocr_pages_processed']=scanned['pages_processed']
            except Exception as exc: result['ocr_error']=f'{type(exc).__name__}: {exc}'
            result['scope']='Literal candidate recall on physical pages with predeclared values; confirm printed-page mapping manually. Not selected-value accuracy.'
            result['independent_net_margin']=str(Decimal(EXPECTED['net_income'])/Decimal(EXPECTED['revenue']))
            result['application_net_margin']=analysis.ratios(EXPECTED)['net_margin']
            result['ratio_match']=result['independent_net_margin']==result['application_net_margin']
            evidence['downloads'].append(result)
        except Exception as exc: evidence['downloads'].append({'url':JUFO,'error':f'{type(exc).__name__}: {exc}'})
    Path(output).write_text(json.dumps(evidence,ensure_ascii=False,indent=2),encoding='utf-8')
    # An unsuccessful or incomplete real check fails CI; never convert to a mock pass.
    ok=all('error' not in item and item.get('candidate_count',0)>0 for item in evidence['sources'])
    ok=ok and all('error' not in item and not item.get('ocr_error') and item.get('ratio_match') and item.get('imported_digest_matches') and all(item.get('candidate_recall',{}).values()) and all(item.get('ocr_page_18_candidate_recall',{}).values()) for item in evidence['downloads'])
    return 0 if ok else 1


if __name__=='__main__':
    raise SystemExit(main(sys.argv[1]))
