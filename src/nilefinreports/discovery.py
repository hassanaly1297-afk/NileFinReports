"""Search public financial disclosures by identity, not a preselected report URL.

Search results are candidates: links, year and scope hints do not attest identity,
report type or authenticity. Explicit PDF downloads use the existing SSRF-safe
collector and managed report intake. No company identifiers are sent automatically.
"""
import http.client
import json
import os
import re
from urllib.parse import urlencode, urlsplit
from . import collection, core, network

BRAVE_ENDPOINT='https://api.search.brave.com/res/v1/web/search'
SEC_TICKERS='https://www.sec.gov/files/company_tickers.json'
MAX_RESULTS=100
MAX_SEARCH_TERMS=10


def _query(company,ticker,country,years,scope,language):
    if any(not isinstance(s,str) or len(s)>150 or any(ord(c)<32 for c in s) for s in (company,ticker,country)):
        raise ValueError('Invalid company search field')
    if not company.strip() and not ticker.strip():raise ValueError('Enter a company name or ticker')
    if ticker and not re.fullmatch(r'[A-Za-z0-9.\-]{1,20}',ticker.strip()):raise ValueError('Invalid ticker')
    if scope not in ('','standalone','consolidated') or language not in ('en','ar'):raise ValueError('Invalid search scope or language')
    if isinstance(years,str):years=years.replace(',',' ').split()
    if len(years)>MAX_SEARCH_TERMS:raise ValueError('Choose at most ten fiscal years')
    years=tuple(dict.fromkeys(core.year_value(y) for y in years))
    return company.strip(),ticker.strip().upper(),country.strip(),years,scope,language


def _candidate(url,label,source,provider,year='',scope=''):
    url=core.report_url(url)
    label=' '.join(str(label).split())[:500]
    return {'url':url,'label':label,'direct_pdf_hint':urlsplit(url).path.lower().endswith('.pdf'),
            'source_url':source,'provider':provider,'year_hint':year,'scope_hint':scope,
            'status':'candidate'}


def _json_response(data):
    value=json.loads(data)
    if not isinstance(value,dict):raise ValueError('Unexpected search provider response')
    return value


class Brave:
    name='brave'
    def __init__(self,collector=None):
        self.collector=collector or network.Collector()

    def search(self,company,ticker,country,years,scope,language):
        key=os.environ.get('NILEFIN_BRAVE_API_KEY','')
        if not key or len(key)>512 or not re.fullmatch(r'[\x21-\x7e]+',key):
            raise ValueError('Configure NILEFIN_BRAVE_API_KEY before using Brave Search')
        seen={}
        label=('annual financial statements annual report' if language=='en' else 'القوائم المالية السنوية التقرير السنوي')
        for year in years or ('',):
            term=' '.join(str(x) for x in (company,ticker,country,year,scope,label) if x)
            # Official authenticated API; key goes only to the pinned exact HTTPS
            # endpoint, never to browser, query string, redirect or result host.
            endpoint=BRAVE_ENDPOINT+'?'+urlencode({'q':term,'count':20,'country':'ALL','search_lang':language})
            status,_,data=self.collector._request(endpoint,2_000_000,extra_headers={'X-Subscription-Token':key,'Accept':'application/json'})
            if status!=200:raise ValueError('Search API returned an unexpected status')
            value=_json_response(data)
            web=value.get('web',{})
            if not isinstance(web,dict) or not isinstance(web.get('results',[]),list):raise ValueError('Unexpected search results')
            for hit in web.get('results',[])[:20]:
                if not isinstance(hit,dict):continue
                try:
                    row=_candidate(hit['url'],hit.get('title',''),BRAVE_ENDPOINT,self.name,year,scope)
                except (KeyError,ValueError,TypeError):continue
                seen.setdefault(row['url'],row)
                if len(seen)>=MAX_RESULTS:return list(seen.values())
        return list(seen.values())


class Sec:
    name='sec'
    def __init__(self,collector=None):
        self.collector=collector or network.Collector()

    def _get(self,url):
        _,_,data=self.collector.fetch(url,limit=20_000_000)
        return _json_response(data)

    def search(self,company,ticker,country,years,scope,language):
        # EDGAR is a US regulator, not a universal exchange search engine.
        if country and collection.normalize(country) not in ('us','usa','united states','united states of america','sec','nasdaq','nyse','امريكا','الولايات المتحده'):
            raise ValueError('SEC covers EDGAR registrants; choose Brave for other exchanges')
        contact=os.environ.get('NILEFIN_SEC_CONTACT','')
        if not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',contact) or len(contact)>160:
            raise ValueError('Configure NILEFIN_SEC_CONTACT with a contact email for SEC fair access')
        self.collector.agent=network.AGENT+' '+contact
        source=self._get(SEC_TICKERS)
        query=collection.normalize(company)
        matches=[]
        for item in source.values():
            if not isinstance(item,dict):continue
            t=str(item.get('ticker','')).upper()
            title=str(item.get('title',''))
            if ticker and t!=ticker:continue
            if query and query not in collection.normalize(title) and not ticker:continue
            cik=str(item.get('cik_str',''))
            if not re.fullmatch(r'[0-9]{1,10}',cik) or not int(cik):continue
            matches.append((cik,title,t))
        if len(matches)>10:raise ValueError('Search is too broad; provide an exact company ticker')
        rows=[]; seen=set()
        for cik,title,t in matches:
            source_url='https://data.sec.gov/submissions/CIK'+cik.zfill(10)+'.json'
            obj=self._get(source_url)
            filings=obj.get('filings',{}).get('recent',{})
            columns=[filings.get(k,[]) for k in ('accessionNumber','reportDate','form','primaryDocument')]
            if any(not isinstance(c,list) for c in columns) or len({len(c) for c in columns})!=1:
                raise ValueError('Mismatched SEC filing columns')
            for accession,date,form,doc in zip(*columns):
                if form not in ('10-K','20-F','40-F') or not all(isinstance(x,str) for x in (accession,date,doc)):continue
                if not re.fullmatch(r'[0-9]{10}-[0-9]{2}-[0-9]{6}',accession) or not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}',date) or not re.fullmatch(r'[A-Za-z0-9_.-]{1,180}',doc) or doc in ('.','..'):continue
                year=int(date[:4])
                if years and year not in years:continue
                # Do not misclassify EDGAR filings by statement scope. Link to
                # the primary filing (typically HTML); user can inspect source.
                url=f'https://www.sec.gov/Archives/edgar/data/{int(cik)}/{accession.replace("-","")}/{doc}'
                if url in seen:continue
                seen.add(url);rows.append(_candidate(url,f'{title} ({t}) — {form} — {date}',source_url,self.name,year,''))
                if len(rows)>=MAX_RESULTS:return rows
        return rows


PROVIDERS={'sec':Sec,'brave':Brave}


def search(company,ticker='',country='',years=(),scope='',provider='sec',language='en',collector=None):
    args=_query(company,ticker,country,years,scope,language)
    if provider not in PROVIDERS:raise ValueError('Unknown search provider')
    try:
        rows=PROVIDERS[provider](collector).search(*args)
        errors=[]
    except (ValueError,OSError,http.client.HTTPException,TypeError,AttributeError) as exc:
        # Don't include URLs, headers, secrets or raw provider response in UI.
        if isinstance(exc,ValueError) and str(exc).startswith(('Configure ','SEC covers','Search is too broad','Mismatched SEC','Unexpected search','Search API returned')):
            reason=str(exc)
        else:reason='Search provider unavailable or returned invalid data; retry or select another provider'
        rows=[];errors=[{'provider':provider,'message':reason}]
    return {'candidates':rows,'errors':errors,
            'warning':'Candidate links only; requested year and scope are not verified. SEC links may be HTML, not PDFs.'}


def search_many(requests,provider='sec',language='en',collector=None):
    """Bounded per-company requests. One result per query, no silent failures."""
    if not isinstance(requests,list) or not 1<=len(requests)<=10:raise ValueError('Provide 1–10 company searches')
    if any(not isinstance(r,dict) or set(r)-{'company','ticker','country','years','scope'} or 'company' not in r for r in requests):
        raise ValueError('Invalid search request')
    collector=collector or network.Collector()
    return [search(**r,provider=provider,language=language,collector=collector) for r in requests]
