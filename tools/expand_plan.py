"""Read-only annual accession planning across explicitly selected SEC filing quarters."""
import argparse, collections as C, csv, hashlib, json, re, sqlite3
from datetime import date, timedelta
from decimal import Decimal, localcontext
from itertools import groupby
from pathlib import Path
CORE=('assets','liabilities','equity','revenue','net_income','operating_cash_flow')
MAP={'Assets':'assets','Liabilities':'liabilities','StockholdersEquity':'equity','Equity':'equity','RevenueFromContractWithCustomerExcludingAssessedTax':'revenue','Revenues':'revenue','Revenue':'revenue','NetIncomeLoss':'net_income','ProfitLoss':'net_income','NetCashProvidedByUsedInOperatingActivities':'operating_cash_flow','CashFlowsFromUsedInOperatingActivities':'operating_cash_flow'}
KEY=('entity_id','taxonomy','currency','period_end','accession')
COLUMNS=(*KEY,'name','filed','source','status',*CORE,'flow_start')
DEFAULT=tuple(f'{y}q1' for y in range(2022,2027))
def sha(path):
 h=hashlib.sha256()
 with open(path,'rb') as f:
  for block in iter(lambda:f.read(1048576),b''):h.update(block)
 return h.hexdigest()
def quarter(filed):
 d=date.fromisoformat(filed);return f'{d.year}q{(d.month-1)//3+1}'
def validate_quarters(quarters):
 q=set(quarters)
 if not q or any(not re.fullmatch(r'20\d{2}q[1-4]',x) for x in q):raise ValueError('Expected YYYYqN quarters')
 return q
def key(r):return tuple(r[k] for k in KEY)
def read(path):
 with open(path,encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def write(path,rows,columns=COLUMNS):
 with open(path,'x',newline='',encoding='utf-8-sig') as f:
  w=csv.DictWriter(f,fieldnames=columns);w.writeheader();w.writerows(rows)
def continuous_rows(rows):
 """Only periods lying on at least one complete continuous path, not dead ends."""
 years=C.defaultdict(list)
 for r in rows:years[int(r['period_end'][:4])].append(r)
 forward={}; reachable=set()
 for y in range(2021,2026):
  forward[y]=[r for r in years[y] if y==2021 or (date.fromisoformat(r['flow_start'])-timedelta(days=1)).isoformat() in reachable]
  reachable={r['period_end'] for r in forward[y]}
  if not reachable:return []
 result=[];starts=None
 for y in range(2025,2020,-1):
  eligible=[r for r in forward[y] if starts is None or r['period_end'] in starts];result.extend(eligible)
  starts={(date.fromisoformat(r['flow_start'])-timedelta(days=1)).isoformat() for r in eligible}
 return result
def plan(db,quarters):
 quarters=validate_quarters(quarters); rows=[];opts=C.defaultdict(set); all_coherent=C.Counter()
 with sqlite3.connect(Path(db).resolve().as_uri()+'?mode=ro',uri=True) as c:
  names=dict(c.execute('select entity_id,name from global_entities'))
  query="select entity_id,taxonomy,concept,unit,start,end,filed,accession,value,source from global_facts where form in ('10-K','10-K/A','20-F','20-F/A','40-F','40-F/A') order by entity_id"
  for ent,raw in groupby(c.execute(query),key=lambda r:r[0]):
   filings=C.defaultdict(lambda:C.defaultdict(set)); meta=C.defaultdict(set)
   for _,tax,concept,unit,start,end,filed,acc,val,source in raw:
    field=MAP.get(concept)
    if not field or tax not in ('us-gaap','ifrs-full') or not re.fullmatch('[A-Z]{3}',unit) or end[:4] not in ('2021','2022','2023','2024','2025') or not filed or not acc or quarter(filed) not in quarters or filed<end:continue
    if field in CORE[:3]:
     if start:continue
    elif not start or not 350<=(date.fromisoformat(end)-date.fromisoformat(start)).days+1<=380:continue
    value=Decimal(val)
    if not value.is_finite():continue
    k=(tax,unit,end,acc);filings[k][field].add((start,value));meta[k].add((filed,source))
   groups=C.defaultdict(list)
   for (tax,unit,end,acc),v in filings.items():
    if any(len(v.get(f,()))!=1 for f in CORE) or len(meta[(tax,unit,end,acc)])!=1:continue
    v={f:next(iter(v[f])) for f in CORE}
    if len({v[f][0] for f in CORE[3:]})!=1:continue
    with localcontext() as ctx:
     ctx.prec=320
     if v['assets'][1]!=v['liabilities'][1]+v['equity'][1]:continue
    filed,source=next(iter(meta[(tax,unit,end,acc)]));r=dict(entity_id=ent,name=names[ent],taxonomy=tax,currency=unit,period_end=end,filed=filed,accession=acc,source=source,status='candidate_scope_unknown',**{f:str(v[f][1]) for f in CORE},flow_start=v['revenue'][0]);groups[(tax,unit)].append(r);all_coherent[quarter(filed)]+=1
   for group,rr in groups.items():
    rr=continuous_rows(rr)
    if rr:rows.extend(rr);opts[ent].add(group)
 rows.sort(key=key)
 if len({key(r) for r in rows})!=len(rows):raise ValueError('Duplicate plan keys')
 return rows,dict(candidate_companies=len(opts),possible_filing_periods=len(rows),multi_tax_currency=sum(len(v)>1 for v in opts.values()),coherent_periods_by_quarter=dict(sorted(all_coherent.items())),planned_periods_by_quarter=dict(sorted(C.Counter(quarter(r['filed']) for r in rows).items())))
def main(db,output,quarters=DEFAULT):
 output=Path(output);summary=output.with_suffix('.json')
 if output.exists() or summary.exists():raise FileExistsError('Use a new delta output path')
 rows,stats=plan(db,quarters);write(output,rows)
 stats.update(quarters=sorted(set(quarters)),db_sha256=sha(db),plan_sha256=sha(output),status='candidate only, no original filing or scope approval')
 with summary.open('x',encoding='utf-8') as f:json.dump(stats,f,indent=2)
 print(json.dumps(stats,indent=2));return stats
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('db');p.add_argument('output');p.add_argument('--quarters',nargs='+',default=DEFAULT);a=p.parse_args();main(a.db,a.output,a.quarters)
