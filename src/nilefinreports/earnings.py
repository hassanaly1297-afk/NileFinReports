"""Accounting research estimators: explicit comparable samples, no imputation.
Modified Jones: estimate Jones coefficients within a supplied industry-year cohort,
then adjust revenue changes for receivables when computing normal accruals.
Persistence: firm-level OLS of scaled earnings on preceding scaled earnings.
"""
from .globaldb import numeric
from decimal import Decimal


def _number(x):
    if x is None: raise ValueError('Missing required financial input')
    return float(Decimal(numeric(x)))


def _ols(x, y):
    try:
        import numpy as np
    except ImportError as exc: raise ValueError('Install the econometrics extra (numpy)') from exc
    x=np.asarray(x,dtype=float); y=np.asarray(y,dtype=float)
    if len(y)<=x.shape[1] or not np.isfinite(x).all() or not np.isfinite(y).all():
        raise ValueError('Insufficient or invalid regression observations')
    # Column scaling avoids artificial rank loss when monetary values are large.
    scales=np.linalg.norm(x,axis=0)
    if (scales==0).any(): raise ValueError('Rank-deficient regressors')
    b,_,rank,s=np.linalg.lstsq(x/scales,y,rcond=None)
    if rank!=x.shape[1] or s[-1]<=0 or s[0]/s[-1]>1e10:
        raise ValueError('Ill-conditioned or rank-deficient regression')
    beta=b/scales; residual=y-x@beta
    sst=float(((y-y.mean())**2).sum()); sse=float((residual**2).sum())
    return beta.tolist(), {'n':len(y),'rank':int(rank),'condition_scaled':float(s[0]/s[-1]),'r_squared':1-sse/sst if sst>0 else None}


def modified_jones(rows, *, comparable=False):
    if comparable is not True: raise ValueError('Confirm comparable annual nonfinancial observations, currency, scope and accounting policy')
    if not isinstance(rows,list) or not 10<=len(rows)<=100000: raise ValueError('Supply 10–100000 firms in a single industry-year cohort')
    x=[]; y=[]; adjusted=[]; seen=set(); group=None
    fields=('prior_assets','net_income','operating_cash_flow','revenue','prior_revenue','receivables','prior_receivables','gross_ppe')
    for row in rows:
        if not isinstance(row,dict): raise ValueError('Invalid observation')
        ident=row.get('entity_id'); sector=row.get('industry'); year=row.get('year'); currency=row.get('currency'); scope=row.get('scope')
        if not isinstance(ident,str) or not ident.strip() or ident in seen or not isinstance(sector,str) or not sector.strip() or type(year) is not int or not 1900<=year<=2200 or not isinstance(currency,str) or len(currency)!=3 or scope not in ('standalone','consolidated'):
            raise ValueError('Require unique firms and a common industry, year, currency and statement scope')
        key=(sector,year,currency,scope)
        if group is None: group=key
        if key!=group: raise ValueError('Mixed industry-year/currency/scope cohort')
        seen.add(ident)
        a,ni,cfo,rev,prev,rec,prec,ppe=(_number(row.get(k)) for k in fields)
        if a<=0 or ppe<0: raise ValueError('Positive lagged assets and nonnegative gross PPE required')
        dr=rev-prev; dc=rec-prec
        x.append([1/a,dr/a,ppe/a]); adjusted.append([1/a,(dr-dc)/a,ppe/a]); y.append((ni-cfo)/a)
    beta,diagnostics=_ols(x,y)
    results=[]
    for row,total,features in zip(rows,y,adjusted):
        normal=sum(b*v for b,v in zip(beta,features));results.append({'entity_id':row['entity_id'],'total_accruals_scaled':total,'nondiscretionary_accruals':normal,'discretionary_accruals':total-normal})
    return {'method':'Jones estimation, receivables-adjusted prediction (Modified Jones)','coefficients':dict(zip(('inverse_assets','delta_revenue','gross_ppe'),beta)),'diagnostics':diagnostics,'results':results,'warning':'Research estimate, not proof of earnings management. Cohort selection and source review remain the researcher’s responsibility.'}


def persistence(rows, *, comparable=False):
    if comparable is not True or not isinstance(rows,list) or not 6<=len(rows)<=1000: raise ValueError('Provide at least six comparable consecutive annual observations')
    values=[]; prior=None; group=None
    for row in rows:
        year=row.get('year'); entity=row.get('entity_id'); currency=row.get('currency'); scope=row.get('scope')
        if type(year) is not int or not 1900<=year<=2200 or not isinstance(entity,str) or not entity.strip() or not isinstance(currency,str) or len(currency)!=3 or scope not in ('standalone','consolidated'): raise ValueError('Specify year, company, currency and scope')
        key=(entity,currency,scope)
        if group is None: group=key
        if key!=group or (prior is not None and year!=prior+1): raise ValueError('Require a single comparable consecutive annual series')
        a=_number(row.get('prior_assets')); ni=_number(row.get('net_income'))
        if a<=0: raise ValueError('Lagged assets must be positive')
        values.append(ni/a);prior=year
    beta,diagnostics=_ols([[1,v] for v in values[:-1]],values[1:])
    return {'method':'OLS of earnings/lagged assets on preceding earnings/lagged assets','intercept':beta[0],'persistence':beta[1],'diagnostics':diagnostics,'warning':'Historical descriptive association; not a forecast or audit opinion.'}
