import json
import pytest
from urllib.parse import parse_qs,urlsplit
from nilefinreports import discovery

class Fake:
    def __init__(self):self.calls=[]
    def fetch(self,url,limit):
        self.calls.append(url)
        data={'0':{'ticker':'AAPL','title':'Apple Inc.','cik_str':320193},'1':{'ticker':'IBM','title':'International Business Machines','cik_str':51143}} if url==discovery.SEC_TICKERS else {'filings':{'recent':{'accessionNumber':['0000320193-24-000001','0000320193-24-000002'],'reportDate':['2024-09-30','2024-03-30'],'form':['10-K','10-Q'],'primaryDocument':['aapl-2024.htm','aapl-q.htm']}}}
        return url,{},json.dumps(data).encode()
    def _request(self,url,limit,*,extra_headers):
        self.calls.append((url,extra_headers))
        return 200,{},json.dumps({'web':{'results':[{'url':'https://example.org/financial-2024.pdf','title':'Financial statements'}, {'url':'file:///secret','title':'bad'}]}}).encode()

def test_sec_candidate_annual_not_scope_verified(monkeypatch):
    monkeypatch.setenv('NILEFIN_SEC_CONTACT','test@example.org');f=Fake()
    result=discovery.search('Apple','AAPL','US',[2024],'consolidated','sec',collector=f)
    assert not result['errors'] and len(result['candidates'])==1
    row=result['candidates'][0]
    assert row['url'].endswith('aapl-2024.htm') and not row['direct_pdf_hint'] and row['scope_hint']==''
    assert row['year_hint']==2024 and row['status']=='candidate'

def test_brave_key_only_header_never_url_and_invalid_scheme_rejected(monkeypatch):
    monkeypatch.setenv('NILEFIN_BRAVE_API_KEY','test-sentinel-key')
    f=Fake();r=discovery.search('شركة','ABC','Egypt',[2024,2023],'standalone','brave','ar',f)
    assert len(r['candidates'])==1 and not r['errors']
    for url,headers in f.calls:
        assert url.startswith(discovery.BRAVE_ENDPOINT+'?') and 'test-sentinel-key' not in url
        assert headers['X-Subscription-Token']=='test-sentinel-key'
        assert 'standalone' in parse_qs(urlsplit(url).query)['q'][0]
    assert r['candidates'][0]['direct_pdf_hint'] and r['candidates'][0]['status']=='candidate'

def test_unconfigured_provider_and_limits(monkeypatch):
    monkeypatch.delenv('NILEFIN_BRAVE_API_KEY',raising=False)
    assert discovery.search('Test',provider='brave')['errors']
    with pytest.raises(ValueError):discovery.search('Test',years=list(range(2000,2011)))
    with pytest.raises(ValueError):discovery.search_many([{'company':'A'}]*11)
