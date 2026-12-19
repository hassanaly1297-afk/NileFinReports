"""Comparable manual evidence packets: no assumed currency or accounting basis."""
from decimal import Decimal
from . import analysis,core


def compare(packets):
    if not isinstance(packets,list) or not 2<=len(packets)<=1000: raise ValueError('Provide 2–1000 reviewed packets')
    result=[]; context=None; keys=set()
    for p in packets:
        if not isinstance(p,dict) or p.get('status')!='manual_transcription': raise ValueError('Only manual transcription packets accepted')
        kind=core.statement_type(p.get('statement_type')); currency=p.get('currency'); unit=p.get('unit')
        if not isinstance(currency,str) or len(currency)!=3 or unit not in ('units','thousands','millions'): raise ValueError('Currency and unit required')
        ctx=(kind,currency)
        if context is None: context=ctx
        if ctx!=context: raise ValueError('Do not mix currency or statement basis')
        key=(core.ticker(p['ticker']),core.year_value(p['year']))
        if key in keys: raise ValueError('Duplicate company/year')
        keys.add(key)
        values={f:v['value'] for f,v in p['figures'].items()}
        ratios=analysis.ratios(values)
        scale={'units':1,'thousands':1000,'millions':1000000}[unit]
        result.append({'ticker':key[0],'year':key[1],'currency':currency,'statement_type':kind,
                       'values_in_units':{f:str(Decimal(v)*scale) for f,v in values.items()},'ratios':ratios,
                       'sha256':p.get('sha256')})
    return {'comparisons':sorted(result,key=lambda x:(x['ticker'],x['year'])),'warning':'Manual transcriptions only; check comparable periods, restatements, policies and scope. Not independent verification.'}
