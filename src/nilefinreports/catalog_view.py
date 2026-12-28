"""Bilingual local catalog UI, shared filter logic for display and export."""
from collections import Counter
from urllib.parse import urlencode
from . import collection,core
from .i18n import translator, label

def filtered(con,query='',year='',kind='',status='',frequency=''):
    if len(query)>200 or kind not in ('',*core.TYPES,'unknown') or frequency not in ('','annual','annual_candidate','quarterly','unknown') or len(status)>80:
        raise ValueError('Invalid catalog filters')
    year=core.year_value(year) if year else None
    q=collection.normalize(query)
    def match(r):
        hay=collection.normalize(' '.join(str(r.get(k) or '') for k in ('ticker','name_ar','name_en','relative_path')))
        return (not q or q in hay) and (year is None or r.get('year')==year) and (not kind or r.get('statement_type')==kind)
    local=collection.local_rows(con)
    names={r['ticker']:dict(r) for r in con.execute('SELECT * FROM companies')}
    for r in local:
        company=names.get(r['ticker'],{})
        r.update(name_ar=company.get('name_ar',''),name_en=company.get('name_en',''))
    local=[r for r in local if match(r) and (not status or r['status']==status) and (not frequency or r['frequency']==frequency)]
    cases=collection.research_rows(con)
    if not cases:
        for row in core.coverage(con,2021,2025):
            links=row['links']
            cases.append(dict(ticker=row['ticker'],name_ar=row['name_ar'],name_en=row['name_en'],year=row['year'],statement_type=row['statement_type'],historical_status=row['status'],latest_status=row['status'],url=links[0]['url'] if links else '',relative_path='',sha256='',evidence='Registry link status, not original-document authentication.',snapshot='local registry'))
    cases=[r for r in cases if match(r) and (not status or r['latest_status']==status) and frequency in ('','annual','annual_candidate')]
    return cases,local

def render(con,token,lang,root,params,message='',*,managed=None,authorized=(),global_enabled=False,review_enabled=False):
    from .dashboard import ESC, STYLE, field, select, form
    if lang not in ('en','ar'):raise ValueError('Invalid language')
    ar=lang=='ar'; tr=translator(lang)
    q=params.get('q','');y=params.get('year','');k=params.get('kind','');st=params.get('status','');freq=params.get('frequency','')
    cases,local=filtered(con,q,y,k,st,freq); counts=Counter(r['latest_status'] for r in cases)
    page=max(1,int(params.get('page','1')));total=max(len(cases),len(local)); pages=max(1,(total+49)//50);page=min(page,pages)
    filters=field('q',tr('Company name or ticker','اسم الشركة أو الرمز'),q,required=False)+field('year',tr('Fiscal year'),y,'number',False)+select('kind',tr('Statement type'),[('',tr('All')),('standalone',tr('Standalone')),('consolidated',tr('Consolidated')),('unknown',tr('Unknown','غير محسوم'))],k)+select('status',tr('Status'),[('',tr('All'))]+[(v,label(lang,v)) for v in sorted({'reviewed','candidate','missing','not_applicable','rejected','unknown',st} - {''})],st)+select('frequency',tr('Frequency'),[('',tr('All')),('annual',tr('Annual reviewed')),('annual_candidate',tr('Annual candidate')),('quarterly',tr('Quarterly')),('unknown',tr('Unknown'))],freq)
    params_base=dict(q=q,year=y,kind=k,status=st,frequency=freq,lang=lang)
    params_url=ESC(urlencode(params_base))
    language_url=ESC(urlencode({**params_base,'lang':'en' if ar else 'ar','page':page}))
    paging=' · '.join(f'<a href="/catalog?{ESC(urlencode({**params_base,"page":p}))}">{label}</a>' for p,label in ((max(1,page-1),tr('Previous')),(min(pages,page+1),tr('Next'))))
    metrics=''.join(f'<div class="metric"><strong>{n}</strong>{ESC(label)}</div>' for label,n in [(tr('Registry research slots'),len(cases)),(tr('Local file locations'),len(local)),(tr('Distinct local PDF hashes'),len(set(r['sha256'] for r in local)))])
    from .report_library import suggested_symbol
    candidate_keys={(r['ticker'] or suggested_symbol(r['relative_path']),r['year'],r['statement_type']) for r in local if r['status']=='candidate' and r['frequency']=='annual_candidate' and r['year'] and r['statement_type'] in core.TYPES and (r['ticker'] or suggested_symbol(r['relative_path']))}
    metrics+=f'<div class="metric"><strong>{len(candidate_keys)}</strong>{tr("Possible annual cases (unverified)")}</div>'
    statuses=' · '.join(f'{ESC(label(lang,a))}: {b}' for a,b in sorted(counts.items()))
    case_rows=[]
    for r in cases[(page-1)*50:page*50]:
        url=core.safe_href(r['url']) if r.get('url') else '#'
        anchor=f'<a href="{ESC(url)}" target="_blank" rel="noopener noreferrer">{tr("Open source link")}</a>' if url!='#' else '—'
        case_rows.append('<tr>'+''.join('<td>'+ESC(label(lang,r.get(c)) if c in ('statement_type','historical_status','latest_status') else r.get(c) or '—')+'</td>' for c in ('ticker','name_ar' if ar else 'name_en','year','statement_type','historical_status','latest_status'))+f'<td>{anchor}<small> · {ESC(label(lang,r["snapshot"]))}</small></td><td>{ESC(tr("Registry link status, not original-document authentication.") if r.get("evidence")=="Registry link status, not original-document authentication." else r.get("evidence",""))}</td></tr>')
    local_html=[]
    for r in local[(page-1)*50:page*50]:
        authorised=r['root'] in {str(rp) for rp in (*authorized,root,managed)}
        anchor=f'<a href="/research/report?id={r["sha256"]}&amp;{params_url}&amp;page={page}">{tr("Review & extract")}</a><br><a href="/catalog/pdf?id={r["sha256"]}&amp;view=inline" target="_blank" rel="noopener">{tr("Preview PDF")}</a> · <a href="/catalog/pdf?id={r["sha256"]}">{tr("Download")}</a>' if authorised else tr('Select matching root at launch')
        r=dict(r)
        if not r['ticker']:
            hint=suggested_symbol(r['relative_path'])
            if hint:r['ticker']=hint+' ('+tr('suggested')+')'
        local_html.append('<tr>'+''.join('<td>'+ESC(label(lang,r.get(c)) if c in ('statement_type','frequency','status') else r.get(c) or '—')+'</td>' for c in ('ticker','year','statement_type','frequency','status','relative_path'))+f'<td>{anchor}<br><small>{ESC(r["sha256"][:16])}…</small></td></tr>')
    scan=form('catalog/scan',token,f'<input type="hidden" name="return_query" value="{params_url}">',tr('Scan selected folder'),lang) if root else f'<p>{tr("Launch with --local-root DIRECTORY to authorize local PDF access. No browser upload or cloud transfer.")}</p>'
    table=lambda headers,body: '<div class="scroll" tabindex="0" role="region"><table class="'+('case-table' if len(headers)==8 else 'local-table')+'" style="min-width:1100px;table-layout:fixed"><thead><tr>'+''.join('<th scope="col">'+ESC(x)+'</th>' for x in headers)+'</tr></thead><tbody>'+(''.join(body) or '<tr><td colspan="8">—</td></tr>')+'</tbody></table></div>'
    global_nav=f'<a href="/global?lang={lang}">{tr("Global facts")}</a>' if global_enabled else ''
    review_nav=f'<a href="/cells?lang={lang}">{tr("Cell review")}</a>' if review_enabled else ''
    page_html=f'''<!doctype html><html lang="{lang}" dir="{'rtl' if ar else 'ltr'}"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{tr('Research catalog')}</title><style>{STYLE}header nav a{{color:white;margin-inline-end:16px}}.hero{{background:#12394d;color:white}}.hero small{{color:#cad8de}}.scroll td:nth-child(1){{white-space:nowrap}}.case-table th:nth-child(1),.local-table th:nth-child(1){{width:79px}}.case-table th:nth-child(2){{width:165px}}.case-table th:nth-child(3),.local-table th:nth-child(2){{width:75px}}.case-table th:nth-child(4),.local-table th:nth-child(3){{width:111px}}.case-table th:nth-child(5),.case-table th:nth-child(6),.local-table th:nth-child(4),.local-table th:nth-child(5){{width:125px}}.case-table th:nth-child(7){{width:180px}}.local-table th:nth-child(7){{width:170px}}.case-table td:nth-child(3),.local-table td:nth-child(2){{white-space:nowrap}}</style><header><h1>NileFinReports</h1><nav><a href="/home?lang={lang}">{tr('Home and import')}</a> <a href="/?lang={lang}">{tr('Registry and analysis')}</a><a href="/catalog?lang={lang}">{tr('Report catalog')}</a>{global_nav}{review_nav}<a href="/catalog?{language_url}">{'English' if ar else 'العربية'}</a></nav></header><main><section><h2>{tr('Egyptian financial report catalog')}</h2><small>{tr('Egypt • EGX • Statements and local documents. Candidate means identity still requires review.')}</small><div class="metrics">{metrics}</div><p>{ESC(message)}</p><form action="/catalog" autocomplete="off"><input type="hidden" name="lang" value="{lang}">{filters}<button>{tr('Apply filters')}</button></form><p>{statuses}</p><p><a href="/catalog/cases.csv?{params_url}">{tr('Export filtered case register')}</a> · <a href="/catalog/local.csv?{params_url}">{tr('Export local index')}</a></p><p>{tr('Page')} {page}/{pages} · {paging}</p></section><section><h2>{tr('Research cases and source links')}</h2><p class="notice">{tr('Historical status is inherited, not independently verified. A source link may be a landing page or a candidate, not a full annual report.')}</p>{table([tr('Ticker'),tr('Company'),tr('Year'),tr('Scope','النوع'),tr('Historical'),tr('Latest list'),tr('Source'),tr('Evidence')],case_rows)}</section><section><h2>{tr('Local PDF collection')}</h2>{scan}{table([tr('Ticker'),tr('Year'),tr('Scope','النوع'),tr('Frequency'),tr('Status'),tr('Relative path'),tr('PDF')],local_html)}<small>{tr('SHA-256 rechecked at download; all originals remain unchanged.')}</small></section><section><h2>{tr('Academic research workflow')}</h2><p>{tr('Open a local report with Review & extract, confirm its identity, extract candidates, transcribe verified values, and export the research panel. Indexing is not extraction.')}</p><a href="/research/panel?lang={lang}">{tr('Open research panel')}</a></section></main></html>'''
    # Prioritize the local collection rather than an empty historical registry.
    before=page_html.index('<section><h2>'+tr('Research cases and source links'))
    middle=page_html.index('<section><h2>'+tr('Local PDF collection'),before)
    after=page_html.index('<section><h2>'+tr('Academic research workflow'),middle)
    return page_html[:before]+page_html[middle:after]+page_html[before:middle]+page_html[after:]
