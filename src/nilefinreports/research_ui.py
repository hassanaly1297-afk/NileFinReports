"""Report-to-panel workflow. Local files and candidate evidence stay unapproved."""
import io
import json
import re
import tempfile
from pathlib import Path
from . import analysis, collection, core, panel
from .i18n import translator, translate, RATIOS as RATIO_LABELS, label as display_label

FIELDS = panel.FIELDS
MAX_CANDIDATES = 10000



def schema(con):
    collection.schema(con)
    con.execute("""CREATE TABLE IF NOT EXISTS report_extractions (
        sha256 TEXT PRIMARY KEY REFERENCES local_documents(sha256),
        pages INTEGER NOT NULL, processed INTEGER NOT NULL, method TEXT NOT NULL,
        candidates TEXT NOT NULL, recorded_at TEXT NOT NULL)""")
    if "start_page" not in {r[1] for r in con.execute("PRAGMA table_info(report_extractions)")}:
        con.execute("ALTER TABLE report_extractions ADD COLUMN start_page INTEGER NOT NULL DEFAULT 1")
    con.execute("""CREATE TABLE IF NOT EXISTS report_transcriptions (
        id INTEGER PRIMARY KEY, sha256 TEXT NOT NULL REFERENCES local_documents(sha256),
        identity TEXT NOT NULL, field TEXT NOT NULL, value TEXT NOT NULL,
        currency TEXT NOT NULL, unit TEXT NOT NULL, page INTEGER NOT NULL,
        note TEXT NOT NULL, reviewer TEXT NOT NULL, recorded_at TEXT NOT NULL)""")


def document(con, digest):
    schema(con)
    if not re.fullmatch('[0-9a-f]{64}',digest): raise ValueError('Invalid PDF fingerprint')
    row=con.execute('SELECT * FROM local_documents WHERE sha256=?',(digest,)).fetchone()
    if not row: raise ValueError('Unknown report')
    return dict(row)


def extract(con,digest,root,mode,confirmed,language='ara+eng',max_pages=None,start_page=1):
    """Snapshot and verify the PDF, then use an explicitly selected parser.
    Trusted parsing on Windows is not a sandbox; restricted Linux never falls back.
    """
    document(con,digest)
    if mode not in ('text','ocr','restricted') or confirmed is not True:
        raise ValueError('Select an extraction method and confirm the source/trust boundary')
    from . import page_batches
    if start_page<1 or (max_pages is not None and not 1<=max_pages<=page_batches.MAX_PAGES): raise ValueError('Choose a valid page range (up to 2000 pages)')
    raw=collection.fetch_local(con,digest,root)
    if len(raw)>25_000_000: raise ValueError('Extraction limited to 25 MB; use a reviewed page subset')
    with tempfile.TemporaryDirectory(prefix='nilefin-report-') as temp:
        path=Path(temp)/'report.pdf';path.write_bytes(raw)
        if mode=='text':
            result=page_batches.run(lambda start,n: analysis.extract_pdf(path,n,trusted=True,start_page=start),digest,start_page,max_pages)
        elif mode=='ocr':
            from . import ocr
            result=page_batches.run(lambda start,n: ocr.extract(path,n,language,200,trusted=True,hybrid=True,start_page=start),digest,start_page,max_pages)
        else:
            from . import secure_pdf
            result=page_batches.run(lambda start,n: secure_pdf.extract(path,n,200,language,start_page=start),digest,start_page,max_pages)
    if result['sha256']!=digest: raise ValueError('Extraction fingerprint mismatch')
    rows=result['candidates']
    # Store bounded, literal evidence, not automatically selected figures.
    if len(rows)>MAX_CANDIDATES: raise ValueError('Too many candidate rows; reduce page count')
    clean=[]
    for r in rows:
        if r['field'] not in analysis.LABELS or not start_page<=r['page']<start_page+result['pages_processed']:
            raise ValueError('Invalid candidate evidence')
        clean.append({'field':r['field'],'page':r['page'],'line':str(r['line'])[:2000],
                      'tokens':[str(t)[:100] for t in r['number_tokens'][:60]]})
    con.execute("""INSERT INTO report_extractions (sha256,pages,processed,method,candidates,recorded_at,start_page) VALUES (?,?,?,?,?,?,?)
        ON CONFLICT(sha256) DO UPDATE SET pages=excluded.pages,processed=excluded.processed,
        method=excluded.method,candidates=excluded.candidates,recorded_at=excluded.recorded_at,start_page=excluded.start_page""",
        (digest,result['total_pages'],result['pages_processed'],mode,json.dumps(clean,ensure_ascii=False),collection.now(),start_page))
    return len(clean)


def identity(row):
    return json.dumps([row['ticker'],row['year'],row['statement_type'],row['frequency']],ensure_ascii=False)


def save_value(con,digest,field,value,currency,unit,page,reviewer,note,confirmed,expected_revision=0):
    row=document(con,digest)
    if row['status']!='reviewed' or row['frequency']!='annual':
        raise ValueError('First review the annual report identity against the original document')
    if confirmed is not True or field not in FIELDS or not reviewer.strip() or not note.strip():
        raise ValueError('Original-page confirmation, financial field, reviewer and evidence note required')
    if len(reviewer)>100 or len(note)>2000:raise ValueError('Review note or name too long')
    if not re.fullmatch(r'-?[0-9]{1,30}(\.[0-9]{1,15})?',value):
        raise ValueError('Use a signed decimal without grouping separators')
    if not re.fullmatch('[A-Z]{3}',currency) or unit not in panel.SCALE or not 1<=page<=100000:
        raise ValueError('Confirm currency, units and source page')
    e=con.execute('SELECT pages FROM report_extractions WHERE sha256=?',(digest,)).fetchone()
    if e and page>e['pages']: raise ValueError('Page exceeds document length')
    if not con.in_transaction: con.execute('BEGIN IMMEDIATE')
    # Identity can be changed by a different open tab. Never carry forward stale values.
    current=document(con,digest)
    if identity(row)!=identity(current) or current['status']!='reviewed':raise ValueError('Report identity changed; reload')
    latest=con.execute('SELECT max(id) FROM report_transcriptions WHERE sha256=? AND identity=? AND field=?',(digest,identity(row),field)).fetchone()[0] or 0
    if latest!=expected_revision:raise ValueError('Stale review; reload the report')
    con.execute('INSERT INTO report_transcriptions(sha256,identity,field,value,currency,unit,page,note,reviewer,recorded_at) VALUES (?,?,?,?,?,?,?,?,?,?)',
                (digest,identity(row),field,value,currency,unit,page,note.strip(),reviewer.strip(),collection.now()))


def latest_values(con,row):
    schema(con)
    records=con.execute("""SELECT t.* FROM report_transcriptions t
      WHERE sha256=? AND identity=? AND id=(SELECT max(id) FROM report_transcriptions
         WHERE sha256=t.sha256 AND identity=t.identity AND field=t.field) ORDER BY field""",
      (row['sha256'],identity(row)))
    return {r['field']:dict(r) for r in records}


def packets(con, companies="", start="", end="", scope=""):
    schema(con)
    tickers={core.ticker(x) for x in re.split(r"[ ,;]+",companies.strip()) if x}
    first=core.year_value(start) if start else 0
    last=core.year_value(end) if end else 9999
    if first>last: raise ValueError("Start year must not exceed end year")
    if scope: core.statement_type(scope)
    result=[]
    for row in con.execute("SELECT * FROM local_documents WHERE status='reviewed' AND frequency='annual'"):
        if (tickers and row['ticker'] not in tickers) or not first<=row['year']<=last or (scope and row['statement_type']!=scope): continue
        vals=latest_values(con,row)
        if not vals:continue
        contexts={(r['currency'],r['unit']) for r in vals.values()}
        if len(contexts)!=1:raise ValueError(f"Conflicting currency or unit for {row['ticker']} {row['year']}; reconcile before export")
        currency,unit=next(iter(contexts))
        e=con.execute('SELECT pages FROM report_extractions WHERE sha256=?',(row['sha256'],)).fetchone()
        pages=e['pages'] if e else max(x['page'] for x in vals.values())
        result.append(dict(status='manual_transcription',ticker=row['ticker'],year=row['year'],statement_type=row['statement_type'],
          currency=currency,unit=unit,sha256=row['sha256'],document_pages=pages,
          figures={k:dict(value=v['value'],page=v['page'],note=v['note']+' | Reviewer: '+v['reviewer']) for k,v in vals.items()}))
    return result


def ratio_table(result, lang):
    from .dashboard import ESC
    from decimal import Decimal, localcontext
    labels=RATIO_LABELS
    percent={'liabilities_to_assets','net_margin','return_on_average_assets','return_on_average_equity','gross_margin'}
    rows=[]
    for k,(en,ar) in labels.items():
        v=result.get(k)
        if v is None:display=translate(lang,'Unavailable — missing inputs or zero denominator')
        else:
            with localcontext() as ctx:
                ctx.prec=320
                n=Decimal(v);display=f'{n*100:,.2f}%' if k in percent else f'{n:,.2f}'
                if n and k.endswith('_difference') and abs(n)<Decimal('0.005'):
                    display=format(n,'f')+' '+translate(lang,'(nonzero)')
        rows.append(f'<tr><th scope="row">{ESC(ar if lang=="ar" else en)}</th><td class="number">{ESC(display)}</td></tr>')
    return '<table><thead><tr><th>'+(translate(lang,'Metric'))+'</th><th>'+(translate(lang,'Result'))+'</th></tr></thead><tbody>'+''.join(rows)+'</tbody></table>'


def shell(title,lang,body,back='/catalog'):
    from .dashboard import ESC,STYLE
    from urllib.parse import urlencode
    ar=lang=='ar'
    tr=translator(lang)
    links=[('/home','Home','الرئيسية'),('/catalog','Financial reports','التقارير المالية'),
           ('/research/search','Report discovery','البحث عن التقارير'),
           ('/research/panel','Research panel','التحليل البحثي'),('/research/batch','Excel analysis','تحليل Excel'),('/research/models','Advanced financial analysis','التحليل المالي المتقدم'),
           ('/','Company registry','سجل الشركات'),('/research/ocr','OCR setup','إعداد OCR')]
    nav=''.join(f'<a href="{path}?lang={lang}">{tr(en,a)}</a>' for path,en,a in links)
    switch='en' if ar else 'ar'
    nav+=f'<a data-locale-switch href="/home?lang={switch}">{"English" if ar else "العربية"}</a>'
    if back=='/catalog':back='/catalog?'+urlencode({'lang':lang})
    layout='''body{background:#f5f7fa;color:#182e43}.workspace{display:grid;grid-template-columns:224px minmax(0,1fr);min-height:100vh}.sidebar{position:sticky;top:0;height:100vh;box-sizing:border-box;background:#132e46;color:white;padding:26px 18px}.sidebar strong{font-size:21px;letter-spacing:-.4px}.sidebar nav{display:grid;gap:6px;margin-top:32px}.sidebar a{color:#edf5fa;text-decoration:none;padding:12px 10px;border-radius:8px}.sidebar a:hover,.sidebar a:focus{background:#294c64}.workspace-main{max-width:1280px;width:100%;box-sizing:border-box;margin:auto;padding:30px;min-width:0;align-self:start}.workspace-top{display:flex;align-items:center;justify-content:space-between;gap:12px;margin-bottom:25px}.workspace-top h1{font-size:27px;margin:0}.workspace-top a{font-size:14px}.workspace-main section{box-shadow:0 2px 8px #15324a09;border-radius:12px;padding:20px}.workspace-main .metric{background:#fff;border:1px solid #dce6ee;min-width:140px}.workspace-main .metric strong{color:#0f6870;font-size:30px}.action-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:12px}.action-grid a{display:block;padding:18px;border:1px solid #dce6ee;border-radius:10px;text-decoration:none;font-weight:600;background:#f7fafc}.action-grid a:hover{background:#e8f5f4}.upload-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:14px}.upload-grid form{display:grid;gap:12px;align-content:start;border:1px solid #dce6ee;padding:16px;border-radius:10px}.upload-grid input[type=file]{width:100%;background:#f7fafc;border-style:dashed;padding:18px 8px}.upload-grid button{width:100%}@media(max-width:800px){.workspace{display:block}.sidebar{position:static;height:auto;padding:15px}.sidebar nav{display:flex;flex-wrap:wrap;gap:2px;margin-top:10px}.sidebar a{padding:8px}.workspace-main{padding:12px}.workspace-top{align-items:start;flex-direction:column}.workspace-top h1{font-size:24px}}'''
    return f'<!doctype html><html lang="{lang}" dir="{"rtl" if ar else "ltr"}"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{ESC(title)}</title><style>{STYLE}{layout}</style><div class="workspace"><aside class="sidebar"><strong>NileFinReports</strong><nav aria-label="{tr("Workspace navigation")}">{nav}</nav></aside><main class="workspace-main"><div class="workspace-top"><h1>{ESC(title)}</h1><a href="{ESC(back)}">{tr("Back to reports")}</a></div>{body}</main></div></html>'


def render_document(con,digest,root,token,lang,params=''):
    from .dashboard import ESC,field,select,form
    row=document(con,digest);ar=lang=='ar';tr=translator(lang)
    back='/catalog?'+params
    def hidden(name,value):return f'<input type="hidden" name="{name}" value="{ESC(value)}">'
    common=hidden('id',digest)+hidden('return_query',params)
    title=tr('Report workspace')
    companies=[('',tr('Select company'))]+[(r['ticker'],r['ticker']+' · '+r['name_ar' if ar else 'name_en']) for r in con.execute('SELECT * FROM companies ORDER BY ticker')]
    review=common+select('ticker',tr('Company'),companies,row['ticker'])+field('year',tr('Fiscal year'),row['year'] or '', 'number')+select('kind',tr('Scope'),[('standalone',tr('Standalone')),('consolidated',tr('Consolidated'))],row['statement_type'])+select('frequency',tr('Frequency'),[('annual',tr('Annual')),('quarterly',tr('Quarterly'))],('annual' if row['frequency']=='annual_candidate' else row['frequency']))
    from .report_library import suggested_symbol
    hints={suggested_symbol(r[0]) for r in con.execute('SELECT relative_path FROM local_locations WHERE sha256=?',(digest,))}-{''}
    hint=next(iter(hints)) if len(hints)==1 and not row['ticker'] else ''
    review+=field('new_ticker',tr('New company ticker (if not listed)'),hint,required=False)+field('new_ar',tr('New Arabic name'),required=False)+field('new_en',tr('New English name'),required=False)
    review+=field('reviewer',tr('Reviewer'))+field('note',tr('Identity evidence'))+'<label><input type="checkbox" name="confirmed" value="yes" required> '+tr('I checked the original title, period and scope')+'</label>'
    body=f'<section><h2>{tr("1. Original report")}</h2><p>SHA-256: <small>{digest}</small></p><p>{tr("Identity status")}: {ESC(display_label(lang,row["status"]))}</p>'
    if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='report_intake'").fetchone():
        for item in con.execute('SELECT original_name,source,added_at FROM report_intake WHERE sha256=?',(digest,)):
            body+='<p>'+ESC(item['original_name'])+' · '+ESC(item['added_at'])
            if item['source']:body+=' · <a target="_blank" rel="noopener noreferrer" href="'+ESC(core.safe_href(item['source']))+'">'+tr('Source link')+'</a>'
            body+='</p>'
    if root:
        body+=f'<a href="/catalog/pdf?id={digest}&amp;view=inline" target="_blank" rel="noopener">{tr("Open PDF preview in browser")}</a> · <a href="/catalog/pdf?id={digest}">{tr("Download original PDF")}</a>'
    body+='</section><section><h2>'+tr('2. Confirm identity')+'</h2><p>'+tr('If the company is missing, enter its ticker and both names below. Filename clues are not verification.')+'</p>'+form('research/identity',token,review,tr('Save identity review'),lang)+'</section>'
    methods=[('text',tr('Native PDF text (trusted files only)')),('ocr',tr('Hybrid text + OCR (trusted files only)')),('restricted',tr('Restricted Linux worker'))]
    ext=common+select('mode',tr('Method'),methods)+field('start_page',tr('Starting page'),1,'number')+field('pages',tr('Pages to read (blank = entire report; up to 2000 per selection)'), '', 'number',required=False)+select('language',tr('OCR language'),[('ara+eng',tr('Arabic + English')),('eng',tr('English')),('ara',tr('Arabic')),('fas',tr('Persian'))])+'<label><input type="checkbox" name="confirmed" value="yes" required> '+tr('I understand trusted parsing is not a sandbox; I trust the PDF or selected restricted Linux mode.')+'</label>'
    body+='<section><h2>'+tr('3. Extract candidates')+'</h2>'+form('research/extract',token,ext,tr('Extract candidate values'),lang)
    e=con.execute('SELECT * FROM report_extractions WHERE sha256=?',(digest,)).fetchone()
    rows=[]
    if e:
        rows=json.loads(e['candidates'])
        body+=f'<p>{len(rows)} {tr("candidate rows; no automatic approval")} · {e["start_page"]}–{e["start_page"]+e["processed"]-1} / {e["pages"]} {tr("pages")}</p><div class="scroll"><table><thead><tr><th>{tr("Page","الصفحة")}</th><th>{tr("Field")}</th><th>{tr("Original text")}</th><th>{tr("Possible tokens")}</th></tr></thead><tbody>'
        for r in rows:
            body+=f'<tr><td><a target="_blank" rel="noopener" href="/catalog/pdf?id={digest}&amp;view=inline#page={r["page"]}">{r["page"]}</a></td><td>{ESC(display_label(lang,r["field"]))}</td><td>{ESC(r["line"])}</td><td>{ESC(" | ".join(r["tokens"]))}</td></tr>'
        body+='</tbody></table></div>'
    body+='</section><section><h2>'+tr('4. Review and transcribe')+'</h2>'
    vals=latest_values(con,row)
    if row['status']=='reviewed' and row['frequency']=='annual':
        body+='<p>'+tr('Select one field at a time. Compare it with the PDF, choose the correct year column, sign, currency and unit. Leaving a field absent is valid.')+'</p>'
        for k in FIELDS:
            v=vals.get(k,{})
            # Offer an unconfirmed draft only if evidence has exactly one literal
            # decimal candidate. Multiple rows/tokens remain manual choices.
            matching=[r for r in rows if r['field']==k]
            draft={}
            if not v and len(matching)==1 and len(matching[0]['tokens'])==1:
                candidate=matching[0]['tokens'][0]
                if re.fullmatch(r'-?[0-9]{1,30}(\.[0-9]{1,15})?',candidate):
                    draft={'value':candidate,'page':matching[0]['page'],'note':matching[0]['line']}
            label=display_label(lang,k)
            fields=common+hidden('field',k)+hidden('revision',v.get('id',0))+field('value',tr('Value'),v.get('value',draft.get('value','')))+field('currency',tr('Currency (ISO code)'),v.get('currency',''))+select('unit',tr('Unit'),[(x,{'units':tr('Units'),'thousands':tr('Thousands'),'millions':tr('Millions')}[x]) for x in panel.SCALE],v.get('unit','units'))+field('page',tr('Source page'),v.get('page',draft.get('page','')),'number')+field('reviewer',tr('Reviewer'),v.get('reviewer',''))+field('note',tr('Evidence or correction reason'),v.get('note',draft.get('note','')))+'<label><input type="checkbox" name="confirmed" value="yes" required> '+tr('Checked original')+'</label>'
            body+=f'<details><summary>{ESC(label)} · {ESC(v.get("value",tr("Unconfirmed candidate") if draft else tr("Not reviewed")))}</summary>'+form('research/value',token,fields,tr('Save reviewed value'),lang)+'</details>'
        if vals:
            contexts={(v['currency'],v['unit']) for v in vals.values()}
            if len(contexts)==1:body+=ratio_table(analysis.ratios({k:v['value'] for k,v in vals.items()}),lang)
            else:body+='<p class="notice">'+tr('Conflicting units or currencies; reconcile before calculating.')+'</p>'
    else:body+='<p>'+tr('Confirm annual report identity first.')+'</p>'
    body+='</section><section><h2>'+tr('5. Review history')+'</h2><div class="scroll"><table><thead><tr>'+''.join('<th>'+tr(en,ar_label)+'</th>' for en,ar_label in [('Field','البند'),('Value','القيمة'),('Page','الصفحة'),('Reviewer','المراجع'),('Note','الدليل'),('Date','التاريخ')])+'</tr></thead><tbody>'
    for r in con.execute('SELECT * FROM report_transcriptions WHERE sha256=? ORDER BY id DESC LIMIT 200',(digest,)):
        body+='<tr>'+''.join('<td>'+ESC(display_label(lang,r[k]) if k=='field' else r[k])+'</td>' for k in ('field','value','page','reviewer','note','recorded_at'))+'</tr>'
    body+='</tbody></table></div></section>'
    return shell(title,lang,body,back)


def render_panel(con,lang,companies='',start='',end='',scope='',*,token=''):
    from .dashboard import ESC,field,select,form
    from urllib.parse import urlencode
    ar=lang=='ar';tr=translator(lang)
    ps=packets(con,companies,start,end,scope); title=tr('Research panel')
    body='<section><h2>'+tr('Reviewed annual reports')+'</h2><p>'+tr('Only explicit manual transcriptions enter this panel. Candidate OCR is excluded. Conflicting reports for a company/year/scope must be reconciled.')+'</p>'
    filters=field('companies',tr('Company tickers (comma-separated)'),companies,required=False)+field('start',tr('From year'),start,'number',required=False)+field('end',tr('To year'),end,'number',required=False)+select('scope',tr('Scope'),[('',tr('All')),('standalone',tr('Standalone')),('consolidated',tr('Consolidated'))],scope)
    body+=f'<form method="get" action="/research/panel"><input type="hidden" name="lang" value="{lang}">{filters}<button>{tr("Filter")}</button></form>'
    query=ESC(urlencode(dict(companies=companies,start=start,end=end,scope=scope,lang=lang)))
    if not ps:body+='<p class="notice">'+tr('No reviewed financial values yet. Open a report in the catalog to get started.')+'</p></section>'
    else:
        data=panel.build(ps);body+=f'<p>{len(data["panel"])} {tr("firm-year-scope rows")}</p><p><a href="/research/panel.xlsx?{query}">{tr("Download Excel workbook")}</a> · <a href="/research/evidence.csv?{query}">{tr("Download evidence CSV")}</a></p></section>'
        for r in data['panel'][:100]:
            body+=f'<section><h2>{ESC(r["ticker"])} · {r["year"]} · {ESC(display_label(lang,r["statement_type"]))} · {ESC(r["currency"])}</h2>'+ratio_table(r,lang)+'</section>'
    if token:
        project_fields=field('name',tr('Project name'))+field('companies',tr('Company tickers (comma-separated)'),companies)+field('start',tr('From year'),start or 2021,'number')+field('end',tr('To year'),end or 2025,'number')+select('scope',tr('Scope'),[('both',tr('Both statement types')),('standalone',tr('Standalone')),('consolidated',tr('Consolidated'))],scope or 'both')
        project_fields+='<label><input type="checkbox" name="confirmed" value="yes" required> '+tr('Create explicit research cases; absent reports remain missing.')+'</label>'
        body+='<section><h2>'+tr('Create research project')+'</h2><p>'+tr('Use registered company tickers. Existing evidence and reviews are retained.')+'</p>'+form('research/project',token,project_fields,tr('Create cases'),lang)+'</section>'
    return shell(title,lang,body,'/catalog?lang='+lang)


def render_models(lang,token):
    from . import financial_models
    from .dashboard import field,select,form
    tr=translator(lang)
    groups=[('Current-period figures',sorted(financial_models.BASE_FIELDS)),('Previous-period figures',sorted(k for k in financial_models.FIELDS if k.startswith('prior_')))]
    fields=field('period_days',tr('Fiscal period days'),'',required=False)+select('monetary_scale',tr('Unit'),[(1,tr('Units')),(1000,tr('Thousands')),(1000000,tr('Millions'))],1)
    for title,keys in groups:
        fields+='<details style="flex-basis:100%"><summary>'+tr(title)+'</summary><div class="action-grid">'+''.join(field(k,display_label(lang,k),required=False) for k in keys)+'</div></details>'
    for k,key in [('ordinary_only','Net income and equity belong to ordinary shareholders.'),('public_manufacturing','Listed manufacturing company (Altman model).'),('nonfinancial','Nonfinancial company (Beneish model).'),('confirmed','Confirm annual, comparable, same-currency and same-unit reviewed inputs')]:
        fields+=f'<label><input type="checkbox" name="{k}" value="yes" {"required" if k=="confirmed" else ""}> {tr(key)}</label>'
    body='<section><p>'+tr('Enter reviewed figures from comparable periods; leave unknown values blank. Enter expenses as positive outflows, tax rate as a fraction, shares as counts and stock prices per share.')+'</p>'+form('research/models',token,fields,tr('Calculate'),lang)+'</section>'
    return shell(tr('Advanced financial analysis'),lang,body)


def render_model_result(result,lang):
    from .dashboard import ESC
    from decimal import Decimal
    tr=translator(lang)
    rows=[]
    for k,meta in result['models'].items():
        raw=result['metrics'].get(k)
        value=tr('Unavailable — missing inputs or zero denominator') if raw is None else format(Decimal(raw)*100,'.4f')+'%' if meta['unit']=='fraction' else format(Decimal(raw),'.4f')
        citation=(f'<a href="{ESC(meta["source"])}" target="_blank" rel="noopener noreferrer">{tr("Source")}</a>'
                  if meta['source'].startswith('https://') else ESC(tr(meta['source'])))
        unit=tr('Percent') if meta['unit']=='fraction' else tr(meta['unit'])
        rows.append(f'<tr><th scope="row">{ESC(display_label(lang,k))}</th><td class="number">{ESC(value)}</td><td>{ESC(unit)}</td><td dir="ltr">{ESC(meta["formula"])}</td><td>{citation}</td></tr>')
    body='<section><p>'+tr('Screening models are not proof of fraud or insolvency. Missing inputs and nonpositive denominators remain unavailable.')+'</p><p><a href="/research/models?lang='+lang+'">'+tr('Calculate again')+'</a></p><div class="scroll"><table><thead><tr><th>'+tr('Metric')+'</th><th>'+tr('Result')+'</th><th>'+tr('Unit')+'</th><th>'+tr('Formula')+'</th><th>'+tr('Source')+'</th></tr></thead><tbody>'+''.join(rows)+'</tbody></table></div></section>'
    return shell(tr('Advanced financial analysis'),lang,body)


def export_panel(con,kind,companies="",start="",end="",scope="",*,lang="en"):
    data=panel.build(packets(con,companies,start,end,scope))
    if kind=='csv':return collection.csv_text(data['evidence'],list(data['evidence'][0]))
    with tempfile.TemporaryDirectory(prefix='nilefin-panel-') as temp:
        dest=Path(temp)/'panel.xlsx';panel.export(data,dest,'xlsx',lang=lang);return dest.read_bytes()


def template():
    """Literal canonical workbook for global facts. Not a disclosure mapper."""
    try:from openpyxl import Workbook
    except ImportError as exc:raise ValueError('Install the research extra for Excel support') from exc
    from openpyxl.styles import Font,PatternFill
    from openpyxl.utils import get_column_letter
    from .globaldb import FIELDS as columns
    wb=Workbook();ws=wb.active;ws.title='Financial Data';ws.append(list(columns))
    for i,c in enumerate(ws[1],1):
        c.fill=PatternFill('solid',fgColor='144A65');c.font=Font(bold=True,color='FFFFFF')
        ws.column_dimensions[get_column_letter(i)].width=24
        # Excel keeps strings for precise values and provenance.
        for row in range(2,102):ws.cell(row,i).number_format='@'
    ws.freeze_panes='A2';ws.auto_filter.ref=f'A1:{get_column_letter(len(columns))}101'
    buffer=io.BytesIO();wb.save(buffer);return buffer.getvalue()
