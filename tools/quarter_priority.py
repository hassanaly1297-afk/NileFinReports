"""Rank outstanding SEC inputs by optimistic five-year candidate coverage, not verification."""
import argparse, collections as C, json
from pathlib import Path
from expand_plan import read, key, quarter, write, sha
from combine_expanded import paths, legacy_key

def analyze(old_plan,old_evidence,pending_path,output):
 output=Path(output)
 if output.exists():raise FileExistsError('Use a new output directory')
 old={legacy_key(r):r for r in read(old_plan)}; matched=[]
 for p in sorted(Path(old_evidence).glob('expanded-*q[1-4]/period_matches.csv')):
  for r in read(p):
   if r['all_six_matched']=='True':matched.append(old[legacy_key(r)])
 pending=read(pending_path); byq=C.defaultdict(list)
 for r in pending:byq[quarter(r['filed'])].append(r)
 def reach(qs):
  rows=C.defaultdict(list)
  for r in matched:rows[r['entity_id']].append(r)
  for q in qs:
   for r in byq.get(q,[]):rows[r['entity_id']].append(r)
  return {ent for ent,rr in rows.items() if paths(rr)}
 baseline=reach([]);first={f'{y}q2' for y in range(2021,2026)};available={q for q in byq if q<='2026q3'}
 results=[];selected=set(first);reachable=reach(selected)
 first_count=len(reachable)
 # Rank after mandated Q2 inputs; zero marginal gain can still help in combination.
 while available-selected:
  candidates=[]
  for q in sorted(available-selected):
   nxt=reach(selected|{q}); candidates.append((len(nxt-reachable),len(byq[q]),q,nxt))
  gain,n,q,nxt=max(candidates,key=lambda t:(t[0],t[1],t[2]));selected.add(q);reachable=nxt
  results.append(dict(rank=len(results)+1,quarter=q,pending_periods=n,optimistic_increment=gain,optimistic_total=len(nxt),availability='listed_officially_through_2026q3',existing_Q1_archive=(q.endswith('q1') and q>='2022q1')))
 output.mkdir(parents=True)
 write(output/'quarter_priority.csv',results,('rank','quarter','pending_periods','optimistic_increment','optimistic_total','availability','existing_Q1_archive'))
 summary={'checked_numeric_paths':len(baseline),'mandatory_Q2_quarters':sorted(first),'optimistic_Q2_only_plus_existing_matches':first_count,'optimistic_all_published_quarters':len(reachable),'optimistic_all_including_not_yet_published':len(reach(byq)),'remaining_2026q4_periods':len(byq.get('2026q4',[])),'pending_plan_sha256':sha(pending_path),'warning':'Upper bounds assume every pending row corroborates. No new match or original review performed. Existing Q1 evidence retained; only previously unchecked rows require local cached raw inputs. Official listing checked through 2026q3.'}
 (output/'coverage_summary.json').write_text(json.dumps(summary,indent=2));print(json.dumps(summary,indent=2));return summary
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('old_plan');p.add_argument('old_evidence');p.add_argument('pending_plan');p.add_argument('output');a=p.parse_args();analyze(a.old_plan,a.old_evidence,a.pending_plan,a.output)
