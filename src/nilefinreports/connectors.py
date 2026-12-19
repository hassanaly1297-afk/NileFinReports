"""Local and official SEC connectors. Never bypass access restrictions."""
import json
import re
from decimal import Decimal
from pathlib import Path
from . import globaldb, network

FORMS={'10-K','10-K/A','10-Q','10-Q/A','20-F','20-F/A','40-F','40-F/A','6-K','6-K/A'}

def companyfacts(payload,ticker='',country='',market=''):
    if not isinstance(payload,dict) or not re.fullmatch(r'\d{1,10}',str(payload.get('cik',''))): raise ValueError('Invalid SEC CIK')
    cik=str(payload['cik']).zfill(10); name=payload.get('entityName',''); facts=payload.get('facts')
    if not name or not isinstance(facts,dict): raise ValueError('Invalid SEC facts object')
    for tax, concepts in facts.items():
        for concept, metadata in concepts.items():
            for unit, items in metadata['units'].items():
                for i, f in enumerate(items):
                    if f.get('form') not in FORMS or 'val' not in f: continue
                    acc=f.get('accn','')
                    if not re.fullmatch(r'\d{10}-\d{2}-\d{6}',acc): raise ValueError('Invalid SEC accession')
                    yield dict(entity_id='SEC:'+cik,name=name,country=country,market=market,ticker=ticker,taxonomy=tax,concept=concept,unit=unit,start=f.get('start',''),end=f['end'],filed=f.get('filed',''),form=f['form'],scope='unknown',accession=acc,value=f['val'],source=f'https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace("-","")}/{acc}-index.html',locator=f'companyfacts/{tax}/{concept}/{unit}/{i}',status='structured_candidate')

def load_sec(path,**meta):
    if Path(path).stat().st_size>100_000_000: raise ValueError('SEC JSON exceeds 100 MB')
    with open(path,encoding='utf-8-sig') as f: yield from companyfacts(json.load(f,parse_float=Decimal),**meta)

class SECConnector(network.Collector):
    def __init__(self,contact):
        if not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',contact) or not contact.isascii(): raise ValueError('Supply valid SEC contact email')
        super().__init__(timeout=20,delay=1.0)
        self.agent='NileFinReports research '+contact
    def fetch(self,url,limit=100_000_000):
        # Exact endpoint only; redirects are rejected instead of passing contact elsewhere.
        if not re.fullmatch(r'https://data\.sec\.gov/api/xbrl/companyfacts/CIK\d{10}\.json',url): raise ValueError('Unsupported SEC endpoint')
        if not self.allowed(url): raise ValueError('SEC robots policy prevents request')
        status,headers,data=self._request(url,limit)
        if status!=200: raise ValueError('Unexpected SEC redirect')
        return url,headers,data
    def get(self,cik):
        if not re.fullmatch(r'\d{1,10}',str(cik)): raise ValueError('Invalid CIK')
        _,_,body=self.fetch(f'https://data.sec.gov/api/xbrl/companyfacts/CIK{str(cik).zfill(10)}.json')
        obj=json.loads(body,parse_float=Decimal)
        if str(obj.get('cik','')).zfill(10)!=str(cik).zfill(10): raise ValueError('SEC entity mismatch')
        return obj

CONNECTORS={'csv':globaldb.csv_rows,'sec-json':load_sec}
