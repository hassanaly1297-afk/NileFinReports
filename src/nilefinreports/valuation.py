"""Explicit comparable inputs, exact Decimal calculations; no missing-value imputation."""
from decimal import Decimal as D
from .globaldb import numeric

def d(v): return D(numeric(v))
def required(values, keys):
    if not isinstance(values,dict): raise ValueError('Expected object')
    return {k:d(values[k]) for k in keys if k in values and values[k] is not None}

def piotroski(values, *, comparable=False):
    """Original nine signals. Opening assets used for ROA, average assets for leverage.
    Equity issuance must be independently reviewed (share count is not a proxy).
    """
    if comparable is not True: raise ValueError('Confirm comparable annual periods, scope and accounting basis')
    keys='assets prior_assets prior2_assets net_income prior_net_income operating_cash_flow long_term_debt prior_long_term_debt current_assets prior_current_assets current_liabilities prior_current_liabilities gross_profit prior_gross_profit revenue prior_revenue'.split()
    v=required(values,keys)
    def ratio(a,b): return v[a]/v[b] if a in v and b in v and v[b]>0 else None
    def lever(a,b,c): return 2*v[a]/(v[b]+v[c]) if all(k in v for k in (a,b,c)) and v[b]>0 and v[c]>0 else None
    def gt(a,b): return int(a>b) if a is not None and b is not None else None
    roa=ratio('net_income','prior_assets'); proa=ratio('prior_net_income','prior2_assets'); cfo=ratio('operating_cash_flow','prior_assets')
    issue=values.get('equity_issued')
    if issue is not None and type(issue) is not bool: raise ValueError('equity_issued must be reviewed boolean')
    flags={'positive_roa':gt(roa,D(0)),'positive_cfo':gt(cfo,D(0)),'delta_roa':gt(roa,proa),'accrual':gt(cfo,roa), 'lower_leverage':gt(lever('prior_long_term_debt','prior_assets','prior2_assets'),lever('long_term_debt','assets','prior_assets')), 'higher_liquidity':gt(ratio('current_assets','current_liabilities'),ratio('prior_current_assets','prior_current_liabilities')), 'no_equity_issue':int(not issue) if issue is not None else None,'higher_margin':gt(ratio('gross_profit','revenue'),ratio('prior_gross_profit','prior_revenue')), 'higher_turnover':gt(ratio('revenue','prior_assets'),ratio('prior_revenue','prior2_assets'))}
    return {'signals':flags,'score':sum(flags.values()) if None not in flags.values() else None,'missing':[k for k,x in flags.items() if x is None]}

def cashflows(values):
    v=required(values,'ebit tax_rate depreciation capex delta_working_capital net_income net_borrowing'.split())
    if 'tax_rate' in v and not 0<=v['tax_rate']<=1: raise ValueError('tax_rate must be 0–1')
    if 'capex' in v and v['capex']<0: raise ValueError('capex is positive cash outflow')
    common=('depreciation','capex','delta_working_capital'); adj=v['depreciation']-v['capex']-v['delta_working_capital'] if all(k in v for k in common) else None
    fcff=v['ebit']*(1-v['tax_rate'])+adj if adj is not None and {'ebit','tax_rate'}<=v.keys() else None
    fcfe=v['net_income']+adj+v['net_borrowing'] if adj is not None and {'net_income','net_borrowing'}<=v.keys() else None
    return {'fcff':str(fcff) if fcff is not None else None,'fcfe':str(fcfe) if fcfe is not None else None}

def wacc(equity,debt,cost_equity,cost_debt,tax_rate):
    e,b,ke,kd,t=map(d,(equity,debt,cost_equity,cost_debt,tax_rate))
    if min(e,b,ke,kd)<0 or e+b<=0 or not 0<=t<=1: raise ValueError('Invalid WACC inputs')
    return str((e*ke+b*kd*(1-t))/(e+b))

def dcf(flows,discount,growth):
    if not isinstance(flows,list) or not 1<=len(flows)<=100: raise ValueError('Provide 1–100 explicit annual cash flows')
    flows=list(map(d,flows)); r,g=map(d,(discount,growth))
    if not -1<g<r or r<=0 or flows[-1]<0: raise ValueError('Require discount > growth > -1 and nonnegative terminal base')
    pv=sum(x/(1+r)**i for i,x in enumerate(flows,1)); terminal=flows[-1]*(1+g)/(r-g)/(1+r)**len(flows)
    return {'explicit_pv':str(pv),'terminal_pv':str(terminal),'value':str(pv+terminal),'warning':'Scenario, not a market price; use FCFF/WACC or FCFE/cost of equity consistently.'}

def changes(current,prior,base):
    c,p,b=map(d,(current,prior,base)); return {'absolute':str(c-p),'horizontal':str((c-p)/p) if p!=0 else None,'vertical':str(c/b) if b!=0 else None}
