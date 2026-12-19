"""Financial screening on explicitly comparable annual inputs, never substitutes missing values."""
from decimal import Decimal as D
from .globaldb import numeric

KEYS=set('assets prior_assets equity prior_equity liabilities current_assets prior_current_assets current_liabilities prior_current_liabilities revenue prior_revenue gross_profit prior_gross_profit net_income prior_net_income operating_cash_flow retained_earnings ebit market_equity long_term_debt prior_long_term_debt shares prior_shares prior2_assets equity_issued'.split())
def metrics(packet):
    if not isinstance(packet,dict) or set(packet)!= {'annual_comparable','public_manufacturing','values'} or packet['annual_comparable'] is not True or type(packet['public_manufacturing']) is not bool: raise ValueError('Confirm same currency, scope, units and comparable annual periods')
    values=packet['values']
    if not isinstance(values,dict) or set(values)-KEYS: raise ValueError('Unknown metric inputs')
    v={k:D(numeric(x)) for k,x in values.items() if x is not None and k!='equity_issued'}
    def div(a,b): return a/b if a is not None and b is not None and b!=0 else None
    def get(k): return v.get(k)
    def avg(a,b): return (get(a)+get(b))/2 if a in v and b in v else None
    def diff(a,b): return get(a)-get(b) if a in v and b in v else None
    roa=div(get('net_income'),avg('assets','prior_assets')); prior_roa=div(get('prior_net_income'),get('prior_assets'))
    roa_open=div(get('net_income'),get('prior_assets'))
    gm=div(get('gross_profit'),get('revenue')); pgm=div(get('prior_gross_profit'),get('prior_revenue'))
    cr=div(get('current_assets'),get('current_liabilities')); pcr=div(get('prior_current_assets'),get('prior_current_liabilities'))
    lev=div(get('long_term_debt'),get('assets')); plev=div(get('prior_long_term_debt'),get('prior_assets'))
    turnover=div(get('revenue'),get('prior_assets'))
    # Prior opening assets not supplied: do not claim original F-score for asset-turnover or ROA changes.
    compare=lambda a,b,op: int(op(a,b)) if a is not None and b is not None else None
    gt=lambda a,b:a>b
    flags={'positive_net_income':compare(get('net_income'),D(0),gt),'positive_cfo':compare(get('operating_cash_flow'),D(0),gt),'cfo_exceeds_income':compare(get('operating_cash_flow'),get('net_income'),gt),'current_ratio_improved':compare(cr,pcr,gt),'gross_margin_improved':compare(gm,pgm,gt),'leverage_reduced_ending_assets_proxy':compare(plev,lev,gt),'no_share_count_increase_proxy':compare(get('prior_shares'),get('shares'),lambda a,b:a>=b)}
    z=None
    if packet['public_manufacturing'] and all(k in v for k in ('assets','current_assets','current_liabilities','retained_earnings','ebit','market_equity','liabilities','revenue')) and v['assets']>0 and v['liabilities']>0:
        a=v['assets'];z=D('1.2')*(v['current_assets']-v['current_liabilities'])/a+D('1.4')*v['retained_earnings']/a+D('3.3')*v['ebit']/a+D('0.6')*v['market_equity']/v['liabilities']+v['revenue']/a
    result={'roa_average':roa,'net_margin':div(get('net_income'),get('revenue')),'revenue_growth':div(diff('revenue','prior_revenue'),get('prior_revenue')),'gross_margin':gm,'asset_turnover_average':div(get('revenue'),avg('assets','prior_assets')),'total_accruals_to_average_assets':div(diff('net_income','operating_cash_flow'),avg('assets','prior_assets')),'altman_z_public_manufacturing':z}
    from .valuation import piotroski
    full=piotroski(values,comparable=True)
    return {**{k:str(x) if x is not None else None for k,x in result.items()},'piotroski_related_indicators':flags,'piotroski_f_score':full['score'],'piotroski_full_signals':full['signals'],'warning':'Screening only. F-score requires all nine signals; proxies are labeled. Z-score only for public manufacturing.'}
