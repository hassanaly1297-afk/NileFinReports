"""Read-only SEC quarantine and EGX registry inventory; never promotes facts or links."""
import argparse,collections as C,json,sqlite3
from pathlib import Path
from expand_plan import read,write,sha,CORE

def audit(data,combined,output):
 data,combined,output=map(Path,(data,combined,output));output.mkdir(parents=True,exist_ok=False)
 db=data/'SEC_CompanyFacts_2021_2025.sqlite';egx=data/'EGX100.sqlite';old=data/'Global.sqlite'
 def connect(p):return sqlite3.connect(p.resolve().as_uri()+'?mode=ro',uri=True)
 with connect(db) as c:
  skips=[dict(job_id=j,member=m,reason=r,category=r.split(':')[0],review_status='unresolved_raw_member_not_reviewed') for j,m,r in c.execute('select job_id,member,reason from sec_import_skips order by member')]
  status=[dict(status=s,scope=p,facts=n) for s,p,n in c.execute('select status,scope,count(*) from global_facts group by status,scope')]
  sec={'entities':c.execute('select count(*) from global_entities').fetchone()[0],'facts':c.execute('select count(*) from global_facts').fetchone()[0],'checkpoints':c.execute('select count(*) from sec_import_checkpoints').fetchone()[0],'quarantined':len(skips),'skip_categories':dict(C.Counter(r['category'] for r in skips)),'status_scope':status}
 write(output/'quarantine_ledger.csv',skips,('job_id','member','reason','category','review_status'))
 with connect(egx) as c:
  companies=[r[0] for r in c.execute('select ticker from companies order by ticker')];linked=C.defaultdict(list)
  for ticker,year,typ,url,source,status,note in c.execute('select ticker,year,statement_type,url,source,status,note from reports'):
   linked[ticker,year,typ].append((url,source,status,note))
 slots=[]
 for ticker in companies:
  for year in range(2021,2026):
   for typ in ('standalone','consolidated'):
    rr=linked[ticker,year,typ];slots.append(dict(ticker=ticker,year=year,statement_type=typ,link_count=len(rr),urls=' | '.join(r[0] for r in rr),stored_status=' | '.join(r[2] for r in rr),fresh_authenticity_check='not_performed',availability='registered_link' if rr else 'missing'))
 write(output/'egx_slot_audit.csv',slots,tuple(slots[0]))
 # Exact/current unique checked paths are a first review queue, not an approval or first availability.
 queue=[]
 progress={r['entity_id']:r for r in read(combined/'expanded_company_progress.csv')}
 for r in read(combined/'unique_exact_current_paths.csv'):
  queue.append(dict(entity_id=r['entity_id'],name=r['name'],taxonomy=r['taxonomy'],currency=r['currency'],period_end=r['period_end'],flow_start=r['flow_start'],filed=r['filed'],accession=r['accession'],filing_index_url=r['source'],**{f:r[f] for f in CORE},original_document_sha256='',scope_review='',context_locator='',reviewer='',reviewed_at='',original_review_status='pending',first_known_status='not_established',other_numeric_paths_conflict=progress[r['entity_id']]['ambiguous_path'],unchecked_periods=progress[r['entity_id']]['unchecked_periods']))
 cols=('entity_id','name','taxonomy','currency','period_end','flow_start','filed','accession','filing_index_url',*CORE,'original_document_sha256','scope_review','context_locator','reviewer','reviewed_at','original_review_status','first_known_status','other_numeric_paths_conflict','unchecked_periods')
 write(output/'original_filing_review_queue.csv',queue,cols)
 field_rows=[{**{k:r[k] for k in ('entity_id','taxonomy','currency','period_end','flow_start','filed','accession','filing_index_url')},'field':f,'candidate_value':r[f],'original_value':'','original_document_sha256':'','original_context_id':'','original_unit':'','original_scope':'','reviewer':'','reviewed_at':'','review_status':'pending'} for r in queue for f in CORE]
 write(output/'original_field_review_queue.csv',field_rows,('entity_id','taxonomy','currency','period_end','flow_start','filed','accession','filing_index_url','field','candidate_value','original_value','original_document_sha256','original_context_id','original_unit','original_scope','reviewer','reviewed_at','review_status'))
 integrity={}
 for p in (db,egx,old):
  with connect(p) as c:integrity[p.name]={'integrity_check':c.execute('pragma integrity_check').fetchone()[0],'foreign_key_violations':len(c.execute('pragma foreign_key_check').fetchall()),'sha256':sha(p)}
 summary={'sec':sec,'egx':{'companies':len(companies),'slots':len(slots),'slots_with_links':sum(r['link_count']>0 for r in slots),'links':sum(r['link_count'] for r in slots),'missing_slots':sum(r['link_count']==0 for r in slots),'fresh_link_authenticity_checks':0},'original_review_queue':{'issuers':len({r['entity_id'] for r in queue}),'periods':len(queue),'field_slots':6*len(queue),'verified_issuers':0,'issuers_with_other_numeric_path_conflicts':len({r['entity_id'] for r in queue if r['other_numeric_paths_conflict']=='True'})},'integrity':integrity,'limitations':'Skip records accounted for by stored reason only; original archive not supplied. EGX links retained, not reverified. Original filings pending; no status promotion or PIT inference.'}
 (output/'audit_summary.json').write_text(json.dumps(summary,indent=2));print(json.dumps(summary,indent=2));return summary
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('data');p.add_argument('combined');p.add_argument('output');a=p.parse_args();audit(a.data,a.combined,a.output)
