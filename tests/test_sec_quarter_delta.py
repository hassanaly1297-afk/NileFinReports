"""Synthetic fixtures only: quarter and provenance regressions, no research facts."""
import csv, json, sqlite3, subprocess, sys, zipfile
from pathlib import Path
import pytest
TOOLS=Path(__file__).resolve().parents[1]/'tools'
sys.path.insert(0,str(TOOLS))
from expand_plan import CORE, main, key, read, plan, sha, write
from combine_expanded import combine, paths
from match_primary_statements import validate_archive, SCHEMA

def fixture_db(p):
 c=sqlite3.connect(p)
 c.executescript('create table global_entities(entity_id,name); create table global_facts(entity_id,taxonomy,concept,unit,start,end,filed,accession,value,source,form);')
 c.execute('insert into global_entities values(?,?)',('SEC:1','Synthetic'))
 tags=['Assets','Liabilities','StockholdersEquity','Revenues','NetIncomeLoss','NetCashProvidedByUsedInOperatingActivities']
 for y in range(2021,2026):
  for tag,v,i in zip(tags,(100,60,40,20,5,3),range(6)):
   c.execute('insert into global_facts values(?,?,?,?,?,?,?,?,?,?,?)',('SEC:1','us-gaap',tag,'USD','' if i<3 else f'{y}-01-01',f'{y}-12-31',f'{y+1}-04-01' if y==2023 else f'{y+1}-03-01',str(y),str(v),'https://example.org/synthetic','10-K'))
 c.commit();c.close()

def quarters():return [f'{y}q{q}' for y in range(2022,2027) for q in (1,2)]

def test_quarter_selection_and_no_overwrite(tmp_path):
 db=tmp_path/'db';fixture_db(db);assert not plan(db,[f'{y}q1' for y in range(2022,2027)])[0]
 out=tmp_path/'plan.csv';result=main(db,out,quarters());assert result['candidate_companies']==1;assert len(read(out))==5;assert result['planned_periods_by_quarter']['2024q2']==1
 with pytest.raises(FileExistsError):main(db,out,quarters())
 with pytest.raises(ValueError):plan(db,['2024q5'])

def archive(p,quarter_date='20240401',missing=False):
 with zipfile.ZipFile(p,'w') as z:
  for name,cols in SCHEMA.items():
   if missing and name=='pre.txt':continue
   cols=sorted(cols);row={k:'x' for k in cols};row['filed']=quarter_date
   z.writestr(name,'\t'.join(cols)+'\n'+'\t'.join(row[k] for k in cols)+'\n')

def test_archive_identity(tmp_path):
 p=tmp_path/'a.zip';archive(p);assert validate_archive(p,'2024q2')['crc_ok']
 with pytest.raises(ValueError,match='quarter'):validate_archive(p,'2024q1')
 p=tmp_path/'b.zip';archive(p,missing=True)
 with pytest.raises(ValueError,match='members'):validate_archive(p,'2024q2')

def evidence(root,rows,planfile,db,q,legacy=False):
 p=root/f'expanded-{q}';p.mkdir(parents=True)
 out=[]
 for r in rows:
  row={k:r[k] for k in ('entity_id','period_end','accession','filed')}
  if not legacy:row.update(taxonomy=r['taxonomy'],currency=r['currency'])
  row.update(matched_fields=6,exact_date_matched_fields=6,all_six_matched=True,all_six_exact_date_and_current_period=True,submission_current_period_exact=True);out.append(row)
 write(p/'period_matches.csv',out,tuple(out[0]))
 (p/'match_summary.json').write_text(json.dumps(dict(quarter=q,db_sha256=sha(db),review_sha256=sha(planfile),archive_sha256='synthetic-'+q,periods_targeted=len(out),period_matches_sha256=sha(p/'period_matches.csv'))))

def test_merge_legacy_and_delta_preserves_and_refuses_duplicates(tmp_path):
 db=tmp_path/'db';fixture_db(db);p=tmp_path/'p.csv';main(db,p,quarters());rr=read(p);old=tmp_path/'old';new=tmp_path/'new'
 for r in rr:
  y=int(r['filed'][:4]);q=f'{y}q'+('2' if r['filed'][5:7]=='04' else '1');evidence(new if q.endswith('2') else old,[r],p,db,q,legacy=q.endswith('1'))
 a=combine([p],[old],tmp_path/'partial');assert a['unchecked_periods']==1 and a['any_path']==0
 a=combine([p],[old,new],tmp_path/'complete');assert a['any_path']==a['unique_exact_current_path']==1 and a['original_filing_verified_companies']==0
 with pytest.raises(ValueError,match='duplicate evidence'):combine([p],[old,old],tmp_path/'duplicate')
 with pytest.raises(FileExistsError):combine([p],[old],tmp_path/'complete')

def test_distinct_content_paths_not_selected(tmp_path):
 db=tmp_path/'db';fixture_db(db);rr,_=plan(db,quarters());assert len(paths(rr))==1
 alt={**rr[0],'accession':'alternate','revenue':'21'};assert len(paths(rr+[alt]))==2
 dup={**rr[0],'accession':'same_content'};assert len(paths(rr+[dup]))==1

def test_hash_tamper_and_mixed_plan(tmp_path):
 db=tmp_path/'db';fixture_db(db);p=tmp_path/'p.csv';main(db,p,quarters());r=read(p)[0];root=tmp_path/'e';evidence(root,[r],p,db,'2022q1');f=root/'expanded-2022q1/period_matches.csv';f.write_text(f.read_text()+'\n')
 with pytest.raises(ValueError,match='digest'):combine([p],[root],tmp_path/'result')

def test_frozen_dispatch_protocol(monkeypatch):
 import windows_entry
 from nilefinreports import ocr
 calls=[];monkeypatch.setattr(ocr,'worker',lambda *args:calls.append(args))
 args=['-m','nilefinreports.ocr','source','out','tesseract','3','eng','250']
 assert windows_entry.dispatch(args+['1'])==0 and calls[-1][-1] is True
 assert windows_entry.dispatch(args+['0'])==0 and calls[-1][-1] is False
 assert windows_entry.dispatch(args)==0 and calls[-1][-1] is False
 assert windows_entry.dispatch(args+['unexpected'])==2
 assert windows_entry.dispatch(['-m','nilefinreports.secure_pdf'])==2

def test_real_matcher_pipeline_synthetic(tmp_path):
 db=tmp_path/'db';fixture_db(db)
 with sqlite3.connect(db) as c:
  c.execute('alter table global_facts add column id text');c.execute('update global_facts set id=cast(rowid as text)')
 p=tmp_path/'p.csv';main(db,p,quarters());r=next(r for r in read(p) if r['filed']=='2024-04-01')
 tags=['Assets','Liabilities','StockholdersEquity','Revenues','NetIncomeLoss','NetCashProvidedByUsedInOperatingActivities']
 tables={'sub.txt':[dict(adsh=r['accession'],cik='1',filed='20240401',form='10-K',period='20231231')],'pre.txt':[],'num.txt':[]}
 for i,(tag,field) in enumerate(zip(tags,CORE)):
  tables['pre.txt'].append(dict(adsh=r['accession'],tag=tag,version='us-gaap/2023',stmt='BS' if i<3 else 'IS' if i<5 else 'CF',inpth='0',report='1',line=str(i),plabel=field))
  tables['num.txt'].append(dict(adsh=r['accession'],tag=tag,version='us-gaap/2023',ddate='20231231',qtrs='0' if i<3 else '4',uom='USD',value=r[field],segments='',coreg=''))
 z=tmp_path/'q2.zip'
 with zipfile.ZipFile(z,'w') as f:
  for name,rr in tables.items():
   import io
   st=io.StringIO();w=csv.DictWriter(st,fieldnames=list(rr[0]),delimiter='\t');w.writeheader();w.writerows(rr);f.writestr(name,st.getvalue())
 out=tmp_path/'e'/'expanded-2024q2'
 result=subprocess.run([sys.executable,str(TOOLS/'match_primary_statements.py'),str(db),str(p),str(z),str(out),'--quarter','2024q2'],capture_output=True,text=True)
 assert result.returncode==0,result.stderr
 assert json.loads((out/'match_summary.json').read_text())['all_six_exact_date_current_period']==1
 assert len(read(out/'fact_evidence.csv'))==6
 assert read(out/'period_matches.csv')[0]['taxonomy']=='us-gaap'
 assert combine([p],[out.parent],tmp_path/'combined')['field_matches']==6
 from continuation_audit import verify_delta,rank_pending
 audit=verify_delta(db,p,out.parent);assert audit['pass'] and audit['matched_field_slots']==6 and not audit['original_filing_verified']
 ranks,upper=rank_pending([p],[out.parent],tmp_path/'combined','2026q3');assert upper['actual_numeric_paths']==0 and upper['optimistic_published_upper_bound']==1 and len(ranks)==4
 # Rehash deliberately altered evidence: semantic validation must still reject it.
 f=out/'fact_evidence.csv';rr=read(f);rr[0]['value']='999';f.unlink();write(f,rr,tuple(rr[0]))
 meta=out/'match_summary.json';m=json.loads(meta.read_text());m['fact_evidence_sha256']=sha(f);meta.write_text(json.dumps(m))
 with pytest.raises(ValueError,match='Plan/value mismatch'):verify_delta(db,p,out.parent)
 with pytest.raises(ValueError,match='Summary digest mismatch'):rank_pending([p],[out.parent],tmp_path/'combined','2026q3')


def test_frozen_restricted_dispatch_platform_and_arguments(monkeypatch,capsys):
    import sys
    import json
    from pathlib import Path
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'tools'))
    import windows_entry
    from nilefinreports import secure_pdf
    calls=[]
    monkeypatch.setattr(secure_pdf,'worker',lambda *args: calls.append(args) or {'restricted_worker':True})
    monkeypatch.setattr(sys,'platform','linux')
    assert windows_entry.dispatch(['-m','nilefinreports.secure_pdf','2','200','eng','3'])==0
    assert calls==[(2,200,'eng',3)]
    assert json.loads(capsys.readouterr().out)=={'restricted_worker':True}
    monkeypatch.setattr(sys,'platform','win32')
    assert windows_entry.dispatch(['-m','nilefinreports.secure_pdf','2','200','eng','3'])==2
    assert len(calls)==1
