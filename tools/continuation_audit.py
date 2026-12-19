"""Independent consistency check of newly generated FSDS evidence; not original review.
Also ranks still-unchecked quarters using actual corroborated rows, not optimistic Q2.
"""
import argparse
import collections as C
import json
import sqlite3
from decimal import Decimal
from pathlib import Path
from expand_plan import key, quarter, read, sha, write
from combine_expanded import legacy_key, paths
from match_primary_statements import CORE, ANNUAL, month_end, taxok


def require(ok, message):
    if not ok:
        raise ValueError(message)


def verify_delta(db, plan, evidence_root):
    """Cross-check all field evidence with immutable Company Facts and pending plan."""
    db, plan, evidence_root = map(Path, (db, plan, evidence_root))
    rows = read(plan)
    lookup = {key(r): r for r in rows}
    require(len(lookup) == len(rows), 'Duplicate pending plan key')
    db_hash, plan_hash = sha(db), sha(plan)
    results, seen, archives = [], set(), set()
    with sqlite3.connect(db.resolve().as_uri()+'?mode=ro', uri=True) as con:
        con.row_factory = sqlite3.Row
        for d in sorted(evidence_root.glob('expanded-*q[1-4]')):
            s = json.loads((d/'match_summary.json').read_text())
            q = d.name.removeprefix('expanded-')
            require(s['quarter'] == q and s['db_sha256'] == db_hash and s['review_sha256'] == plan_hash, 'Unbound delta')
            require(s['archive_sha256'] not in archives, 'Repeated archive digest')
            archives.add(s['archive_sha256'])
            pp, ff = d/'period_matches.csv', d/'fact_evidence.csv'
            require(sha(pp) == s['period_matches_sha256'], 'Period digest mismatch')
            require((sha(ff) if ff.exists() else None) == s['fact_evidence_sha256'], 'Field digest mismatch')
            periods = read(pp)
            current = {key(r): r for r in periods}
            targeted = {k for k, r in lookup.items() if quarter(r['filed']) == q}
            require(len(current) == len(periods) and set(current) == targeted and not seen.intersection(current), 'Period coverage or uniqueness mismatch')
            seen.update(current)
            support = C.defaultdict(set)
            exact_support = C.defaultdict(set)
            sub_periods = C.defaultdict(set)
            fields = read(ff) if ff.exists() else []
            for e in fields:
                k = key(e)
                require(k in current and e['field'] in CORE, 'Unknown field evidence')
                r, p = lookup[k], current[k]
                tags, stmt, qtrs = CORE[e['field']]
                start = r['flow_start'] if qtrs else ''
                require(e['filed'] == r['filed'] and e['source'] == r['source'] and e['start'] == start and Decimal(e['value']) == Decimal(r[e['field']]), 'Plan/value mismatch')
                require(e['concept'] in tags and e['statement'] == stmt and e['fsds_qtrs'] == str(qtrs) and taxok(r['taxonomy'], e['fsds_version']) and e['fsds_ddate'] == month_end(r['period_end']), 'Statement locator mismatch')
                require(bool(e['report']) and bool(e['line']) and e['status'] == 'primary_statement_corroborated_not_original_review', 'Missing locator or invalid status')
                f = con.execute('select * from global_facts where id=?', (e['fact_id'],)).fetchone()
                require(f is not None and all(f[a] == e[b] for a,b in [('entity_id','entity_id'),('taxonomy','taxonomy'),('unit','currency'),('end','period_end'),('accession','accession'),('filed','filed'),('concept','concept'),('start','start')]) and Decimal(f['value']) == Decimal(e['value']) and f['form'] in ANNUAL, 'Company Facts row mismatch')
                require(p['filing_metadata_match'] == 'True', 'Evidence without filing match')
                exact = e['fsds_ddate'] == e['period_end'].replace('-','')
                require(e['date_exact'] == str(exact), 'Exact date flag mismatch')
                support[k].add(e['field'])
                if exact: exact_support[k].add(e['field'])
                sub_periods[k].add(e['sub_period'])
            for k,p in current.items():
                r=lookup[k]; n=len(support[k]); ex=len(exact_support[k])
                require(p['filed']==r['filed'] and p['source']==r['source'] and int(p['expected_fields'])==6 and int(p['matched_fields'])==n and int(p['exact_date_matched_fields'])==ex, 'Period totals mismatch')
                require(p['all_six_matched']==str(n==6) and p['all_six_exact_date_and_current_period']==str(n==6 and ex==6 and p['submission_current_period_exact']=='True'), 'Period flags mismatch')
                require(not n or len(sub_periods[k])==1 and p['submission_current_period_exact']==str(next(iter(sub_periods[k]))==p['period_end'].replace('-','')), 'Submission period mismatch')
            count=sum(map(len,support.values()))
            require(count==s['fields_matched'] and len(periods)==s['periods_targeted'] and s['fields_targeted']==6*len(periods), 'Summary totals mismatch')
            results.append(dict(quarter=q,periods=len(periods),matched_field_slots=count,field_evidence_rows=len(fields),archive_sha256=s['archive_sha256']))
    require(bool(results), 'No delta evidence')
    return {'quarters':results,'periods':len(seen),'matched_field_slots':sum(r['matched_field_slots'] for r in results),'field_evidence_rows':sum(r['field_evidence_rows'] for r in results),'pass':True,'original_filing_verified':False,'scope':'Cross-check evidence locators and exact decimal values against candidate plan and read-only Company Facts; not a second raw FSDS extraction or original review.'}


def rank_pending(plans, roots, combined, published_through):
    combined=Path(combined); summary=json.loads((combined/'expanded_summary.json').read_text())
    lookup={}; legacy=C.defaultdict(set); byhash={}
    for p in map(Path,plans):
        ph=sha(p); byhash[ph]=set()
        for r in read(p):
            k=key(r); lookup.setdefault(k,r); legacy[legacy_key(r)].add(k);byhash[ph].add(k)
    require(set(byhash)==set(summary['plan_sha256']), 'Combined plan digest mismatch')
    bindings={x['period_matches_sha256']:x for x in summary['sources']}; used=set(); checked=set(); matches=C.defaultdict(list)
    for root in map(Path,roots):
        for p in sorted(root.glob('expanded-*q[1-4]/period_matches.csv')):
            d=sha(p); require(d in bindings and d not in used, 'Unbound or duplicate evidence root'); used.add(d)
            s=json.loads((p.parent/'match_summary.json').read_text())
            require(sha(p.parent/'match_summary.json')==bindings[d]['summary_sha256'], 'Summary digest mismatch')
            for r in read(p):
                if 'taxonomy' in r and 'currency' in r:k=key(r)
                else:
                    ks=legacy[legacy_key(r)] & byhash[s['review_sha256']]; require(len(ks)==1,'Ambiguous legacy key');k=next(iter(ks))
                require(k in lookup and k not in checked and k in byhash[s['review_sha256']], 'Invalid checked key');checked.add(k)
                if r['all_six_matched']=='True':matches[r['entity_id']].append(lookup[k])
    require(used==set(bindings),'Missing evidence root')
    pending=read(combined/'unchecked_plan.csv');require({key(r) for r in pending}==set(lookup)-checked and len(pending)==len(lookup)-len(checked) and all(r==lookup[key(r)] for r in pending),'Pending plan mismatch')
    byq=C.defaultdict(list)
    for r in pending:byq[quarter(r['filed'])].append(r)
    baseline={ent for ent,rr in matches.items() if paths(rr)}
    require(len(baseline)==summary['any_path'],'Baseline path mismatch')
    def reach(qs):
        groups={e:list(rr) for e,rr in matches.items()}
        for q in qs:
            for r in byq[q]:groups.setdefault(r['entity_id'],[]).append(r)
        return {e for e,rr in groups.items() if paths(rr)}
    available={q for q in byq if q<=published_through}; selected=set(); current=baseline; ranking=[]
    while available-selected:
        opts=[]
        for q in sorted(available-selected):
            nxt=reach(selected|{q});opts.append((len(nxt-current),len(byq[q]),q,nxt))
        gain,n,q,nxt=max(opts,key=lambda x:x[:3]);selected.add(q);current=nxt
        ranking.append(dict(rank=len(ranking)+1,quarter=q,pending_periods=n,optimistic_increment=gain,optimistic_total=len(nxt),previous_q1_cache_expected=q.endswith('q1') and q>='2022q1'))
    return ranking,{'actual_numeric_paths':len(baseline),'remaining_periods':len(pending),'optimistic_published_upper_bound':len(current),'optimistic_all_upper_bound':len(reach(set(byq))),'published_through_assumption':published_through,'warning':'Upper bounds assume every unchecked row corroborates; not original verification or publication-date certification.'}


def main():
    p=argparse.ArgumentParser();p.add_argument('--db',required=True);p.add_argument('--pending',required=True);p.add_argument('--delta',required=True);p.add_argument('--combined',required=True);p.add_argument('--plan',action='append',required=True);p.add_argument('--root',action='append',required=True);p.add_argument('--published-through',required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    require(not a.output.exists(),'Use new output directory')
    verified=verify_delta(a.db,a.pending,a.delta);ranking,summary=rank_pending(a.plan,a.root,a.combined,a.published_through)
    a.output.mkdir(parents=True,exist_ok=False)
    (a.output/'delta_consistency.json').write_text(json.dumps(verified,indent=2));(a.output/'priority_summary.json').write_text(json.dumps(summary,indent=2));write(a.output/'quarter_priority.csv',ranking,('rank','quarter','pending_periods','optimistic_increment','optimistic_total','previous_q1_cache_expected'));print(json.dumps({'verified':verified,'priority':summary},indent=2))
if __name__=='__main__':main()
