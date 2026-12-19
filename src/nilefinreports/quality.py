"""Conservative annual coverage audit for sourced, consolidated financial facts."""
from collections import defaultdict
from datetime import date
from decimal import Decimal, localcontext
from .retrieval import ALIASES

CORE = ('assets','liabilities','equity','revenue','net_income','operating_cash_flow')
# Do not silently map noncontrolling-interest equity, net income attributable to
# parent only, or banking-specific revenue to consolidated totals.
MAP = {concept: field for field in CORE for concept in ALIASES[field]}
ANNUAL = ('10-K','10-K/A','20-F','20-F/A','40-F','40-F/A')


def annual_coverage(con, start=2021, end=2025, as_of=''):
    """Count same-currency, same-end annual periods; exclude ambiguous values.

    Only source transcriptions and documented derived totals are eligible. SEC
    candidates remain excluded until reviewed. Conflicting revisions remain
    conflicts rather than being silently chosen. A filing date is required.
    """
    if type(start) is not int or type(end) is not int or not 1900<=start<=end<=2100:
        raise ValueError('Invalid coverage years')
    if as_of and date.fromisoformat(as_of).isoformat()!=as_of:
        raise ValueError('Use ISO as-of date')
    company_ids = {r[0]:r[1] for r in con.execute('SELECT entity_id,ticker FROM global_entities')}
    groups=defaultdict(lambda: defaultdict(lambda: defaultdict(set)))
    filters = "status IN ('source_transcription','derived_from_source') AND scope='consolidated' AND filed<>'' AND end BETWEEN ? AND ?"
    params=[f'{start:04d}-01-01',f'{end:04d}-12-31']
    if as_of:
        filters+=' AND filed<=?';params.append(as_of)
    for r in con.execute('SELECT entity_id,taxonomy,concept,unit,start,end,form,value FROM global_facts WHERE '+filters,params):  # nosec B608 - fixed filters, bound values
        entity,tax,concept,unit,begin,finish,form,value=r
        field=MAP.get(concept)
        if not field or form not in ANNUAL or tax not in ('manual-source','us-gaap','ifrs-full') or len(unit)!=3 or not unit.isascii() or not unit.isalpha() or unit!=unit.upper():
            continue
        if field in CORE[:3]:
            if begin: continue
        else:
            if not begin or not 350 <= (date.fromisoformat(finish)-date.fromisoformat(begin)).days+1 <= 380:
                continue
        groups[entity][(finish,unit)][field].add((begin,Decimal(value)))
    result=[]
    for entity,ticker in sorted(company_ids.items()):
        periods=[]
        for (finish,unit),values in groups.get(entity,{}).items():
            conflicts=[f for f in CORE if len(values.get(f,()))>1]
            missing=[f for f in CORE if not values.get(f)]
            flow_starts={next(iter(values[f]))[0] for f in CORE[3:] if len(values.get(f,()))==1}
            consistent=len(flow_starts)<=1
            balance_ok=None
            if all(len(values.get(f,()))==1 for f in CORE[:3]):
                a,l,e=(next(iter(values[f]))[1] for f in CORE[:3])
                with localcontext() as ctx:
                    ctx.prec=320; balance_ok=a==l+e
            periods.append({'end':finish,'currency':unit,'missing':missing,'conflicts':conflicts,'flow_period_consistent':consistent,'balance_exact':balance_ok,'complete':not missing and not conflicts and consistent and balance_ok is True})
        # More than one complete fiscal end or currency in a year is ambiguous.
        valid=defaultdict(list)
        for p in periods:
            if p['complete']: valid[p['end'][:4]].append(p)
        complete_years=[y for y,p in sorted(valid.items()) if len(p)==1]
        currencies={valid[y][0]['currency'] for y in complete_years}
        result.append({'entity_id':entity,'ticker':ticker,'complete_years':complete_years,'complete':len(complete_years)==end-start+1 and len(currencies)==1,'periods':sorted(periods,key=lambda p:(p['end'],p['currency']))})
    return {'start':start,'end':end,'as_of':as_of or None,'companies':len(result),'complete_companies':sum(r['complete'] for r in result),'facts':con.execute('SELECT count(*) FROM global_facts').fetchone()[0],'criterion':'Six annual sourced consolidated core facts, same currency and fiscal end, coherent flow starts, exact accounting equation; candidates and conflicting revisions excluded. Fiscal year is calendar year of period end; not independent verification.','entities':result}
