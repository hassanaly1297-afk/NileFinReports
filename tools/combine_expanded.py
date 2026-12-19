"""Combine existing Q1 evidence and new quarter deltas without changing old files."""
import argparse, collections as C, json, re
from datetime import date,timedelta
from decimal import Decimal
from pathlib import Path
from expand_plan import CORE, key, read, write, sha, quarter, COLUMNS

def legacy_key(r):return (r['entity_id'],r['period_end'],r['accession'])
def content(r):return (r['taxonomy'],r['currency'],r['period_end'],r['flow_start'],*(Decimal(r[f]) for f in CORE))
def paths(rows):
 byyear=C.defaultdict(list)
 for r in rows:byyear[int(r['period_end'][:4])].append(r)
 paths=[()]
 for year in range(2021,2026):
  unique={}
  for r in sorted(byyear[year],key=lambda r:(r['filed'],r['accession'])):unique.setdefault(content(r),r)
  nextpaths=C.defaultdict(list)
  for r in unique.values():
   for p in paths:
    if p and (p[-1]['taxonomy']!=r['taxonomy'] or p[-1]['currency']!=r['currency'] or date.fromisoformat(p[-1]['period_end'])+timedelta(days=1)!=date.fromisoformat(r['flow_start'])):continue
    k=(r['taxonomy'],r['currency'],r['period_end'])
    if len(nextpaths[k])<2:nextpaths[k].append((*p,r))
  paths=[p for ps in nextpaths.values() for p in ps]
  if not paths:break
 return paths

def combine(plan_paths, evidence_dirs, output):
 output=Path(output)
 if output.exists():raise FileExistsError('Use a new delta output directory')
 lookup={}; legacy=C.defaultdict(set);plan_hashes=set();plan_keys_by_hash={};db_hashes=set()
 for p in map(Path,plan_paths):
  digest=sha(p);plan_hashes.add(digest); plan_keys_by_hash[digest]=set()
  meta=p.with_suffix('.json')
  if meta.is_file():
   m=json.loads(meta.read_text());
   if m['plan_sha256']!=digest:raise ValueError('Plan digest mismatch')
   db_hashes.add(m['db_sha256'])
  local=set()
  for r in read(p):
   k=key(r)
   if k in local:raise ValueError('Duplicate plan key')
   local.add(k);plan_keys_by_hash[digest].add(k)
   if k in lookup and (content(lookup[k])!=content(r) or lookup[k]['filed']!=r['filed'] or lookup[k]['source']!=r['source']):raise ValueError('Conflicting plan key')
   lookup.setdefault(k,r);legacy[legacy_key(r)].add(k)
 groups=C.defaultdict(list);seen=set();totals=C.Counter();sources=[];archive_quarters={}
 for directory in map(Path,evidence_dirs):
  for p in sorted(directory.glob('expanded-*q[1-4]/period_matches.csv')):
   q=p.parent.name.removeprefix('expanded-')
   if not re.fullmatch(r'20\d{2}q[1-4]',q):raise ValueError('Invalid evidence quarter')
   summary=json.loads((p.parent/'match_summary.json').read_text()); db_hashes.add(summary['db_sha256'])
   if summary['quarter']!=q or summary['review_sha256'] not in plan_hashes:raise ValueError('Evidence quarter/plan mismatch')
   if summary['archive_sha256'] in archive_quarters and archive_quarters[summary['archive_sha256']]!=q:raise ValueError('Same archive digest for distinct quarters')
   archive_quarters[summary['archive_sha256']]=q
   if 'period_matches_sha256' in summary and summary['period_matches_sha256']!=sha(p):raise ValueError('Evidence digest mismatch')
   f=p.parent/'fact_evidence.csv'
   if 'fact_evidence_sha256' in summary and summary['fact_evidence_sha256']!=(sha(f) if f.exists() else None):raise ValueError('Fact evidence digest mismatch')
   sources.append(dict(quarter=q,period_matches_sha256=sha(p),fact_evidence_sha256=sha(f) if f.exists() else None,summary_sha256=sha(p.parent/'match_summary.json'),archive_sha256=summary['archive_sha256']))
   matched=read(p)
   if len(matched)!=summary['periods_targeted']:raise ValueError('Evidence row count mismatch')
   for r in matched:
    if 'taxonomy' in r and 'currency' in r:k=key(r)
    else:
     candidates=legacy[legacy_key(r)] & plan_keys_by_hash[summary['review_sha256']]
     if len(candidates)!=1:raise ValueError('Legacy evidence cannot be uniquely joined')
     k=next(iter(candidates))
    if k not in lookup or k not in plan_keys_by_hash[summary['review_sha256']] or k in seen or quarter(r['filed'])!=q or r['filed']!=lookup[k]['filed']:raise ValueError('Unbound or duplicate evidence')
    n=int(r['matched_fields']); exact=int(r['exact_date_matched_fields']);all_six=r['all_six_matched']=='True';strict=r['all_six_exact_date_and_current_period']=='True'
    if not 0<=exact<=n<=6 or all_six!=(n==6) or (strict and (not all_six or exact!=6 or r['submission_current_period_exact']!='True')):raise ValueError('Inconsistent match flags')
    seen.add(k);totals['field_checks']+=6;totals['field_matches']+=n;totals['filing_period_checks']+=1
    if all_six:groups[r['entity_id']].append({**lookup[k],'exact_current':str(strict),'match_quarter':q,'review_status':'fsds_corroborated_not_original_review'})
 if len(db_hashes)>1:raise ValueError('Mixed database snapshots')
 progress=[];selected=[];strict_selected=[];conflicts=[];counts=C.Counter();potential=C.defaultdict(list)
 for k,r in lookup.items():potential[r['entity_id']].append(r)
 for ent in sorted(potential):
  rows=groups[ent];pp=paths(rows);strict=paths([r for r in rows if r['exact_current']=='True']);counts['any_path']+=bool(pp);counts['unique_content_path']+=len(pp)==1;counts['ambiguous_path']+=len(pp)>1;counts['exact_current_path']+=bool(strict);counts['unique_exact_current_path']+=len(strict)==1
  progress.append(dict(entity_id=ent,complete_numeric_path=bool(pp),unique_content_path=len(pp)==1,ambiguous_path=len(pp)>1,exact_current_path=bool(strict),unique_exact_current_path=len(strict)==1,matched_filing_periods=len(rows),unchecked_periods=sum(key(r) not in seen for r in potential[ent])))
  if len(pp)==1:selected.extend(pp[0])
  if len(strict)==1:strict_selected.extend(strict[0])
  if len(pp)>1:
   for r in rows:conflicts.append({**r,'resolution':'unresolved','reviewer':'','original_filing_evidence':''})
 unchecked=[r for k,r in sorted(lookup.items()) if k not in seen]
 output.mkdir(parents=True,exist_ok=False)
 write(output/'expanded_company_progress.csv',progress,('entity_id','complete_numeric_path','unique_content_path','ambiguous_path','exact_current_path','unique_exact_current_path','matched_filing_periods','unchecked_periods'))
 cols=(*COLUMNS,'exact_current','match_quarter','review_status')
 write(output/'unique_corroborated_paths.csv',selected,cols);write(output/'unique_exact_current_paths.csv',strict_selected,cols);write(output/'conflict_ledger.csv',conflicts,(*cols,'resolution','reviewer','original_filing_evidence'));write(output/'unchecked_plan.csv',unchecked)
 stats={**totals,**counts,'candidate_companies':len(progress),'unchecked_periods':len(unchecked),'unchecked_by_quarter':dict(sorted(C.Counter(quarter(r['filed']) for r in unchecked).items())),'original_filing_verified_companies':0,'plan_sha256':sorted(plan_hashes),'db_sha256':next(iter(db_hashes),None),'sources':sources,'status':'numeric corroboration only; no scope or PIT approval; unresolved conflicts not selected; uniqueness among checked evidence only'}
 (output/'expanded_summary.json').write_text(json.dumps(stats,indent=2),encoding='utf-8');print(json.dumps(stats,indent=2));return stats
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--plan',action='append',required=True);p.add_argument('--evidence-root',action='append',required=True);p.add_argument('--output',required=True);a=p.parse_args();combine(a.plan,a.evidence_root,a.output)
