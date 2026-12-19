"""Offline evidence retrieval: deterministic answers contain only stored facts.
No raw document text is interpreted as instructions; no network or model required.
"""
from . import globaldb
from datetime import date

ALIASES={
 'revenue':('revenue','RevenueFromContractWithCustomerExcludingAssessedTax','Revenues','SalesRevenueNet','Revenue'),
 'assets':('Assets','assets'),
 'liabilities':('Liabilities','liabilities'),
 'equity':('StockholdersEquity','Equity','equity'),
 'net_income':('NetIncomeLoss','ProfitLoss','net_income'),
 'operating_cash_flow':('NetCashProvidedByUsedInOperatingActivities','CashFlowsFromUsedInOperatingActivities','operating_cash_flow'),
}

def answer(con,entity,field,period_end,as_of=''):
    if not entity or field not in ALIASES: raise ValueError('Specify exact ticker/entity and supported field')
    if date.fromisoformat(period_end).isoformat()!=period_end: raise ValueError('Specify ISO period end')
    if as_of and date.fromisoformat(as_of).isoformat()!=as_of: raise ValueError('Specify ISO as-of date')
    # Query only exact entity, explicit period, taxonomy concept; return every revision (within cap).
    result=[]
    for concept in ALIASES[field]:
        for r in con.execute('''SELECT f.*, e.name,e.ticker FROM global_facts f JOIN global_entities e USING(entity_id) WHERE (e.entity_id=? OR e.ticker=?) AND concept=? AND end=? AND (?='' OR (filed<>'' AND filed<=?)) ORDER BY filed DESC,id LIMIT 201''',(entity,entity,concept,period_end,as_of,as_of)):
            result.append(dict(r))
            if len(result)>200: raise ValueError('More than 200 matching facts; narrow the source manually')
    candidates=[{k:r[k] for k in ('id','entity_id','name','ticker','taxonomy','concept','value','unit','start','end','filed','scope','accession','source','locator','status')} for r in result]
    if not candidates: state='not_found'
    elif len({(r['entity_id'],r['value'],r['unit'],r['start'],r['scope']) for r in candidates})>1: state='multiple_contexts_or_conflicts'
    else: state='evidence_found_review_required'
    return {'status':state,'field':field,'period_end':period_end,'evidence':candidates,'warning':'No automatic choice among revisions, aliases, contexts or currencies; inspect original sources. Unknown filing dates excluded by as-of filters.'}
