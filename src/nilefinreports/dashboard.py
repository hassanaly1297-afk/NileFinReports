"""Local-only browser interface, with an in-memory CSRF token."""
import csv
import http.client
import html
import io
import json
import re
import secrets
import sqlite3
import threading
from collections import OrderedDict
from collections import Counter
from pathlib import Path
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from http.cookies import SimpleCookie, CookieError
from urllib.parse import parse_qs, urlencode, urlsplit
from . import core, registry, research_ui, batch
from .analysis import ratios
from .i18n import translator, translate, label, error_message

ESC=lambda v: html.escape(str(v),quote=True)
STYLE='''body{font:16px system-ui,sans-serif;background:#f3f6f8;color:#17324a;margin:0}header{background:#12394d;color:white;padding:24px}main{max-width:1180px;margin:auto;padding:20px}section{background:white;border:1px solid #dae4e9;border-radius:12px;padding:18px;margin:14px 0}h1,h2,h3{margin:.25em 0 .6em}small{color:#536879}label{display:block;font-weight:600;font-size:14px}input,select,button{font:inherit;padding:8px;border:1px solid #aabcc6;border-radius:6px;max-width:100%;box-sizing:border-box}button{background:#126b73;color:white;border:0;cursor:pointer}form{display:flex;flex-wrap:wrap;align-items:end;gap:12px}table{width:100%;border-collapse:collapse;font-size:14px}th,td{border-bottom:1px solid #dbe3e8;padding:10px;text-align:start;vertical-align:top;overflow-wrap:anywhere}th{background:#edf4f5}a{color:#075b86} .metrics{display:flex;gap:12px;flex-wrap:wrap}.metric{flex:1;min-width:105px;background:#eff6f7;padding:14px;border-radius:8px}.metric strong{font-size:28px;display:block}.notice{background:#fff4d8;padding:12px;border-radius:8px}.scroll{overflow:auto;max-width:100%;overscroll-behavior-inline:contain}.scroll:focus{outline:3px solid #126b73;outline-offset:2px}.global-table{min-width:1460px;table-layout:fixed}.global-table th,.global-table td{box-sizing:border-box}.global-table th:nth-child(1){width:76px}.global-table th:nth-child(2){width:130px}.global-table th:nth-child(3),.global-table th:nth-child(4),.global-table th:nth-child(7){width:112px}.global-table th:nth-child(5){width:143px}.global-table th:nth-child(6){width:70px}.global-table th:nth-child(8){width:150px}.global-table th:nth-child(9){width:230px}.global-table th:nth-child(10){width:280px}.global-table td:nth-child(1),.global-table td:nth-child(6){white-space:nowrap}.global-table th{overflow-wrap:normal}@media(max-width:600px){header{padding:16px}main{padding:10px}section{padding:12px}form{gap:8px}input,select{max-width:100%}.metric{min-width:90px}}.global-table .value,.global-table .date{white-space:nowrap;font-variant-numeric:tabular-nums;direction:ltr;unicode-bidi:isolate}.global-table .source,.global-table .locator{overflow-wrap:anywhere}details{margin:12px 0}summary{cursor:pointer}textarea{width:100%;min-height:100px}pre{white-space:pre-wrap;overflow-wrap:anywhere}header nav a{color:white;margin-inline-end:12px}header nav{margin-top:12px;line-height:2}button:hover{background:#0c4f57}a:focus-visible,button:focus-visible,input:focus-visible,select:focus-visible,summary:focus-visible{outline:3px solid #0a7988;outline-offset:3px}.number{font-variant-numeric:tabular-nums;direction:ltr;text-align:end}summary{padding:8px}'''

def field(name,label,value='',kind='text',required=True):
    return f'<label>{ESC(label)}<br><input name="{ESC(name)}" type="{kind}" autocomplete="off" value="{ESC(value)}" {"required" if required else ""}></label>'

def select(name,label,options,selected=''):
    return f'<label>{ESC(label)}<br><select name="{ESC(name)}">'+''.join(f'<option value="{ESC(v)}" {"selected" if v==selected else ""}>{ESC(t)}</option>' for v,t in options)+'</select></label>'

def form(action,token,body,label,lang='en'):
    language = '' if action == 'cells/decide' else f'<input type="hidden" name="lang" value="{ESC(lang)}">'
    return f'<form method="post" autocomplete="off" action="/{action}"><input type="hidden" name="csrf" value="{ESC(token)}">{language}{body}<button>{ESC(label)}</button></form>'

def render(con,token,start=2021,end=2025,query='',kind='',status='',message='',lang='en',page_number=1):
    tr=translator(lang)
    rows=core.coverage(con,start,end); counts=Counter(r['status'] for r in rows)
    subset=[r for r in rows if (not query or query.casefold() in ' '.join((r['ticker'],r['name_ar'],r['name_en'])).casefold()) and (not kind or r['statement_type']==kind) and (not status or r['status']==status)]
    types=[(k,label(lang,k)) for k in core.TYPES]
    companies=[(r['ticker'],r['ticker']+' — '+r['name_ar' if lang=='ar' else 'name_en']) for r in con.execute('SELECT * FROM companies ORDER BY ticker')]
    company=select('ticker',tr('Company'),companies)
    report_fields=company+field('year',tr('Year'),2025,'number')+select('kind',tr('Type'),types)+field('url',tr('Report URL'),'','url')
    filters=field('start',tr('From'),start,'number')+field('end',tr('To'),end,'number')+field('q',tr('Company search'),query,required=False)+select('kind',tr('Type'),[('',tr('All'))]+types,kind)+select('status',tr('Status'),[('',tr('All'))]+[(s,label(lang,s)) for s in ('reviewed','candidate','missing','not_applicable')],status)
    if lang not in ('ar','en'): raise ValueError('Invalid language')
    if not 1<=page_number<=10000: raise ValueError('Invalid page number')
    inherited={(r['ticker'],r['year'],r['statement_type']):r for r in registry.inventory_rows(con)}
    items=[]
    offset=(page_number-1)*100
    for r in subset[offset:offset+100]:
        links=''.join(f'<div><a rel="noopener noreferrer" target="_blank" href="{ESC(core.safe_href(l["url"]))}">{ESC(l["source"])}</a> · {ESC(label(lang,l["status"]))} <small>{ESC(l["note"])}</small></div>' for l in r['links'])
        prior=inherited.get((r['ticker'],r['year'],r['statement_type']),{})
        history=ESC(label(lang,prior.get('prior_status','')))+' '+ESC(prior.get('evidence',''))
        items.append(f'<tr><td>{ESC(r["ticker"])}</td><td>{ESC(r["name_ar"])}<br><small>{ESC(r["name_en"])}</small></td><td>{r["year"]}</td><td>{ESC(label(lang,r["statement_type"]))}</td><td>{ESC(label(lang,r["status"]))}<br><small>{history}</small></td><td>{(ESC(r["exclusion_reason"] or "")+" "+links).strip() or "—"}</td></tr>')
    message_html=f'<p class="notice">{ESC(message)}</p>' if message else ''
    metrics=''.join(f'<div class="metric"><small>{s}</small><strong>{n}</strong></div>' for s,n in [(tr('Expected slots'),len(rows)-counts['not_applicable']),(tr('Not applicable'),counts['not_applicable']),(tr('Reviewed'),counts['reviewed']),(tr('Candidates'),counts['candidate']),(tr('Missing'),counts['missing'])])
    ratio_fields=''.join(field(k,label(lang,k),required=False) for k in research_ui.FIELDS)
    params={'start':start,'end':end,'q':query,'kind':kind,'status':status,'lang':lang}
    nav=' '.join(f'<a href="/?{ESC(urlencode({**params,"page":p}))}">{p}</a>' for p in range(1,max(1,(len(subset)+99)//100)+1))
    language_links=' · '.join(f'<a href="/?{ESC(urlencode({**params,"lang":l}))}">{label}</a>' for l,label in [('ar','العربية'),('en','English')])
    direction='rtl' if lang=='ar' else 'ltr'
    return f'''<!doctype html><html lang="{lang}" dir="{direction}"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>NileFinReports</title><style>{STYLE}</style><header><h1>NileFinReports</h1>{tr("Financial statement research workspace")} <nav>{language_links}</nav></header><main>{message_html}<section><h2>{tr('Coverage')}</h2><div class="metrics">{metrics}</div><p><small>{tr('Both statement types are expected by default; documented exclusions are not counted as expected. Reviewed records contain a manual note, not independent verification.')}</small></p><form action="/" method="get"><input type="hidden" name="lang" value="{lang}">{filters}<button>{tr('Filter')}</button></form><p><a href="/reports.csv">{tr('Download CSV')}</a> · <a href="/api/coverage?{urlencode({'start':start,'end':end})}">{tr('JSON API')}</a></p><div class="scroll" role="region" tabindex="0" aria-label="{tr('Financial report coverage')}"><table><thead><tr><th>{tr('Ticker')}</th><th>{tr('Company')}</th><th>{tr('Year')}</th><th>{tr('Type')}</th><th>{tr('Status')}</th><th>{tr('Evidence / links')}</th></tr></thead><tbody>{''.join(items)}</tbody></table></div><small>{tr("Page")} {page_number} / {max(1,(len(subset)+99)//100)} · {len(subset)} {tr("matching slots.")} {nav}</small></section><section><h2>{tr('Manage registry')}</h2><details open><summary>{tr('Add company')}</summary>{form('company',token,field('ticker',tr('Ticker'))+field('ar',tr('Arabic name'))+field('en',tr('English name')),tr('Save company'),lang)}</details><details><summary>{tr('Add candidate report')}</summary>{form('report',token,report_fields+field('source',tr('Source')),tr('Save candidate'),lang)}</details><details><summary>{tr('Manual review')}</summary>{form('review',token,report_fields+select('status',tr('Decision'),[('reviewed',tr('Reviewed')),('rejected',tr('Rejected'))])+field('note',tr('Evidence note')),tr('Save review'),lang)}</details><details><summary>{tr('Non-applicable statement')}</summary>{form('exclude',token,company+field('year',tr('Year'),2025,'number')+select('kind',tr('Type'),types)+field('reason',tr('Documented reason')),tr('Exclude slot'),lang)}{form('restore',token,company+field('year',tr('Year'),2025,'number')+select('kind',tr('Type'),types),tr('Restore slot'),lang)}</details><p><a href="/history?lang={lang}">{tr('Review history')}</a></p></section><section><h2>{tr('Financial ratios')}</h2><p>{tr('Use reviewed figures in the same currency and units. Leave unknown values blank.')}</p>{form('ratios',token,ratio_fields,tr('Calculate'),lang)}</section><section><h2>{tr('Research workflow')}</h2><p><a href="/catalog?lang={lang}">{tr('Import and review reports')}</a> · <a href="/research/panel?lang={lang}">{tr('Research panel')}</a> · <a href="/research/batch?lang={lang}">{tr('Batch ratios')}</a> · <a href="/research/search?lang={lang}">{tr('Online sources')}</a> · <a href="/research/ocr?lang={lang}">{tr('OCR diagnostics')}</a></p><p>{tr('Index → confirm identity → extract candidates → review values → export. Only reviewed transcriptions enter the research panel.')}</p></section></main></html>'''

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
    ar=lang=='ar'; tr=translator(lang)
    title=tr('Global financial facts')
    labels=[('ticker','Ticker','الرمز'),('concept','Financial field','البند المالي'),('start','Period start','بداية الفترة'),('end','Period end','نهاية الفترة'),('value','Value','القيمة'),('unit','Unit','الوحدة'),('filed','Filed','تاريخ الإيداع'),('status','Status','الحالة'),('source','Source','المصدر'),('locator','Evidence','الدليل')]
    form_html=field('entity',tr('Ticker or entity ID'),entity,required=False)+field('concept',tr('Concept (exact)'),concept,required=False)+field('as_of',tr('As of date'),as_of,'date',False)
    body=[]
    for r in rows:
        cells=[]
        for k,_,_ in labels:
            value=ESC(label(lang,r[k]) if k in ('concept','status') else r[k])
            if k=='source':
                safe=core.safe_href(r[k])
                if safe!='#': value=f'<a rel="noopener noreferrer" target="_blank" href="{ESC(safe)}">{value}</a>'
            style='date' if k in ('start','end','filed') else k if k in ('value','source','locator') else ''
            cells.append(f'<td class="{style}">'+value+'</td>')
        body.append('<tr>'+''.join(cells)+'</tr>')
    params=urlencode(dict(entity=entity,concept=concept,as_of=as_of,lang=lang))
    return f'''<!doctype html><html lang="{lang}" dir="{'rtl' if ar else 'ltr'}"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{title}</title><style>{STYLE}</style><header><h1>{title}</h1></header><main><section><nav><a href="/?lang={lang}">{tr('Egyptian registry')}</a> · <a href="/global?lang={'en' if ar else 'ar'}">{'English' if ar else 'العربية'}</a></nav><h2>{tr('Read-only search')}</h2><p>{tr('Stored companies')}: {info['companies']} · {tr('Stored facts')}: {info['facts']}</p><form action="/global"><input type="hidden" name="lang" value="{lang}">{form_html}<button>{tr('Search')}</button></form><p>{tr('At most 500 rows. Blank filing dates are excluded when an as-of date is supplied. Derived values and candidate data require review.')}</p><p><a href="/api/global?{ESC(params)}">JSON</a> · <a href="/global.csv?{ESC(params)}">{tr('Download filtered CSV')}</a></p><div class="scroll" role="region" tabindex="0" aria-label="{title}"><table class="global-table"><thead><tr>{''.join('<th scope="col">'+tr(en,ar_label)+'</th>' for _,en,ar_label in labels)}</tr></thead><tbody>{''.join(body)}</tbody></table></div><p>{len(rows)} {tr('rows displayed')}</p></section></main></html>'''

def render_cells(rows,token,lang):
    from .analysis import LABELS
    ar=lang=='ar';tr=translator(lang)
    sections=[]
    for r in rows:
        ident=r['id'];c=r['candidate'];ctx=r['context'];history=r['history'];prior=history[-1]['reviewed'] if history else {}
        def hidden(k,v):return f'<input type="hidden" name="{ESC(k)}" value="{ESC(v)}">'
        fields=hidden('id',ident)+hidden('revision',r['revision'])+hidden('lang',lang)+select('decision',tr('Decision'),[('accepted',tr('Accept / correct')),('rejected',tr('Reject'))])
        fields+=field('value',tr('Reviewed value (signed decimal)'),prior.get('value',''),required=False)+select('field',tr('Confirm field'),[(k,label(lang,k)) for k in LABELS],prior.get('field',c['field']))+field('period',tr('Fiscal year'),prior.get('period',c['period']))+field('currency',tr('Currency'),prior.get('currency',ctx['currency']))+select('unit',tr('Unit'),[(k,label(lang,k)) for k in ('units','thousands','millions')],prior.get('unit',ctx['unit']))+field('reviewer',tr('Reviewer'))+field('note',tr('Evidence / correction reason'))
        fields+=f'<label><input type="checkbox" name="confirmed" value="yes" required> {tr("I checked the original page and context")}</label>'
        evidence={k:c.get(k) for k in ('glyph_candidate','tesseract_candidate','tesseract_english_candidate','tesseract_grouped_candidate','agreement','abstention_reason')}
        evidence_table='<table><tbody>'+''.join('<tr><th>'+ESC(label(lang,k))+'</th><td>'+ESC(label(lang,v) if isinstance(v,bool) else v if v is not None else tr('Unavailable'))+'</td></tr>' for k,v in evidence.items())+'</tbody></table>'
        history_table='<table><thead><tr>'+''.join('<th>'+tr(e,a)+'</th>' for e,a in [('Revision','الإصدار'),('Decision','القرار'),('Value','القيمة'),('Reviewer','المراجع'),('Note','الملاحظة'),('Date','التاريخ')])+'</tr></thead><tbody>'+''.join('<tr>'+''.join('<td>'+ESC(v)+'</td>' for v in (e['revision'],label(lang,e['decision']),e['reviewed'].get('value','—'),e['reviewer'],e['note'],e['recorded_at']))+'</tr>' for e in history)+'</tbody></table>'
        sections.append(f'<section><h2>{ESC(ctx["ticker"])} · {ESC(label(lang,c["field"]))} · {ESC(c["period"])}</h2><p>{tr("Status")}: {ESC(label(lang,r["status"]))} · {tr("Page","الصفحة")} {r["page"]} · {ESC(label(lang,ctx["statement_type"]))}</p><small>SHA-256: {ESC(r["doc_hash"])} · {ESC(c["bbox"])} · {ESC(ctx["source"])}</small><p><img alt="{tr("Cell preview")}" src="/cells/image?id={ident}&amp;kind=cell" style="max-width:100%;border:1px solid #aaa"></p><details><summary>{tr("Page preview (check original PDF separately)")}</summary><img alt="{tr("Page preview")}" src="/cells/image?id={ident}&amp;kind=page" style="max-width:100%"></details><details open><summary>{tr("OCR candidates (not approved)")}</summary>{evidence_table}</details>{form("cells/decide",token,fields,tr("Save review"))}<details><summary>{tr("Correction history")}</summary>{history_table}</details></section>')
    return f'<!doctype html><html lang="{lang}" dir="{"rtl" if ar else "ltr"}"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>{tr("Cell review")}</title><style>{STYLE}</style><header><h1>{tr("Financial cell review")}</h1></header><main><p><a href="/?lang={lang}">{tr("Registry")}</a> · <a href="/cells?lang={"en" if ar else "ar"}">{"English" if ar else "العربية"}</a> · <a href="/cells/approved.json">{tr("Export reviewed JSON")}</a></p><p class="notice">{tr("Manual attestations only. No automatic promotion into dated financial facts. Up to 100 cells displayed; import via cell-review-intake.")}</p>{"".join(sections)}</main></html>'


def scan_message(result,lang):
    tr=translator(lang)
    message=' · '.join(f'{label(lang,k)}: {v}' for k,v in result['counts'].items()) or tr('No PDFs found')
    if result['errors']:
        message+=' · '+'; '.join(f'{e["path"]}: {error_message(lang,e["reason"])}' for e in result['errors'][:5])
    return message


def handler_factory(db,token,port,global_db=None,review_db=None,local_root=None):
    from . import collection, catalog_view, report_library
    root=collection.checked_root(local_root) if local_root is not None else None
    managed=report_library.managed_root(db)
    roots=(root,managed)
    # Keep post results in a small per-server cache. IDs, not financial values, go in URLs.
    results=OrderedDict()
    result_lock=threading.Lock()
    scan_lock=threading.Lock()
    def remember(value):
        key=secrets.token_hex(16)
        with result_lock:
            results[key]=value
            while len(results)>32:results.popitem(last=False)
        return key
    class Handler(BaseHTTPRequestHandler):
        timeout = 15
        def log_message(self, fmt, *args): pass
        def preferred_language(self):
            try:
                cookies=SimpleCookie(self.headers.get('Cookie',''))
                value=cookies.get('nfr_locale')
                return value.value if value is not None and value.value in ('en','ar') else 'en'
            except CookieError:
                return 'en'
        def set_language(self,lang):
            if lang not in ('ar','en'):raise ValueError('Invalid language')
            self.language=lang
        def locale_cookie(self):
            if getattr(self,'locale_selected',False) and getattr(self,'language',None) in ('ar','en'):
                # Only a non-secret locale preference, not an authentication cookie.
                if self.language == 'ar':
                    self.send_header('Set-Cookie','nfr_locale=ar; Path=/; Max-Age=31536000; SameSite=Strict; HttpOnly')
                else:
                    self.send_header('Set-Cookie','nfr_locale=en; Path=/; Max-Age=31536000; SameSite=Strict; HttpOnly')
        def failure(self,error,status=400):
            lang=getattr(self,'language','en');tr=translator(lang)
            body=f'<!doctype html><html lang="{lang}" dir="{"rtl" if lang=="ar" else "ltr"}"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{tr("Request error")}</title><style>{STYLE}</style><main><section><h1>{tr("Request error")}</h1><p>{ESC(error_message(lang,error))}</p><a href="/home?lang={lang}">{tr("Back to workspace")}</a></section></main></html>'
            return self.send(body,status=status)
        def send(self,body,content='text/html; charset=utf-8',status=200,download=None,inline=None):
            if isinstance(body,str):
                if content.startswith('text/html') and 'data-locale-switch' in body:
                    switch='en' if self.language=='ar' else 'ar'
                    u=urlsplit(self.path)
                    # Do not reflect a request target as a redirect. Only known local
                    # view paths and named filter/result parameters may be retained.
                    views={'/home','/research/report','/research/panel','/research/batch',
                           '/research/batch-result','/research/search','/research/saved-sources',
                           '/research/provider-result','/research/search-many-result','/research/search-result',
                           '/research/import-result','/research/ocr','/research/models','/research/models-result','/research/project-result','/history','/ratios/result'}
                    path=u.path if u.path in views else '/home'
                    # These requests already parsed and validated the query; if
                    # rendering a different page, retain no query parameters.
                    params={k:v[0] for k,v in parse_qs(u.query,max_num_fields=32).items()
                            if k in {'id','result','q','year','kind','status','frequency','page','companies','start','end','scope'}}
                    dest=path+'?'+urlencode({**params,'lang':switch})
                    body=body.replace(f'data-locale-switch href="/home?lang={switch}"',f'href="{ESC(dest)}"',1)
                body=body.encode('utf-8')
            self.send_response(status); self.locale_cookie(); self.send_header('Content-Type',content); self.send_header('Content-Length',str(len(body)))
            self.send_header('Cache-Control','no-store'); self.send_header('X-Content-Type-Options','nosniff'); self.send_header('Referrer-Policy','same-origin'); self.send_header('Content-Security-Policy',"default-src 'none'; img-src 'self'; style-src 'unsafe-inline'; script-src 'self'; connect-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'")
            if download: self.send_header('Content-Disposition',f'attachment; filename="{download}"')
            elif inline: self.send_header('Content-Disposition',f'inline; filename="{inline}"')
            self.end_headers(); self.wfile.write(body)
        def redirect(self,route,result=None):
            # The header contains a fixed local route, a literal locale and,
            # when needed, a cryptographically generated server-side result ID.
            # Request-derived report IDs and filters never enter this header.
            # They are retained in the bounded result cache and resolved on GET.
            if route not in (
                '/', '/catalog', '/research/report', '/research/import-result',
                '/research/project-result', '/research/models-result',
                '/research/batch-result', '/research/provider-result',
                '/research/search-many-result', '/research/search-result', '/ratios/result',
            ):
                raise ValueError('Invalid redirect')
            if result is not None and not re.fullmatch('[0-9a-f]{32}',result):
                raise ValueError('Invalid result')
            location=route+('?lang=ar' if self.language=='ar' else '?lang=en')
            if result is not None:
                location+='&result='+result
            self.send_response(303);self.locale_cookie()
            self.send_header('Location',location)
            self.send_header('Cache-Control','no-store');self.end_headers()
        def report_redirect(self,digest,params):
            return self.redirect('/research/report',remember(('report-nav',digest,params)))
        def valid_host(self):
            hosts = self.headers.get_all('Host', [])
            return len(hosts) == 1 and hosts[0] in (f'127.0.0.1:{port}', f'localhost:{port}')
        def do_GET(self):
            if not self.valid_host(): return self.failure('Invalid host',status=403)
            self.language=self.preferred_language()
            try:
                u=urlsplit(self.path); q=parse_qs(u.query,max_num_fields=32); get=lambda k,d='':q.get(k,[d])[0]
                self.set_language(get('lang',self.language));lang=self.language;tr=translator(lang);self.locale_selected='lang' in q and u.path not in ('/catalog/pdf','/cells/image','/research/intake.js')
                if u.path=='/research/report' and not get('id') and get('result'):
                    with result_lock: nav=results.get(get('result'))
                    if not nav or nav[0]!='report-nav':
                        return self.failure('Result expired; open the catalog',status=404)
                    q={k:[v] for k,v in nav[2].items()}
                    q.update(id=[nav[1]],lang=[lang])
                    self.path='/research/report?'+urlencode({k:v[0] for k,v in q.items()})
                if u.path=='/catalog' and get('result'):
                    with result_lock: saved=results.get(get('result'))
                    if saved and saved[0]=='scan' and len(saved)>2:
                        for k,v in saved[2].items():
                            if k not in q:q[k]=[v]
                        self.path='/catalog?'+urlencode({k:v[0] for k,v in q.items()})
                if u.path=='/research/intake.js':
                    from .intake_ui import SCRIPT
                    return self.send(SCRIPT,'text/javascript; charset=utf-8')
                if u.path=='/home':
                    lang=get('lang',self.language)
                    if lang not in ('ar','en'):raise ValueError('Invalid language')
                    with core.database(db) as con:
                        return self.send(report_library.render_home(con,token,lang,root))
                if u.path in ('/catalog','/catalog/pdf','/catalog/cases.csv','/catalog/local.csv'):
                    lang=get('lang',self.language); params={k:get(k) for k in ('q','year','kind','status','frequency','page')}
                    if lang not in ('ar','en'):raise ValueError('Invalid language')
                    with core.database(db) as con:
                        if u.path=='/catalog/pdf':
                            active=report_library.root_for(con,get('id'),roots)
                            data=collection.fetch_local(con,get('id'),active)
                            if get('view')=='inline':return self.send(data,'application/pdf',inline='financial-report.pdf')
                            return self.send(data,'application/pdf',download='financial-report.pdf')
                        if u.path=='/catalog':
                            params['page']=params['page'] or '1'
                            with result_lock: report=results.get(get('result'))
                            message=scan_message(report[1],lang) if report and report[0]=='scan' else ''
                            return self.send(catalog_view.render(con,token,lang,root,params,message,managed=managed,authorized=report_library.authorized_roots(con,roots),global_enabled=global_db is not None,review_enabled=review_db is not None))
                        cases,local=catalog_view.filtered(con,*(params[k] for k in ('q','year','kind','status','frequency')))
                        if u.path=='/catalog/cases.csv':return self.send(collection.csv_text(cases,collection.CASE_FIELDS+('name_ar','name_en')),'text/csv; charset=utf-8',download='research-cases.csv')
                        return self.send(collection.csv_text(local,('sha256','bytes','ticker','year','statement_type','frequency','status','relative_path','review_note')),'text/csv; charset=utf-8',download='local-index.csv')
                if u.path.startswith('/research/') or u.path in ('/history','/ratios/result'):
                    lang=get('lang',self.language)
                    if lang not in ('ar','en'):raise ValueError('Invalid language')
                    with core.database(db) as con:
                        if u.path=='/research/import-result':
                            with result_lock:item=results.get(get('result'))
                            if not item or item[0]!='intake':return self.failure('Result expired; open the catalog',status=404)
                            return self.send(report_library.render_outcomes(item[1],lang))
                        if u.path=='/research/report':
                            active=report_library.root_for(con,get('id'),roots)
                            params=urlencode({**{k:get(k) for k in ('q','year','kind','status','frequency','page')},'lang':lang})
                            return self.send(research_ui.render_document(con,get('id'),active,token,lang,params))
                        if u.path=='/research/panel':return self.send(research_ui.render_panel(con,lang,*(get(k) for k in ('companies','start','end','scope')),token=token))
                        if u.path=='/research/panel.xlsx':return self.send(research_ui.export_panel(con,'xlsx',*(get(k) for k in ('companies','start','end','scope')),lang=lang),'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',download='research-panel.xlsx')
                        if u.path=='/research/evidence.csv':return self.send(research_ui.export_panel(con,'csv',*(get(k) for k in ('companies','start','end','scope'))),'text/csv; charset=utf-8',download='research-evidence.csv')
                        if u.path=='/research/project-result':
                            with result_lock:item=results.get(get('result'))
                            if not item or item[0]!='project':return self.failure('Result expired; open the catalog',status=404)
                            result=item[1]
                            body='<section><h2>'+tr('Research cases saved')+'</h2><p>'+ESC(result['snapshot'][8:])+'</p><p>'+tr('Created cases')+': '+str(result['created'])+' · '+tr('Existing cases retained')+': '+str(result['unchanged'])+' · '+tr('Total cases')+': '+str(result['total'])+'</p><p><a href="/catalog?lang='+lang+'">'+tr('Financial reports')+'</a></p></section>'
                            return self.send(research_ui.shell(tr('Research project'),lang,body))
                        if u.path=='/research/models':
                            return self.send(research_ui.render_models(lang,token))
                        if u.path=='/research/models-result':
                            with result_lock:item=results.get(get('result'))
                            if not item or item[0]!='models':return self.failure('Result expired; calculate again',status=404)
                            return self.send(research_ui.render_model_result(item[1],lang))
                        if u.path=='/research/ocr':
                            from . import ocr
                            try:
                                langs=ocr.available_languages()
                                missing=sorted({'eng','ara','fas'}-set(langs))
                                msg=tr('Installed languages')+': '+(', '.join(langs) or '—')
                                msg+=' · '+tr('Missing recommended packs')+': '+(', '.join(missing) or tr('None'))
                            except ValueError as exc:msg=error_message(lang,exc)
                            return self.send(research_ui.shell(tr('OCR diagnostics','تشخيص التعرف الضوئي'),lang,'<section><p>'+ESC(msg)+'</p><p>'+tr('Text OCR and financial extraction are different capabilities.')+'</p></section>'))
                        if u.path=='/research/batch':
                            ar=lang=='ar'
                            body='<section><p>'+(translate(lang,'Download the template, enter your reviewed figures, then copy the headers and rows from Excel and paste them here. Keep currency, units and periods consistent.'))+'</p><p><a href="/research/batch-template.xlsx?lang='+lang+'">'+tr("Excel template")+'</a></p>'+form('research/batch',token,'<label>'+tr("CSV or Excel TSV")+'<textarea name="data" required></textarea></label><label><input type="checkbox" name="confirmed" value="yes" required> '+tr("Reviewed inputs")+'</label>',tr('Calculate'),lang)+'</section>'
                            body+=f'<section><form action="/research/batch-upload" method="post" enctype="multipart/form-data"><input type="hidden" name="csrf" value="{token}"><input type="hidden" name="lang" value="{lang}"><label>Excel / CSV<input type="file" name="files" accept=".xlsx,.csv" required></label><label><input type="checkbox" name="confirmed" value="yes" required> {tr("Trusted workbook and reviewed inputs")}</label><button>{tr("Import and calculate")}</button></form></section>'
                            return self.send(research_ui.shell(translate(lang,'Batch ratios'),lang,body))
                        if u.path=='/research/batch-template.xlsx':return self.send(batch.workbook(lang=lang),'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',download='financial-ratios-template.xlsx')
                        if u.path in ('/research/batch-result','/research/batch-result.xlsx','/research/batch-result.csv'):
                            rid=get('result')
                            with result_lock:item=results.get(rid)
                            if not item or item[0]!='batch':return self.failure('Result expired; calculate again',status=404)
                            if u.path.endswith('.csv'):return self.send(collection.csv_text(item[1],batch.RESULT),'text/csv; charset=utf-8',download='batch-ratios.csv')
                            if u.path.endswith('.xlsx'):return self.send(batch.workbook(item[1],lang=lang),'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',download='batch-ratios.xlsx')
                            body=f'<section><p>{len(item[1])} {tr("cases")}</p><a href="/research/batch-result.xlsx?result={rid}&amp;lang={lang}">{tr("Download Excel")}</a> · <a href="/research/batch-result.csv?result={rid}&amp;lang={lang}">CSV</a></section>'
                            for row in item[1][:50]:
                                body+=f'<section><h2>{ESC(row["ticker"])} · {row["year"]} · {ESC(label(lang,row["statement_type"]))} · {ESC(row["currency"])}</h2>'+research_ui.ratio_table(row,lang)+'</section>'
                            return self.send(research_ui.shell(translate(lang,'Batch ratios'),lang,body))
                        if u.path=='/research/search':
                            ar=lang=='ar';body='<section><p>'+(translate(lang,'Enter a public investor-relations or disclosure page. The site is contacted only after you confirm; results are candidate links, not authenticated reports.'))+'</p>'+form('research/search',token,field('source',tr('Public disclosure page'),'','url')+'<label><input type="checkbox" name="confirmed" value="yes" required> '+tr('Contact this public site')+'</label>',tr('Find links'),lang)+'</section>'
                            body+='<section><h2>'+tr('Download a PDF')+'</h2>'+form('research/download',token,field('source',tr('Direct PDF URL'),'','url')+'<label><input type="checkbox" name="confirmed" value="yes" required> '+tr('I authorize this public request')+'</label>',tr('Download and import'),lang)+'</section>'
                            body+='<section><h2>'+tr('Search saved source links')+'</h2><form action="/research/saved-sources"><input type="hidden" name="lang" value="'+lang+'">'+field('q',tr('Company name or ticker'),required=False)+field('year',tr('Year'),kind='number',required=False)+select('kind',tr('Scope'),[('',tr('All')),('standalone',label(lang,'standalone')),('consolidated',label(lang,'consolidated'))])+'<button>'+tr('Search saved links')+'</button></form></section>'
                            body+='<section><h2>'+(translate(lang,'Live discovery from multiple public pages'))+'</h2><p>'+(translate(lang,'Enter up to ten disclosure pages, one URL per line. Source failures are shown separately.'))+'</p>'+form('research/search-many',token,'<label>'+(translate(lang,'Source pages'))+'<textarea name="sources" required></textarea></label><label><input type="checkbox" name="confirmed" value="yes" required> '+(translate(lang,'I authorize contacting these public websites'))+'</label>',(translate(lang,'Search live sources')),lang)+'</section>'
                            provider_fields=field('company',tr('Company name'),required=False)+field('ticker',tr('Ticker'),required=False)+field('country',tr('Country or exchange'),required=False)+field('years',tr('Years (comma-separated)'),required=False)+select('scope',tr('Scope'),[('',tr('All')),('standalone',label(lang,'standalone')),('consolidated',label(lang,'consolidated'))])+select('provider',tr('Search provider'),[('sec',tr('SEC public filings (US)')),('brave',tr('Brave Search API (requires configuration)'))])+'<label><input type="checkbox" name="confirmed" value="yes" required>'+tr('I authorize contacting this public search provider')+'</label>'
                            body='<section><h2>'+tr('Search by company and year')+'</h2><p>'+tr('SEC covers U.S. public filings and requires contact configuration. Brave requires a configured API key. Results are candidates, not verified reports. Credentials stay in server environment settings.')+'</p>'+form('research/provider-search',token,provider_fields,tr('Discover reports'),lang)+'</section>'+body
                            multi_fields='<label>'+tr('Companies (one name or name | ticker per line, up to 10)')+'<textarea name="companies" required maxlength="1600"></textarea></label>'+field('country',tr('Country or exchange'),required=False)+field('years',tr('Years (comma-separated)'),required=False)+select('scope',tr('Scope'),[('',tr('All')),('standalone',label(lang,'standalone')),('consolidated',label(lang,'consolidated'))])+select('provider',tr('Search provider'),[('sec',tr('SEC public filings (US)')),('brave',tr('Brave Search API (requires configuration)'))])+'<label><input type="checkbox" name="confirmed" value="yes" required>'+tr('I authorize contacting this public search provider')+'</label>'
                            body+='<section><h2>'+tr('Search several companies')+'</h2>'+form('research/provider-search-many',token,multi_fields,tr('Discover reports'),lang)+'</section>'
                            body+='<section><h2>'+(translate(lang,'Suggested official starting pages'))+'</h2><p><a target="_blank" rel="noopener noreferrer" href="https://www.juhayna.com/annual-reports/">'+(translate(lang,'Juhayna (JUFO)'))+'</a> · <a target="_blank" rel="noopener noreferrer" href="https://ir.te.eg/en/FinancialInformation/AnnualReports">'+(translate(lang,'Telecom Egypt (ETEL)'))+'</a></p></section>'
                            return self.send(research_ui.shell(translate(lang,'Online report sources'),lang,body))
                        if u.path=='/research/saved-sources':
                            rows=report_library.registered_sources(con,get('q'),get('year'),get('kind'))
                            body='<section><p>'+tr('Saved registry links only, not live web results')+' · '+str(len(rows))+'</p><div class="scroll"><table><thead><tr><th>'+tr('Company')+'</th><th>'+tr('Year')+'</th><th>'+tr('Scope','النوع')+'</th><th>'+tr('Source')+'</th></tr></thead><tbody>'
                            for row in rows:
                                body+='<tr><td>'+ESC(row['ticker']+' · '+row['name_ar' if lang=='ar' else 'name_en'])+'</td><td>'+str(row['year'])+'</td><td>'+ESC(label(lang,row['statement_type']))+'</td><td><a target="_blank" rel="noopener noreferrer" href="'+ESC(core.safe_href(row['url']))+'">'+tr('Open source')+'</a>'+form('research/download',token,'<input type="hidden" name="source" value="'+ESC(row['url'])+'"><label><input type="checkbox" name="confirmed" value="yes" required> '+tr('Confirm')+'</label>',tr('Download if PDF'),lang)+'</td></tr>'
                            body+='</tbody></table></div><p><a href="/research/search?lang='+lang+'">'+tr('Back to search')+'</a></p></section>'
                            return self.send(research_ui.shell(tr('Saved source links'),lang,body))
                        if u.path=='/research/provider-result':
                            with result_lock:item=results.get(get('result'))
                            if not item or item[0]!='provider':return self.failure('Result expired; search again',status=404)
                            data=item[1]
                            body='<section><p>'+tr('Candidates only — verify the original issuer, fiscal year and scope before approving.')+'</p>'
                            if data.get('warning'):body+='<p class="notice">'+ESC(data['warning'] if lang=='en' else tr('Provider limitations apply.'))+'</p>'
                            for err in data.get('errors',[]):body+='<p class="notice">'+ESC(error_message(lang,err.get('message','') if isinstance(err,dict) else err))+'</p>'
                            body+='<div class="scroll"><table><thead><tr>'+''.join('<th>'+tr(e,a)+'</th>' for e,a in [('Report','التقرير'),('Source','المصدر'),('Year hint','سنة مرشحة'),('Scope hint','نوع مرشح'),('Action','الإجراء')])+'</tr></thead><tbody>'
                            for row in data.get('candidates',[]):
                                body+='<tr><td>'+ESC(row.get('label',''))+'</td><td><a target="_blank" rel="noopener noreferrer" href="'+ESC(core.safe_href(row['url']))+'">'+tr('Open source')+'</a><br>'+ESC(row.get('provider',''))+'</td><td>'+ESC(row.get('year_hint') or '—')+'</td><td>'+ESC(label(lang,row.get('scope_hint')))+'</td><td>'
                                if row.get('direct_pdf_hint'):
                                    body+=form('research/download',token,'<input type="hidden" name="source" value="'+ESC(row['url'])+'"><label><input type="checkbox" name="confirmed" value="yes" required>'+tr('Confirm')+'</label>',tr('Download if PDF'),lang)
                                else:
                                    body+=form('research/search',token,'<input type="hidden" name="source" value="'+ESC(row['url'])+'"><label><input type="checkbox" name="confirmed" value="yes" required>'+tr('Confirm')+'</label>',tr('Discover links on this page'),lang)
                                body+='</td></tr>'
                            if not data.get('candidates'):body+='<tr><td colspan="5">'+tr('No candidate reports found')+'</td></tr>'
                            return self.send(research_ui.shell(tr('Search results'),lang,body+'</tbody></table></div></section>',back='/research/search?lang='+lang))
                        if u.path=='/research/search-many-result':
                            with result_lock:item=results.get(get('result'))
                            if not item or item[0]!='search-many':return self.failure('Result expired',status=404)
                            ar=lang=='ar';tr=translator(lang)
                            body='<section><p>'+tr('Candidates only; verify dates, identity and scope against the PDF.')+'</p>'
                            for source in item[1]:
                                body+='<h3>'+ESC(source['source_url'])+'</h3>'
                                if source['error']:body+='<p class="notice">'+tr('Source failed: ')+ESC(error_message(lang,source['error']))+'</p>'
                                else:
                                    body+='<div class="scroll"><table><thead><tr><th>'+tr('Report label')+'</th><th>'+tr('Source')+'</th></tr></thead><tbody>'
                                    for row in source['candidates']:
                                        body+='<tr><td>'+ESC(row['label'])+'</td><td><a target="_blank" rel="noopener noreferrer" href="'+ESC(core.safe_href(row['url']))+'">'+tr('Open source')+'</a>'+form('research/download',token,'<input type="hidden" name="source" value="'+ESC(row['url'])+'"><label><input type="checkbox" name="confirmed" value="yes" required> '+tr('Confirm')+'</label>',tr('Download PDF','تنزيل PDF'),lang)+'</td></tr>'
                                    body+='</tbody></table></div>'
                            return self.send(research_ui.shell(tr('Live discovery results'),lang,body+'</section>'))
                        if u.path=='/research/search-result':
                            with result_lock:item=results.get(get('result'))
                            if not item or item[0]!='search':return self.failure('Result expired; search again',status=404)
                            body='<section><p>'+tr('Candidate links')+'</p><table><thead><tr><th>'+tr('Label')+'</th><th>'+tr('Link')+'</th></tr></thead><tbody>'
                            for row in item[1]:
                                body+='<tr><td>'+ESC(row['label'])+'</td><td><a target="_blank" rel="noopener noreferrer" href="'+ESC(core.safe_href(row['url']))+'">'+ESC(row['url'])+'</a>'+form('research/download',token,'<input type="hidden" name="source" value="'+ESC(row['url'])+'"><label><input type="checkbox" name="confirmed" value="yes" required> '+tr('Confirm')+'</label>',tr('Download PDF'),lang)+'</td></tr>'
                            body+='</tbody></table></section>'
                            return self.send(research_ui.shell(translate(lang,'Candidate links'),lang,body))
                        if u.path=='/research/template.xlsx':return self.send(research_ui.template(),'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',download='financial-facts-template.xlsx')
                        if u.path=='/ratios/result':
                            with result_lock:item=results.get(get('result'))
                            if not item or item[0]!='ratios':return self.failure('Result expired; calculate again',status=404)
                            return self.send(research_ui.shell(translate(lang,'Calculated ratios'),lang,'<section>'+research_ui.ratio_table(item[1],lang)+'</section>','/?lang='+lang))
                        if u.path=='/history':
                            cols=('ticker','year','statement_type','old_status','new_status','new_note','recorded_at')
                            history=con.execute('SELECT * FROM review_history ORDER BY id DESC LIMIT 200')
                            table='<section><table><thead><tr>'+''.join('<th>'+ESC(label(lang,k))+'</th>' for k in cols)+'</tr></thead><tbody>'+''.join('<tr>'+''.join('<td>'+ESC(label(lang,r[k]) if k in ('statement_type','old_status','new_status') else r[k])+'</td>' for k in cols)+'</tr>' for r in history)+'</tbody></table></section>'
                            return self.send(research_ui.shell(translate(lang,'Review history'),lang,table))
                    return self.failure('Not found',status=404)
                if u.path in ('/cells','/cells/image','/cells/approved.json'):
                    if review_db is None:return self.failure('Review database not configured',status=404)
                    from . import reviewdb
                    lang=get('lang',self.language)
                    if lang not in ('ar','en'):raise ValueError('Invalid language')
                    with reviewdb.database(review_db) as rcon:
                        if u.path=='/cells/image':return self.send(reviewdb.image(rcon,get('id'),get('kind')),'image/png')
                        if u.path=='/cells/approved.json':return self.send(json.dumps(reviewdb.approved(rcon),ensure_ascii=False,indent=2),'application/json; charset=utf-8',download='reviewed-cells.json')
                        return self.send(render_cells(reviewdb.list_cells(rcon),token,lang))
                if u.path in ('/global','/api/global','/global.csv'):
                    if global_db is None: return self.failure('Global database not configured',status=404)
                    from . import globaldb
                    lang=get('lang',self.language); entity=get('entity'); concept=get('concept'); as_of=get('as_of')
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
                    if u.path!='/': return self.failure('Not found',status=404)
                    page=render(con,token,start,end,get('q'),get('kind'),get('status'),lang=get('lang',self.language),page_number=int(get('page','1')))
                    page=page.replace('</header>',f'<nav><a style="color:white" href="/catalog?lang={ESC(lang)}">{tr("Report catalog")}</a></nav></header>',1)
                    if global_db is not None: page=page.replace('</header>',f'<nav><a style="color:white" href="/global?lang={ESC(lang)}">{tr("Global facts")}</a></nav></header>',1)
                    if review_db is not None:page=page.replace('</header>',f'<nav><a style="color:white" href="/cells?lang={ESC(lang)}">{tr("Cell review")}</a></nav></header>',1)
                    return self.send(page)
            except (ValueError,TypeError,OSError,sqlite3.Error,ArithmeticError,http.client.HTTPException) as e: return self.failure(e,status=400)
        def do_POST(self):
            if not self.valid_host(): return self.failure('Invalid host',status=403)
            self.language=self.preferred_language()
            try:
                if len(self.headers.get_all('Origin', [])) > 1:
                    return self.failure('Ambiguous origin',status=403)
                if self.headers.get_all('Transfer-Encoding') or len(self.headers.get_all('Content-Length', [])) != 1:
                    return self.failure('Invalid body framing',status=400)
                origin=self.headers.get('Origin')
                if origin and origin not in (f'http://127.0.0.1:{port}',f'http://localhost:{port}'): return self.failure('Invalid origin',status=403)
                size=int(self.headers.get('Content-Length','0'))
                files=[]
                if self.headers.get_content_type()=='multipart/form-data' and self.path in ('/research/upload','/research/batch-upload'):
                    if not 0<size<=report_library.MAX_UPLOAD:raise ValueError('Upload exceeds 50 MB')
                    q,files=report_library.multipart(self.headers['Content-Type'],self.rfile.read(size))
                elif self.headers.get_content_type()=='application/x-www-form-urlencoded':
                    if not 0<size<=64000:raise ValueError('Invalid form size')
                    q=parse_qs(self.rfile.read(size).decode('utf-8'),keep_blank_values=True,max_num_fields=96 if self.path=='/research/models' else 48)
                else:raise ValueError('Invalid content type')
                get=lambda k,d='':q.get(k,[d])[0]
                if any(len(values) != 1 for values in q.values()):
                    raise ValueError('Repeated form field')
                if not secrets.compare_digest(get('csrf').encode('utf-8'),token.encode('utf-8')): return self.failure('Invalid token',status=403)
                self.set_language(get('lang',self.language));lang=self.language;tr=translator(lang);self.locale_selected='lang' in q
                if self.path=='/cells/decide':
                    if review_db is None:return self.failure('Review database not configured',status=404)
                    from . import reviewdb
                    lang=get('lang')
                    if lang not in ('ar','en'):raise ValueError('Invalid language')
                    with reviewdb.database(review_db) as rcon:
                        reviewdb.decide(rcon,get('id'),int(get('revision')),get('decision'),get('reviewer'),get('note'),value=get('value'),field=get('field'),period=get('period'),currency=get('currency'),unit=get('unit'),confirmed=get('confirmed')=='yes')
                    self.send_response(303);self.locale_cookie();self.send_header('Location','/cells?lang=ar' if lang == 'ar' else '/cells?lang=en');self.end_headers();return
                lang=get('lang',self.language)
                if lang not in ('ar','en'):raise ValueError('Invalid language')
                if self.path in ('/research/upload','/research/download'):
                    if self.path.endswith('download'):
                        if get('confirmed')!='yes':raise ValueError('Confirm public site access')
                        from .network import Collector
                        final,_,data=Collector().fetch(get('source'),limit=25_000_000)
                        from urllib.parse import unquote
                        name=Path(unquote(urlsplit(final).path)).name
                        if not name.lower().endswith('.pdf'):name='downloaded-report.pdf'
                        files=[(name,data)]
                    else:final=''
                    if not files:raise ValueError('Select PDF files')
                    with core.database(db) as con:
                        outcomes=report_library.import_batch(con,managed,files,final,
                            recursive=get('folder_picker')!='yes' or get('recursive')=='yes')
                    if self.path=='/research/upload' and get('response')=='json':
                        return self.send(json.dumps([(name,kind,digest,error_message(lang,reason) if reason else '') for name,kind,digest,reason in outcomes],ensure_ascii=False),'application/json; charset=utf-8')
                    if len(files)==1 and get('folder_picker')!='yes':
                        if outcomes[0][2]:
                            return self.report_redirect(outcomes[0][2],{})
                        raise ValueError(outcomes[0][3] or 'PDF not imported')
                    rid=remember(('intake',outcomes))
                    return self.redirect('/research/import-result',rid)
                if self.path=='/research/project':
                    if get('confirmed')!='yes':raise ValueError('Confirm project scope before creating cases')
                    first=core.year_value(get('start'));last=core.year_value(get('end'))
                    if first>last or last-first>99:raise ValueError('Choose an ordered year range of up to 100 years')
                    tickers=[core.ticker(x) for x in re.split(r'[\s,;،]+',get('companies').strip()) if x]
                    scopes=core.TYPES if get('scope')=='both' else [core.statement_type(get('scope'))]
                    with core.database(db) as con:
                        project=collection.create_project_cases(con,get('name'),tickers,range(first,last+1),scopes)
                    rid=remember(('project',project))
                    return self.redirect('/research/project-result',rid)
                if self.path=='/research/models':
                    from . import financial_models
                    if get('confirmed')!='yes':raise ValueError('Confirm annual, comparable, same-currency and same-unit reviewed inputs')
                    inputs={k:get(k) for k in financial_models.FIELDS if get(k)}
                    result=financial_models.analyze(inputs,comparable=True,
                        public_manufacturing=get('public_manufacturing')=='yes',ordinary_only=get('ordinary_only')=='yes',
                        nonfinancial=get('nonfinancial')=='yes',monetary_scale=int(get('monetary_scale')))
                    rid=remember(('models',result))
                    return self.redirect('/research/models-result',rid)
                if self.path=='/research/batch-upload':
                    if get('confirmed')!='yes' or len(files)!=1:raise ValueError('Select one trusted workbook and confirm reviewed inputs')
                    from tempfile import TemporaryDirectory
                    suffix=Path(files[0][0]).suffix.lower()
                    if suffix not in ('.csv','.xlsx'):raise ValueError('Select CSV or XLSX')
                    with TemporaryDirectory() as tmp:
                        path=Path(tmp)/('batch'+suffix);path.write_bytes(files[0][1])
                        rows=batch.from_file(path,trusted=True)
                    rid=remember(('batch',rows))
                    return self.redirect('/research/batch-result',rid)
                if self.path=='/research/batch':
                    if get('confirmed')!='yes':raise ValueError('Confirm reviewed inputs')
                    rid=remember(('batch',batch.from_text(get('data'))))
                    return self.redirect('/research/batch-result',rid)
                if self.path=='/research/provider-search-many':
                    if get('confirmed')!='yes':raise ValueError('Confirm public site access')
                    from . import discovery
                    companies=[x.strip() for x in get('companies').splitlines() if x.strip()]
                    if not 1<=len(companies)<=10:raise ValueError('Provide 1–10 company searches')
                    years=tuple(x.strip() for x in get('years').replace('،',',').split(',') if x.strip())
                    requests=[]
                    for company in companies:
                        name,sep,ticker=company.partition('|')
                        requests.append(dict(company=name.strip(),ticker=ticker.strip(),country=get('country'),years=years,scope=get('scope')))
                    groups=discovery.search_many(requests,provider=get('provider'),language=lang)
                    unique={};errors=[]
                    for req,group in zip(requests,groups):
                        for row in group['candidates']:
                            unique.setdefault(row['url'],row)
                        errors.extend(group['errors'])
                    data={'candidates':list(unique.values())[:500],'errors':errors,'warning':tr('Batch results are candidate links; review original issuer, year and scope.')}
                    rid=remember(('provider',data))
                    return self.redirect('/research/provider-result',rid)
                if self.path=='/research/provider-search':
                    if get('confirmed')!='yes':raise ValueError('Confirm public site access')
                    from . import discovery
                    years=tuple(x.strip() for x in get('years').replace('،',',').split(',') if x.strip())
                    data=discovery.search(get('company'),ticker=get('ticker'),country=get('country'),
                                          years=years,scope=get('scope'),provider=get('provider'),language=lang)
                    rid=remember(('provider',data))
                    return self.redirect('/research/provider-result',rid)
                if self.path=='/research/search-many':
                    if get('confirmed')!='yes':raise ValueError('Confirm public site access')
                    from .network import discover_many
                    urls=list(dict.fromkeys(u.strip() for u in get('sources').splitlines() if u.strip()))
                    if not 1<=len(urls)<=10:raise ValueError('Provide 1–10 distinct source pages')
                    rows=discover_many(urls)
                    if any(len(r['candidates'])>500 for r in rows): raise ValueError('Too many source links; use more specific pages')
                    rid=remember(('search-many',rows))
                    return self.redirect('/research/search-many-result',rid)
                if self.path=='/research/search':
                    if get('confirmed')!='yes':raise ValueError('Confirm public site access')
                    from .network import discover
                    rows=discover(get('source'))
                    if len(rows)>500:raise ValueError('Too many links; choose a more specific page')
                    rid=remember(('search',rows))
                    return self.redirect('/research/search-result',rid)
                if self.path in ('/catalog/scan','/research/folder'):
                    if self.path=='/research/folder':
                        if get('confirmed')!='yes':raise ValueError('Confirm access to this local directory')
                        if not Path(get('folder')).is_absolute():raise ValueError('Enter the full local folder path')
                        scan_root=collection.checked_root(get('folder'))
                    else:scan_root=root
                    if scan_root is None:return self.failure('Local root not configured',status=403)
                    if not scan_lock.acquire(blocking=False):return self.failure('A scan is already running; wait for completion',status=409)
                    try:
                        with core.database(db) as con:
                            if self.path=='/research/folder':
                                report_library.authorized_roots(con,roots)
                                con.execute('INSERT OR IGNORE INTO report_folders VALUES (?,?)',(str(scan_root),collection.now()))
                            result=collection.scan(con,scan_root,limit=collection.MAX_FILES)
                    finally:scan_lock.release()
                    prior=parse_qs(get('return_query'),max_num_fields=10)
                    params={k:prior.get(k,[''])[0] for k in ('q','year','kind','status','frequency','page')}
                    return self.redirect('/catalog',remember(('scan',result,params)))
                if self.path in ('/research/identity','/research/extract','/research/value'):
                    digest=get('id')
                    with core.database(db) as con:
                        research_ui.document(con,digest)
                        active=report_library.root_for(con,digest,roots)
                        if self.path=='/research/identity':
                            if get('confirmed')!='yes':raise ValueError('Confirm the original report')
                            collection.fetch_local(con,digest,active)
                            ticker=get('ticker')
                            if not ticker and get('new_ticker'):
                                ticker=core.ticker(get('new_ticker'))
                                if con.execute('SELECT 1 FROM companies WHERE ticker=?',(ticker,)).fetchone():raise ValueError('Company already exists; select it from the registry')
                                core.add_company(con,ticker,get('new_ar'),get('new_en'))
                            collection.decide(con,digest,ticker,get('year'),get('kind'),get('frequency'),'reviewed',get('reviewer'),get('note'))
                        elif self.path=='/research/extract':
                            research_ui.extract(con,digest,active,get('mode'),get('confirmed')=='yes',get('language'),int(get('pages')) if get('pages') else None,int(get('start_page','1')))
                        else:
                            collection.fetch_local(con,digest,active)
                            research_ui.save_value(con,digest,get('field'),get('value'),get('currency'),get('unit'),int(get('page')),get('reviewer'),get('note'),get('confirmed')=='yes',int(get('revision')))
                    # Preserve only named catalog filters, never accept a redirect destination.
                    prior=parse_qs(get('return_query'),max_num_fields=10)
                    params={k:prior.get(k,[''])[0] for k in ('q','year','kind','status','frequency','page')}
                    return self.report_redirect(digest,params)
                with core.database(db) as con:
                    if self.path=='/company': core.add_company(con,get('ticker'),get('ar'),get('en'))
                    elif self.path=='/report': core.add_report(con,*(get(k) for k in ('ticker','year','kind','url','source')))
                    elif self.path=='/review': core.review_report(con,*(get(k) for k in ('ticker','year','kind','url','status','note')))
                    elif self.path=='/exclude': core.set_exclusion(con,get('ticker'),get('year'),get('kind'),get('reason'))
                    elif self.path=='/restore': core.set_exclusion(con,get('ticker'),get('year'),get('kind'))
                    elif self.path=='/ratios':
                        result=ratios({k:v[0] for k,v in q.items() if k not in ('csrf','lang')})
                        return self.redirect('/ratios/result',remember(('ratios',result)))
                    else: return self.failure('Not found',status=404)
                self.redirect('/')
            except (ValueError,TypeError,OSError,sqlite3.Error,ArithmeticError,http.client.HTTPException) as e: return self.failure(e,status=400)
    return Handler

def serve(db,port=8765,global_db=None,review_db=None,local_root=None):
    if not 1024<=port<=65535: raise ValueError('Use a port between 1024 and 65535')
    with ThreadingHTTPServer(('127.0.0.1',port),handler_factory(db,secrets.token_hex(32),port,global_db,review_db,local_root)) as server:
        print(f'Open http://127.0.0.1:{port} — Ctrl+C to stop',flush=True)
        try: server.serve_forever()
        except KeyboardInterrupt: pass
