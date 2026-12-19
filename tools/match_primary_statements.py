"""Read-only corroboration of Company Facts against SEC FSDS. No status promotion.
Usage: python match_primary_statements.py DATABASE REVIEW_CSV QUARTER_ZIP OUTPUT
For a different quarter, select its filing date range using --quarter YYYYqN.
"""
import argparse,csv,sqlite3,zipfile,io,collections as C,json,hashlib,re,calendar
from pathlib import Path
from decimal import Decimal, InvalidOperation
from datetime import date,timedelta
from expand_plan import key, quarter, read
CORE={'assets':({'Assets'},'BS',0),'liabilities':({'Liabilities'},'BS',0),'equity':({'StockholdersEquity','Equity'},'BS',0),'revenue':({'RevenueFromContractWithCustomerExcludingAssessedTax','Revenues','Revenue'},'IS',4),'net_income':({'NetIncomeLoss','ProfitLoss'},'IS',4),'operating_cash_flow':({'NetCashProvidedByUsedInOperatingActivities','CashFlowsFromUsedInOperatingActivities'},'CF',4)}
ANNUAL={'10-K','10-K/A','20-F','20-F/A','40-F','40-F/A'}
def sha(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for block in iter(lambda:f.read(1048576),b''):h.update(block)
 return h.hexdigest()
SCHEMA={'sub.txt':{'adsh','cik','filed','form','period'},'num.txt':{'adsh','tag','version','ddate','qtrs','uom','value','segments','coreg'},'pre.txt':{'adsh','tag','version','stmt','inpth','report','line','plabel'}}
def rows(z,name):
 with z.open(name) as f:
  reader=csv.DictReader(io.TextIOWrapper(f,encoding='utf-8-sig',errors='strict',newline=''),delimiter='\t',quoting=csv.QUOTE_NONE)
  if not SCHEMA[name]<=set(reader.fieldnames or []):raise ValueError('Missing FSDS columns: '+name)
  yield from reader

def validate_archive(path,q):
 """Verify input structure, CRC and filing-quarter identity, not publisher authentication."""
 with zipfile.ZipFile(path) as z:
  names=z.namelist()
  if any(names.count(n)!=1 for n in SCHEMA):raise ValueError('Missing or duplicate FSDS members')
  if sum(i.file_size for i in z.infolist())>8*1024**3:raise ValueError('Archive uncompressed size exceeds limit')
  if z.testzip() is not None:raise ValueError('CRC check failed')
  counts=C.Counter()
  for r in rows(z,'sub.txt'):
   filed=r['filed'];d=date(int(filed[:4]),int(filed[4:6]),int(filed[6:8]));counts[quarter(d.isoformat())]+=1
  if not counts or set(counts)!={q}:raise ValueError('Submission dates do not identify requested quarter: '+str(dict(counts)))
  for n in ('num.txt','pre.txt'):next(rows(z,n),None)
 return {'quarter':q,'archive_sha256':sha(path),'submission_quarters':dict(counts),'crc_ok':True,'schema_ok':True,'publisher_authenticated':False}
def month_end(d):
 a=date.fromisoformat(d); end=a.replace(day=calendar.monthrange(a.year,a.month)[1]); prev=a.replace(day=1)-timedelta(days=1)
 return (prev if a-prev<end-a else end).strftime('%Y%m%d')
def taxok(t,v):return v.startswith('us-gaap/') if t=='us-gaap' else v.startswith(('ifrs-full/','ifrs/')) if t=='ifrs-full' else False
def csvout(p,items):
 if not items:return
 with p.open('x',encoding='utf-8-sig',newline='') as f:
  w=csv.DictWriter(f,fieldnames=list(items[0]));w.writeheader();w.writerows(items)
def main():
 p=argparse.ArgumentParser();p.add_argument('db',type=Path);p.add_argument('review',type=Path);p.add_argument('archive',type=Path);p.add_argument('output',type=Path);p.add_argument('--quarter',default='2026q1');a=p.parse_args()
 m=re.fullmatch(r'(20\d{2})q([1-4])',a.quarter)
 if not m:raise ValueError('invalid quarter')
 if a.output.exists():raise FileExistsError('Use a new output directory')
 plan=[r for r in read(a.review) if quarter(r['filed'])==a.quarter]
 if not plan:raise ValueError('No pending plan periods for quarter')
 if len({key(r) for r in plan})!=len(plan):raise ValueError('Duplicate plan key')
 archive_validation=validate_archive(a.archive,a.quarter)
 a.output.mkdir(parents=True,exist_ok=False)
 accs={r['accession'] for r in plan};db=sqlite3.connect(a.db.resolve().as_uri()+'?mode=ro',uri=True); db.row_factory=sqlite3.Row
 expected=C.defaultdict(list)
 # Join by actual filing and period, do not search one company-year across unrelated accessions.
 for row in db.execute('select * from global_facts'):
  if row['accession'] in accs:expected[(row['entity_id'],row['accession'],row['end'])].append(row)
 db.close(); tags=set().union(*(x[0] for x in CORE.values()));num=C.defaultdict(list);pre=C.defaultdict(list);sub=C.defaultdict(list); cnt=C.Counter()
 with zipfile.ZipFile(a.archive) as z:
  for r in rows(z,'sub.txt'):
   cnt['sub_rows']+=1
   if r['adsh'] in accs:sub[r['adsh']].append(r)
  for r in rows(z,'pre.txt'):
   cnt['pre_rows']+=1
   if r['adsh'] in accs and r['tag'] in tags:pre[(r['adsh'],r['tag'],r['version'])].append(r)
  for r in rows(z,'num.txt'):
   cnt['num_rows']+=1
   if r['adsh'] in accs and r['tag'] in tags and not r['segments'] and not r['coreg']:
    num[(r['adsh'],r['tag'],r['ddate'],r['qtrs'],r['uom'])].append(r)
 evidence=[];periods=[];fail=C.Counter(); fields=C.Counter()
 for r in plan:
  acc=r['accession']; end=r['period_end']; actual=end.replace('-',''); rounded=month_end(end); subs=sub[acc]; source_ok=len(subs)==1 and subs[0]['cik'].lstrip('0')==r['entity_id'].split(':')[1].lstrip('0') and subs[0]['filed']==r['filed'].replace('-','') and subs[0]['form'] in ANNUAL
  current_period=bool(source_ok and subs[0]['period']==actual); passed=0; exact=0; reasons=[]
  for field,(concepts,stmt,qtrs) in CORE.items():
   val=Decimal(r[field]); start='' if qtrs==0 else r['flow_start'];facts=[x for x in expected[(r['entity_id'],acc,end)] if x['taxonomy']==r['taxonomy'] and x['unit']==r['currency'] and x['concept'] in concepts and x['start']==start and Decimal(x['value'])==val and x['filed']==r['filed'] and x['form'] in ANNUAL]
   candidates=[]; relevant=[]; matching=[]; reason=''
   for fact in facts:
    for n in num[(acc,fact['concept'],rounded,str(qtrs),r['currency'])]:
     if not taxok(r['taxonomy'],n['version']):continue
     pres=[v for v in pre[(acc,n['tag'],n['version'])] if v['stmt']==stmt and v['inpth']=='0']
     if not pres:continue
     try: nv=Decimal(n['value']); assert nv.is_finite()
     except (InvalidOperation,AssertionError):continue
     relevant.append(nv)
     if nv==val:matching.append((fact,n,pres))
   if not source_ok:reason='filing_metadata_missing_or_mismatch'
   elif not facts:reason='candidate_fact_not_found'
   elif not relevant:reason='no_primary_statement_numeric_match_key'
   elif set(relevant)!={val}:reason='value_mismatch_or_conflict'
   elif not matching:reason='value_mismatch_or_conflict'
   else:reason='matched';passed+=1; exact+=int(actual==rounded);fields[field]+=1
   if reason!='matched': fail[reason]+=1;reasons.append(field+':'+reason)
   if matching and reason=='matched':
    for fact,n,pres in matching:
     for v in pres:
      evidence.append(dict(entity_id=r['entity_id'],taxonomy=r['taxonomy'],period_end=end,accession=acc,filed=r['filed'],field=field,fact_id=fact['id'],concept=fact['concept'],value=str(val),currency=r['currency'],start=start,fsds_ddate=n['ddate'],fsds_qtrs=qtrs,fsds_version=n['version'],statement=stmt,report=v['report'],line=v['line'],presentation_label=v['plabel'],date_exact=actual==rounded,sub_period=subs[0]['period'],source=r['source'],status='primary_statement_corroborated_not_original_review'))
  periods.append(dict(entity_id=r['entity_id'],taxonomy=r['taxonomy'],currency=r['currency'],name=r['name'],period_end=end,filed=r['filed'],accession=acc,expected_fields=6,matched_fields=passed,exact_date_matched_fields=exact,filing_metadata_match=source_ok,submission_current_period_exact=current_period,all_six_matched=passed==6,all_six_exact_date_and_current_period=passed==6 and exact==6 and current_period,issues='; '.join(reasons),source=r['source']))
 csvout(a.output/'period_matches.csv',periods);csvout(a.output/'fact_evidence.csv',evidence)
 summary=dict(quarter=a.quarter,periods_targeted=len(plan),distinct_entities=len({r['entity_id'] for r in plan}),distinct_filings=len(accs),metadata_matched=sum(r['filing_metadata_match'] for r in periods),fields_targeted=6*len(plan),fields_matched=sum(r['matched_fields'] for r in periods),all_six_matched=sum(r['all_six_matched'] for r in periods),all_six_exact_date_current_period=sum(r['all_six_exact_date_and_current_period'] for r in periods),periods_partial=sum(0<r['matched_fields']<6 for r in periods),periods_zero=sum(r['matched_fields']==0 for r in periods),matched_fields_by_concept=fields,unmatched_field_reasons=fail,scanned_rows=cnt,db_sha256=sha(a.db),review_sha256=sha(a.review),archive_sha256=sha(a.archive),limitations='Same underlying SEC filings; independent extraction corroboration only, not independent audit or original filing verification. FSDS dates and quarter counts are rounded, flow start not provided. Blank coreg/segments and PRE support consolidated primary statement but do not prove all scope or accounting semantics. No source statuses changed. No five-year company approval.')
 summary.update(archive_validation=archive_validation,period_matches_sha256=sha(a.output/'period_matches.csv'),fact_evidence_sha256=sha(a.output/'fact_evidence.csv') if evidence else None)
 (a.output/'match_summary.json').write_text(json.dumps(summary,indent=2),encoding='utf-8');print(json.dumps(summary,indent=2))
if __name__=='__main__':main()
