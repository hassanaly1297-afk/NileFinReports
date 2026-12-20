"""Local-only browser interface, with an in-memory CSRF token."""
import csv
import html
import io
import json
import secrets
import sqlite3
from collections import Counter
from pathlib import Path
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlencode, urlsplit
from . import core, registry
from .analysis import ratios

ESC=lambda v: html.escape(str(v),quote=True)
STYLE='''body{font:16px system-ui,sans-serif;background:#f3f6f8;color:#17324a;margin:0}header{background:#12394d;color:white;padding:24px}main{max-width:1180px;margin:auto;padding:20px}section{background:white;border:1px solid #dae4e9;border-radius:12px;padding:18px;margin:14px 0}h1,h2,h3{margin:.25em 0 .6em}small{color:#536879}label{display:block;font-weight:600;font-size:14px}input,select,button{font:inherit;padding:8px;border:1px solid #aabcc6;border-radius:6px;max-width:100%;box-sizing:border-box}button{background:#126b73;color:white;border:0;cursor:pointer}form{display:flex;flex-wrap:wrap;align-items:end;gap:12px}table{width:100%;border-collapse:collapse;font-size:14px}th,td{border-bottom:1px solid #dbe3e8;padding:10px;text-align:start;vertical-align:top;overflow-wrap:anywhere}th{background:#edf4f5}a{color:#075b86} .metrics{display:flex;gap:12px;flex-wrap:wrap}.metric{flex:1;min-width:105px;background:#eff6f7;padding:14px;border-radius:8px}.metric strong{font-size:28px;display:block}.notice{background:#fff4d8;padding:12px;border-radius:8px}.scroll{overflow:auto;max-width:100%;overscroll-behavior-inline:contain}.scroll:focus{outline:3px solid #126b73;outline-offset:2px}.global-table{min-width:1460px;table-layout:fixed}.global-table th,.global-table td{box-sizing:border-box}.global-table th:nth-child(1){width:76px}.global-table th:nth-child(2){width:130px}.global-table th:nth-child(3),.global-table th:nth-child(4),.global-table th:nth-child(7){width:112px}.global-table th:nth-child(5){width:143px}.global-table th:nth-child(6){width:70px}.global-table th:nth-child(8){width:150px}.global-table th:nth-child(9){width:230px}.global-table th:nth-child(10){width:280px}.global-table td:nth-child(1),.global-table td:nth-child(6){white-space:nowrap}.global-table th{overflow-wrap:normal}@media(max-width:600px){header{padding:16px}main{padding:10px}section{padding:12px}form{gap:8px}input,select{max-width:100%}.metric{min-width:90px}}.global-table .value,.global-table .date{white-space:nowrap;font-variant-numeric:tabular-nums;direction:ltr;unicode-bidi:isolate}.global-table .source,.global-table .locator{overflow-wrap:anywhere}details{margin:12px 0}summary{cursor:pointer}textarea{width:100%;min-height:100px}pre{white-space:pre-wrap;overflow-wrap:anywhere}'''

def field(name,label,value='',kind='text',required=True):
    return f'<label>{ESC(label)}<br><input name="{ESC(name)}" type="{kind}" value="{ESC(value)}" {"required" if required else ""}></label>'

def select(name,label,options,selected=''):
    return f'<label>{ESC(label)}<br><select name="{ESC(name)}">'+''.join(f'<option value="{ESC(v)}" {"selected" if v==selected else ""}>{ESC(t)}</option>' for v,t in options)+'</select></label>'

def form(action,token,body,label,lang='en'):
    language = '' if action == 'cells/decide' else f'<input type="hidden" name="lang" value="{ESC(lang)}">'
    return f'<form method="post" action="/{action}"><input type="hidden" name="csrf" value="{ESC(token)}">{language}{body}<button>{ESC(label)}</button></form>'

def render(con,token,start=2021,end=2025,query='',kind='',status='',message='',lang='en',page_number=1):
    rows=core.coverage(con,start,end); counts=Counter(r['status'] for r in rows)
    subset=[r for r in rows if (not query or query.casefold() in ' '.join((r['ticker'],r['name_ar'],r['name_en'])).casefold()) and (not kind or r['statement_type']==kind) and (not status or r['status']==status)]
    types=[(k,'Standalone / مستقلة' if k=='standalone' else 'Consolidated / مجمعة') for k in core.TYPES]
    companies=[(r['ticker'],r['ticker']+' — '+r['name_ar']) for r in con.execute('SELECT * FROM companies ORDER BY ticker')]
    company=select('ticker','Company / الشركة',companies)
    report_fields=company+field('year','Year / السنة',2025,'number')+select('kind','Type / النوع',types)+field('url','Report URL / الرابط','','url')
    filters=field('start','From',start,'number')+field('end','To',end,'number')+field('q','Company search',query,required=False)+select('kind','Type',[('','All')]+types,kind)+select('status','Status',[('','All')]+[(s,s) for s in ('reviewed','candidate','missing','not_applicable')],status)
    if lang not in ('ar','en'): raise ValueError('Invalid language')
    if not 1<=page_number<=10000: raise ValueError('Invalid page number')
    inherited={(r['ticker'],r['year'],r['statement_type']):r for r in registry.inventory_rows(con)}
    items=[]
    offset=(page_number-1)*100
    for r in subset[offset:offset+100]:
        links=''.join(f'<div><a rel="noopener noreferrer" target="_blank" href="{ESC(core.safe_href(l["url"]))}">{ESC(l["source"])}</a> · {ESC(l["status"])} <small>{ESC(l["note"])}</small></div>' for l in r['links'])
        prior=inherited.get((r['ticker'],r['year'],r['statement_type']),{})
        history=ESC(prior.get('prior_status',''))+' '+ESC(prior.get('evidence',''))
        items.append(f'<tr><td>{ESC(r["ticker"])}</td><td>{ESC(r["name_ar"])}<br><small>{ESC(r["name_en"])}</small></td><td>{r["year"]}</td><td>{ESC(r["statement_type"])}</td><td>{ESC(r["status"])}<br><small>{history}</small></td><td>{(ESC(r["exclusion_reason"] or "")+" "+links).strip() or "—"}</td></tr>')
    message_html=f'<p class="notice">{ESC(message)}</p>' if message else ''
    metrics=''.join(f'<div class="metric"><small>{s}</small><strong>{n}</strong></div>' for s,n in [('Expected slots',len(rows)-counts['not_applicable']),('Not applicable',counts['not_applicable']),('Reviewed',counts['reviewed']),('Candidates',counts['candidate']),('Missing',counts['missing'])])
    ratio_fields=''.join(field(k,k.replace('_',' ').title(),required=False) for k in ('assets','prior_assets','liabilities','equity','prior_equity','current_assets','current_liabilities','revenue','net_income','operating_cash_flow'))
    params={'start':start,'end':end,'q':query,'kind':kind,'status':status,'lang':lang}
    nav=' '.join(f'<a href="/?{ESC(urlencode({**params,"page":p}))}">{p}</a>' for p in range(1,max(1,(len(subset)+99)//100)+1))
    language_links=' · '.join(f'<a href="/?{ESC(urlencode({**params,"lang":l}))}">{label}</a>' for l,label in [('ar','العربية'),('en','English')])
    direction='rtl' if lang=='ar' else 'ltr'
    return f'''<!doctype html><html lang="{lang}" dir="{direction}"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>NileFinReports</title><style>{STYLE}</style><header><h1>NileFinReports</h1>Financial statement research workspace · مساحة البحث المالي <nav>{language_links}</nav></header><main>{message_html}<section><h2>Coverage / التغطية</h2><div class="metrics">{metrics}</div><p><small>Both statement types are expected by default; documented exclusions are not counted as expected. Reviewed records contain a manual note, not independent verification.</small></p><form action="/" method="get"><input type="hidden" name="lang" value="{lang}">{filters}<button>Filter / تصفية</button></form><p><a href="/reports.csv">Download CSV</a> · <a href="/api/coverage?{urlencode({'start':start,'end':end})}">JSON API</a></p><div class="scroll" role="region" tabindex="0" aria-label="Financial report coverage"><table><thead><tr><th>Ticker</th><th>Company</th><th>Year</th><th>Type</th><th>Status</th><th>Evidence / links</th></tr></thead><tbody>{''.join(items)}</tbody></table></div><small>Page {page_number} / {max(1,(len(subset)+99)//100)} · {len(subset)} matching slots. {nav}</small></section><section><h2>Manage registry / إدارة السجل</h2><details open><summary>Add company</summary>{form('company',token,field('ticker','Ticker')+field('ar','Arabic name')+field('en','English name'),'Save company',lang)}</details><details><summary>Add candidate report</summary>{form('report',token,report_fields+field('source','Source'),'Save candidate',lang)}</details><details><summary>Manual review / المراجعة اليدوية</summary>{form('review',token,report_fields+select('status','Decision',[('reviewed','Reviewed'),('rejected','Rejected')])+field('note','Evidence note'),'Save review',lang)}</details><details><summary>Non-applicable statement / قوائم غير منطبقة</summary>{form('exclude',token,company+field('year','Year',2025,'number')+select('kind','Type',types)+field('reason','Documented reason'),'Exclude slot',lang)}{form('restore',token,company+field('year','Year',2025,'number')+select('kind','Type',types),'Restore slot',lang)}</details><p><a href="/api/review-history">Review history (JSON)</a></p></section><section><h2>Financial ratios / النسب المالية</h2><p>Use reviewed figures in the same currency and units. Leave unknown values blank.</p>{form('ratios',token,ratio_fields,'Calculate',lang)}</section><section><h2>More tools</h2><p>Use the CLI for live link collection, PDF candidate extraction, local Arabic/English OCR, opt-in AI triage, bulk CSV imports and HTML exports. See the included Arabic and English guides.</p></section></main></html>'''

def global_csv(rows):
    """Bounded result export, not an unfiltered database dump."""
    from .globaldb import FIELDS, numeric
    out=io.StringIO()
    writer=csv.DictWriter(out,fieldnames=FIELDS); writer.writeheader()
    for row in rows:
        item={}
        for k in FIELDS:
            value=str(row[k])
            if k=='value':
                try: value=numeric(value)
                except ValueError: value="'"+value
            elif value.lstrip().startswith(('=','+','-','@')) or value.startswith(('\t','\r','\n')):
                value="'"+value
            item[k]=value
        writer.writerow(item)
    return '\ufeff'+out.getvalue()


def render_global(rows,info,lang,entity,concept,as_of):
    ar=lang=='ar'; tr=lambda en,arabic:arabic if ar else en
    title=tr('Global financial facts','البيانات المالية العالمية')
    labels=[('ticker','Ticker','الرمز'),('concept','Financial field','البند المالي'),('start','Period start','بداية الفترة'),('end','Period end','نهاية الفترة'),('value','Value','القيمة'),('unit','Unit','الوحدة'),('filed','Filed','تاريخ الإيداع'),('status','Status','الحالة'),('source','Source','المصدر'),('locator','Evidence','الدليل')]
    form_html=field('entity',tr('Ticker or entity ID','الرمز أو معرف الشركة'),entity,required=False)+field('concept',tr('Concept (exact)','البند (مطابقة تامة)'),concept,required=False)+field('as_of',tr('As of date','حتى تاريخ'),as_of,'date',False)
    body=[]
    for r in rows:
        cells=[]
        for k,_,_ in labels:
            value=ESC(r[k])
            if k=='source':
                safe=core.safe_href(r[k])
                if safe!='#': value=f'<a rel="noopener noreferrer" target="_blank" href="{ESC(safe)}">{value}</a>'
            style='date' if k in ('start','end','filed') else k if k in ('value','source','locator') else ''
            cells.append(f'<td class="{style}">'+value+'</td>')
        body.append('<tr>'+''.join(cells)+'</tr>')
    params=urlencode(dict(entity=entity,concept=concept,as_of=as_of,lang=lang))
    return f'''<!doctype html><html lang="{lang}" dir="{'rtl' if ar else 'ltr'}"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{title}</title><style>{STYLE}</style><header><h1>{title}</h1></header><main><section><nav><a href="/?lang={lang}">{tr('Egyptian registry','السجل المصري')}</a> · <a href="/global?lang={'en' if ar else 'ar'}">{'English' if ar else 'العربية'}</a></nav><h2>{tr('Read-only search','بحث للقراءة فقط')}</h2><p>{tr('Stored companies','الشركات المخزنة')}: {info['companies']} · {tr('Stored facts','القيم المخزنة')}: {info['facts']}</p><form action="/global"><input type="hidden" name="lang" value="{lang}">{form_html}<button>{tr('Search','بحث')}</button></form><p>{tr('At most 500 rows. Blank filing dates are excluded when an as-of date is supplied. Derived values and candidate data require review.','حد العرض 500 سجل. تُستبعد تواريخ الإيداع المفقودة عند اختيار تاريخ محدد. القيم المحسوبة والمرشحة تحتاج إلى مراجعة.')}</p><p><a href="/api/global?{ESC(params)}">JSON</a> · <a href="/global.csv?{ESC(params)}">{tr('Download filtered CSV','تنزيل CSV للنتائج')}</a></p><div class="scroll" role="region" tabindex="0" aria-label="{title}"><table class="global-table"><thead><tr>{''.join('<th scope="col">'+tr(en,ar_label)+'</th>' for _,en,ar_label in labels)}</tr></thead><tbody>{''.join(body)}</tbody></table></div><p>{len(rows)} {tr('rows displayed','سجل معروض')}</p></section></main></html>'''

def render_cells(rows,token,lang):
    from .analysis import LABELS
    ar=lang=='ar';tr=lambda en,a:a if ar else en
    sections=[]
    for r in rows:
        ident=r['id'];c=r['candidate'];ctx=r['context'];history=r['history'];prior=history[-1]['reviewed'] if history else {}
        def hidden(k,v):return f'<input type="hidden" name="{ESC(k)}" value="{ESC(v)}">'
        fields=hidden('id',ident)+hidden('revision',r['revision'])+hidden('lang',lang)+select('decision',tr('Decision','القرار'),[('accepted',tr('Accept / correct','قبول / تصحيح')),('rejected',tr('Reject','رفض'))])
        fields+=field('value',tr('Reviewed value (signed decimal)','القيمة المراجعة (مع الإشارة والكسور)'),prior.get('value',''),required=False)+select('field',tr('Confirm field','تأكيد البند'),[(k,k) for k in LABELS],prior.get('field',c['field']))+field('period',tr('Fiscal year','السنة المالية'),prior.get('period',c['period']))+field('currency',tr('Currency','العملة'),prior.get('currency',ctx['currency']))+select('unit',tr('Unit','الوحدة'),[(k,k) for k in ('units','thousands','millions')],prior.get('unit',ctx['unit']))+field('reviewer',tr('Reviewer','المراجع'))+field('note',tr('Evidence / correction reason','الدليل / سبب التصحيح'))
        fields+=f'<label><input type="checkbox" name="confirmed" value="yes" required> {tr("I checked the original page and context","راجعت الصفحة الأصلية والسياق")}</label>'
        evidence={k:c.get(k) for k in ('glyph_candidate','tesseract_candidate','tesseract_english_candidate','tesseract_grouped_candidate','agreement','abstention_reason','glyph_details')}
        sections.append(f'<section><h2>{ESC(ctx["ticker"])} · {ESC(c["field"])} · {ESC(c["period"])}</h2><p>{tr("Status","الحالة")}: {ESC(r["status"])} · {tr("Page","الصفحة")} {r["page"]} · {ESC(ctx["statement_type"])}</p><small>SHA-256: {ESC(r["doc_hash"])} · {ESC(c["bbox"])} · {ESC(ctx["source"])}</small><p><img alt="{tr("Cell preview","معاينة الخلية")}" src="/cells/image?id={ident}&amp;kind=cell" style="max-width:100%;border:1px solid #aaa"></p><details><summary>{tr("Page preview (check original PDF separately)","معاينة الصفحة (راجع PDF الأصلي أيضًا)")}</summary><img alt="{tr("Page preview","معاينة الصفحة")}" src="/cells/image?id={ident}&amp;kind=page" style="max-width:100%"></details><details open><summary>{tr("OCR candidates (not approved)","اقتراحات OCR غير معتمدة")}</summary><pre>{ESC(json.dumps(evidence,ensure_ascii=False,indent=2))}</pre></details>{form("cells/decide",token,fields,tr("Save review","حفظ المراجعة"))}<details><summary>{tr("Correction history","سجل التصحيحات")}</summary><pre>{ESC(json.dumps(history,ensure_ascii=False,indent=2))}</pre></details></section>')
    return f'<!doctype html><html lang="{lang}" dir="{"rtl" if ar else "ltr"}"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Cell review</title><style>{STYLE}</style><header><h1>{tr("Financial cell review","مراجعة الخلايا المالية")}</h1></header><main><p><a href="/?lang={lang}">{tr("Registry","السجل")}</a> · <a href="/cells?lang={"en" if ar else "ar"}">{"English" if ar else "العربية"}</a> · <a href="/cells/approved.json">{tr("Export reviewed JSON","تصدير المعتمد JSON")}</a></p><p class="notice">{tr("Manual attestations only. No automatic promotion into dated financial facts. Up to 100 cells displayed; import via cell-review-intake.","اعتماد بشري فقط، دون إضافة تلقائية للبيانات التاريخية. يعرض أول 100 خلية؛ الاستيراد عبر cell-review-intake.")}</p>{"".join(sections)}</main></html>'


def handler_factory(db,token,port,global_db=None,review_db=None,local_root=None):
    from . import collection, catalog_view
    root=collection.checked_root(local_root) if local_root is not None else None
    class Handler(BaseHTTPRequestHandler):
        timeout = 15
        def log_message(self, fmt, *args): pass
        def send(self,body,content='text/html; charset=utf-8',status=200,download=None):
            if isinstance(body,str): body=body.encode('utf-8')
            self.send_response(status); self.send_header('Content-Type',content); self.send_header('Content-Length',str(len(body)))
            self.send_header('Cache-Control','no-store'); self.send_header('X-Content-Type-Options','nosniff'); self.send_header('Referrer-Policy','same-origin'); self.send_header('Content-Security-Policy',"default-src 'none'; img-src 'self'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'")
            if download: self.send_header('Content-Disposition',f'attachment; filename="{download}"')
            self.end_headers(); self.wfile.write(body)
        def valid_host(self):
            hosts = self.headers.get_all('Host', [])
            return len(hosts) == 1 and hosts[0] in (f'127.0.0.1:{port}', f'localhost:{port}')
        def do_GET(self):
            if not self.valid_host(): return self.send('Invalid host',status=403)
            try:
                u=urlsplit(self.path); q=parse_qs(u.query,max_num_fields=32); get=lambda k,d='':q.get(k,[d])[0]
                if u.path in ('/catalog','/catalog/pdf','/catalog/cases.csv','/catalog/local.csv'):
                    lang=get('lang','en'); params={k:get(k) for k in ('q','year','kind','status','frequency','page')}
                    if lang not in ('ar','en'):raise ValueError('Invalid language')
                    with core.database(db) as con:
                        if u.path=='/catalog/pdf':
                            if root is None:return self.send('Local root not configured',status=403)
                            return self.send(collection.fetch_local(con,get('id'),root),'application/pdf',download='financial-report.pdf')
                        if u.path=='/catalog':
                            params['page']=params['page'] or '1'
                            return self.send(catalog_view.render(con,token,lang,root,params,global_enabled=global_db is not None,review_enabled=review_db is not None))
                        cases,local=catalog_view.filtered(con,*(params[k] for k in ('q','year','kind','status','frequency')))
                        if u.path=='/catalog/cases.csv':return self.send(collection.csv_text(cases,collection.CASE_FIELDS+('name_ar','name_en')),'text/csv; charset=utf-8',download='research-cases.csv')
                        return self.send(collection.csv_text(local,('sha256','bytes','ticker','year','statement_type','frequency','status','relative_path','review_note')),'text/csv; charset=utf-8',download='local-index.csv')
                if u.path in ('/cells','/cells/image','/cells/approved.json'):
                    if review_db is None:return self.send('Review database not configured',status=404)
                    from . import reviewdb
                    lang=get('lang','en')
                    if lang not in ('ar','en'):raise ValueError('Invalid language')
                    with reviewdb.database(review_db) as rcon:
                        if u.path=='/cells/image':return self.send(reviewdb.image(rcon,get('id'),get('kind')),'image/png')
                        if u.path=='/cells/approved.json':return self.send(json.dumps(reviewdb.approved(rcon),ensure_ascii=False,indent=2),'application/json; charset=utf-8',download='reviewed-cells.json')
                        return self.send(render_cells(reviewdb.list_cells(rcon),token,lang))
                if u.path in ('/global','/api/global','/global.csv'):
                    if global_db is None: return self.send('Global database not configured',status=404)
                    from . import globaldb
                    lang=get('lang','en'); entity=get('entity'); concept=get('concept'); as_of=get('as_of')
                    if lang not in ('ar','en') or any(len(v)>200 for v in (entity,concept,as_of)): raise ValueError('Invalid global query')
                    # Read only, and do not initialize or migrate another database from HTTP.
                    with closing(sqlite3.connect(Path(global_db).resolve().as_uri()+'?mode=ro',uri=True)) as gcon:
                        gcon.row_factory=sqlite3.Row
                        result=globaldb.search(gcon,entity,concept,as_of,limit=500)
                        info=globaldb.summary(gcon) if u.path!='/global.csv' else None
                    if u.path=='/global.csv': return self.send(global_csv(result),'text/csv; charset=utf-8',download='global-facts.csv')
                    if u.path=='/api/global': return self.send(json.dumps({'summary':info,'facts':result},ensure_ascii=False),'application/json; charset=utf-8')
                    return self.send(render_global(result,info,lang,entity,concept,as_of))
                with core.database(db) as con:
                    if u.path=='/reports.csv':
                        out=io.StringIO(); writer=csv.DictWriter(out,fieldnames=core.FIELDS); writer.writeheader()
                        for row in con.execute('SELECT * FROM reports ORDER BY ticker,year,statement_type,url'):
                            writer.writerow({k:("'"+str(row[k]) if str(row[k]).lstrip().startswith(('=','+','-','@','\t','\r','\n')) else row[k]) for k in core.FIELDS})
                        return self.send('\ufeff'+out.getvalue(),'text/csv; charset=utf-8')
                    start,end=core.year_value(get('start',2021)),core.year_value(get('end',2025))
                    if end-start>30: raise ValueError('Dashboard range limited to 31 years')
                    if u.path=='/api/review-history': return self.send(json.dumps([dict(r) for r in con.execute('SELECT * FROM review_history ORDER BY id')],ensure_ascii=False),'application/json; charset=utf-8')
                    if u.path=='/api/inventory': return self.send(json.dumps(registry.inventory_rows(con),ensure_ascii=False),'application/json; charset=utf-8')
                    if u.path=='/api/coverage': return self.send(json.dumps(core.coverage(con,start,end),ensure_ascii=False),'application/json; charset=utf-8')
                    if u.path!='/': return self.send('Not found',status=404)
                    page=render(con,token,start,end,get('q'),get('kind'),get('status'),lang=get('lang','en'),page_number=int(get('page','1')))
                    page=page.replace('</header>',f'<nav><a style="color:white" href="/catalog?lang={ESC(get("lang","en"))}">Report catalog / دليل التقارير</a></nav></header>',1)
                    if global_db is not None: page=page.replace('</header>',f'<nav><a style="color:white" href="/global?lang={ESC(get("lang","en"))}">Global facts / البيانات العالمية</a></nav></header>',1)
                    if review_db is not None:page=page.replace('</header>',f'<nav><a style="color:white" href="/cells?lang={ESC(get("lang","en"))}">Cell review / مراجعة الخلايا</a></nav></header>',1)
                    return self.send(page)
            except (ValueError,OSError,sqlite3.Error) as e: return self.send(ESC(e),status=400)
        def do_POST(self):
            if not self.valid_host(): return self.send('Invalid host',status=403)
            try:
                if len(self.headers.get_all('Origin', [])) > 1:
                    return self.send('Ambiguous origin', status=403)
                if self.headers.get_all('Transfer-Encoding') or len(self.headers.get_all('Content-Length', [])) != 1:
                    return self.send('Invalid body framing', status=400)
                origin=self.headers.get('Origin')
                if origin and origin not in (f'http://127.0.0.1:{port}',f'http://localhost:{port}'): return self.send('Invalid origin',status=403)
                if self.headers.get_content_type()!='application/x-www-form-urlencoded': raise ValueError('Invalid content type')
                size=int(self.headers.get('Content-Length','0'))
                if not 0<size<=64000: raise ValueError('Invalid form size')
                q=parse_qs(self.rfile.read(size).decode('utf-8'),keep_blank_values=True,max_num_fields=32); get=lambda k,d='':q.get(k,[d])[0]
                if any(len(values) != 1 for values in q.values()):
                    raise ValueError('Repeated form field')
                if not secrets.compare_digest(get('csrf').encode('utf-8'),token.encode('utf-8')): return self.send('Invalid token',status=403)
                if self.path=='/cells/decide':
                    if review_db is None:return self.send('Review database not configured',status=404)
                    from . import reviewdb
                    lang=get('lang')
                    if lang not in ('ar','en'):raise ValueError('Invalid language')
                    with reviewdb.database(review_db) as rcon:
                        reviewdb.decide(rcon,get('id'),int(get('revision')),get('decision'),get('reviewer'),get('note'),value=get('value'),field=get('field'),period=get('period'),currency=get('currency'),unit=get('unit'),confirmed=get('confirmed')=='yes')
                    self.send_response(303);self.send_header('Location','/cells?lang=ar' if lang == 'ar' else '/cells?lang=en');self.end_headers();return
                lang=get('lang','en')
                if lang not in ('ar','en'):raise ValueError('Invalid language')
                if self.path=='/catalog/scan':
                    if root is None:return self.send('Local root not configured',status=403)
                    with core.database(db) as con:
                        result=collection.scan(con,root,limit=2500)
                        return self.send(catalog_view.render(con,token,lang,root,{},json.dumps(result['counts'],ensure_ascii=False),global_enabled=global_db is not None,review_enabled=review_db is not None))
                with core.database(db) as con:
                    if self.path=='/company': core.add_company(con,get('ticker'),get('ar'),get('en'))
                    elif self.path=='/report': core.add_report(con,*(get(k) for k in ('ticker','year','kind','url','source')))
                    elif self.path=='/review': core.review_report(con,*(get(k) for k in ('ticker','year','kind','url','status','note')))
                    elif self.path=='/exclude': core.set_exclusion(con,get('ticker'),get('year'),get('kind'),get('reason'))
                    elif self.path=='/restore': core.set_exclusion(con,get('ticker'),get('year'),get('kind'))
                    elif self.path=='/ratios':
                        result=ratios({k:v[0] for k,v in q.items() if k not in ('csrf','lang')})
                        return self.send(f'<!doctype html><meta charset="utf-8"><style>{STYLE}</style><main><section><h1>Calculated ratios</h1><pre>{ESC(json.dumps(result,indent=2))}</pre><a href="/?lang={lang}">Back / رجوع</a></section></main>')
                    else: return self.send('Not found',status=404)
                self.send_response(303); self.send_header('Location','/?lang=ar' if lang == 'ar' else '/?lang=en'); self.end_headers()
            except (ValueError,TypeError,OSError,sqlite3.Error,ArithmeticError) as e: return self.send(f'<!doctype html><meta charset="utf-8"><p>{ESC(e)}</p><a href="/">Back</a>',status=400)
    return Handler

def serve(db,port=8765,global_db=None,review_db=None,local_root=None):
    if not 1024<=port<=65535: raise ValueError('Use a port between 1024 and 65535')
    with ThreadingHTTPServer(('127.0.0.1',port),handler_factory(db,secrets.token_hex(32),port,global_db,review_db,local_root)) as server:
        print(f'Open http://127.0.0.1:{port} — Ctrl+C to stop',flush=True)
        try: server.serve_forever()
        except KeyboardInterrupt: pass
