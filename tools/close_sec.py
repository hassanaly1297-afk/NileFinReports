"""Private continuation orchestrator; processes remaining SEC quarters and combines evidence.
Run from an extracted private snapshot with an external workspace. No data promotion.
"""
import argparse
import hashlib
import json
from pathlib import Path
from continue_local import execute
from expand_plan import sha
from combine_expanded import combine
from audit_candidate_data import audit
from continuation_audit import rank_pending
from release_gate import atomic_json


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',type=Path,default=Path(__file__).resolve().parents[1]);p.add_argument('--search',action='append',required=True);p.add_argument('--workspace',type=Path,required=True);p.add_argument('--published-through',default='2026q3');p.add_argument('--download',action='store_true');p.add_argument('--user-agent',default='');a=p.parse_args()
    root=a.root.resolve();workspace=a.workspace.resolve();qa=root/'qa';base=qa/'continuation_checkpoint';pending=base/'combined/unchecked_plan.csv';db=root/'data/SEC_CompanyFacts_2021_2025.sqlite'
    if workspace==root or root in workspace.parents:raise ValueError('Keep workspace outside the extracted private package')
    results=execute(db,pending,a.search,workspace/'batch',a.published_through,a.download,a.user_agent)
    if not results['validation'] or not results['validation']['pass']:
        print(json.dumps(results,indent=2));return 1
    plans=[qa/'sec-data-20261216/expanded_plan.csv',qa/'post9_delta/expanded_all_quarters.csv',qa/'post9_delta/combined/unchecked_plan.csv',qa/'post10_delta/combined/unchecked_plan.csv',qa/'post11_delta/combined/unchecked_plan.csv',pending]
    roots=[qa/'sec-data-20261216',qa/'post10_delta/matches',qa/'post11_delta/matches',base/'matches',workspace/'batch/matches']
    identity=hashlib.sha256(json.dumps([sha(x) for x in plans]+[sha(x) for r in roots for x in sorted(r.glob('expanded-*/match_summary.json'))],sort_keys=True).encode()).hexdigest()
    destination=workspace/('merged-'+identity[:16]);destination.mkdir(exist_ok=True)
    # Incomplete outputs are preserved for investigation; only use a new workspace after failure.
    if (destination/'combined').exists():
        if not (destination/'completion.json').is_file():raise ValueError('Incomplete merged snapshot; preserve it and use a fresh workspace')
        previous=json.loads((destination/'completion.json').read_text());
        if previous['identity']!=identity:raise ValueError('Unexpected merge identity')
        for name,digest in previous['files'].items():
            if sha(destination/name)!=digest:raise ValueError('Merged evidence modified')
    else:
        summary=combine(plans,roots,destination/'combined');review=audit(root/'data',destination/'combined',destination/'audit');rank,upper=rank_pending(plans,roots,destination/'combined',a.published_through)
        atomic_json(destination/'priority.json',{'ranking':rank,'summary':upper})
        files={x.relative_to(destination).as_posix():sha(x) for x in destination.rglob('*') if x.is_file()}
        atomic_json(destination/'completion.json',{'identity':identity,'files':files,'summary':summary,'original_filing_verified':False})
    print('Merged evidence:',destination.name);return 0 if results['all_in_scope_processed'] else 1
if __name__=='__main__':raise SystemExit(main())
