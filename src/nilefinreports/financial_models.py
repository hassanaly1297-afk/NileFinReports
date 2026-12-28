"""Explicit financial model inputs and documented equations.

This module does not invent prices or prior-period values. Monetary inputs
are supplied in one reviewed currency and unit. Costs/expenses are positive
outflows. Ratios with unsupported/missing denominators abstain.
"""
from decimal import Decimal as D, localcontext
from .globaldb import numeric

BASE_FIELDS = frozenset('assets liabilities equity current_assets current_liabilities cash short_term_investments receivables inventory payables net_ppe revenue gross_profit cost_of_sales operating_profit ebit pretax_income net_income continuing_income interest_expense operating_cash_flow capex debt long_term_debt depreciation sga retained_earnings market_equity stock_price weighted_average_shares ending_shares dividends_per_share tax_rate purchases'.split())
FIELDS = BASE_FIELDS | {'prior_'+x for x in BASE_FIELDS} | {'period_days'}
CFA='https://www.cfainstitute.org/sites/default/files/-/media/documents/support/programs/cfa/cfa_program_level_ii_financial_ratio_list.pdf'
BENEISH='https://doi.org/10.2469/faj.v69.n2.1'
MODELS={
'current_ratio':('current_assets / current_liabilities','multiple'),
'quick_ratio':('(cash + short_term_investments + receivables) / current_liabilities','multiple'),
'cash_ratio':('(cash + short_term_investments) / current_liabilities','multiple'),
'working_capital':('current_assets - current_liabilities','input monetary unit'),
'working_capital_turnover':('revenue / average(current_assets-current_liabilities)','multiple'),
'net_margin':('net_income / revenue','fraction'),
'gross_margin':('gross_profit / revenue','fraction'),
'operating_margin':('operating_profit / revenue','fraction'),
'return_on_average_assets':('net_income / average(assets)','fraction'),
'return_on_average_equity':('net_income / average(equity)','fraction'),
'roic':('ebit*(1-tax_rate) / (average(debt)+average(equity))','fraction'),
'asset_turnover':('revenue / average(assets)','multiple'),
'inventory_turnover':('cost_of_sales / average(inventory)','multiple'),
'receivables_turnover':('revenue / average(receivables)','multiple'),
'payables_turnover':('purchases / average(payables)','multiple'),
'inventory_days':('period_days / inventory_turnover','days'),
'receivable_days':('period_days / receivables_turnover','days'),
'payable_days':('period_days / payables_turnover','days'),
'cash_conversion_cycle':('inventory_days + receivable_days - payable_days','days'),
'debt_to_equity':('interest-bearing debt / equity','multiple'),
'debt_to_assets':('interest-bearing debt / assets','fraction'),
'liabilities_to_assets':('liabilities / assets','fraction'),
'equity_ratio':('equity / assets','fraction'),
'interest_coverage':('ebit / interest_expense','multiple'),
'operating_cash_flow':('operating_cash_flow','input monetary unit'),
'free_cash_flow':('operating_cash_flow - capex','input monetary unit'),
'cash_flow_to_debt':('operating_cash_flow / debt','multiple'),
'cash_flow_to_income':('operating_cash_flow / net_income','multiple'),
'accruals_to_average_assets':('(net_income-operating_cash_flow) / average(assets)','fraction'),
'equity_multiplier':('average(assets) / average(equity)','multiple'),
'dupont_roe':('net_margin * asset_turnover * equity_multiplier','fraction'),
'eps':('net_income attributable to ordinary shares / weighted_average_shares','monetary units/share'),
'price_to_earnings':('stock_price / eps','multiple'),
'book_value_per_share':('ordinary equity / ending_shares','monetary units/share'),
'price_to_book':('stock_price / book_value_per_share','multiple'),
'dividend_yield':('dividends_per_share / stock_price','fraction'),
'asset_growth':('(assets-prior_assets)/prior_assets','fraction'),
'revenue_growth':('(revenue-prior_revenue)/prior_revenue','fraction'),
'net_income_growth':('(net_income-prior_net_income)/prior_net_income','fraction'),
'common_size_current_assets':('current_assets / assets','fraction'),
'common_size_liabilities':('liabilities / assets','fraction'),
'common_size_cogs':('cost_of_sales / revenue','fraction'),
'altman_z_public_manufacturing':('1.2*WC/A + 1.4*RE/A + 3.3*EBIT/A + 0.6*market_equity/liabilities + revenue/A','score'),
'beneish_m_score':('-4.84 + 0.920*DSRI + 0.528*GMI + 0.404*AQI + 0.892*SGI + 0.115*DEPI - 0.172*SGAI + 4.679*TATA - 0.327*LVGI','screening score'),
}


def analyze(values, *, comparable=False, public_manufacturing=False, ordinary_only=False, nonfinancial=False, monetary_scale=1):
    if comparable is not True or type(public_manufacturing) is not bool or type(ordinary_only) is not bool or type(nonfinancial) is not bool:
        raise ValueError('Confirm annual, comparable, same-currency and same-unit reviewed inputs')
    if type(monetary_scale) is not int or monetary_scale not in (1,1000,1000000):
        raise ValueError('Specify the multiplier for monetary figures; shares and per-share inputs are in units')
    if not isinstance(values,dict) or set(values)-FIELDS:raise ValueError('Unexpected financial input')
    with localcontext() as ctx:
        ctx.prec=50
        v={k:D(numeric(x)) for k,x in values.items() if x not in (None,'')}
        g=v.get
        if 'period_days' in v and not 1<=g('period_days')<=366:raise ValueError('Invalid period days')
        if 'tax_rate' in v and not 0<=g('tax_rate')<=1:raise ValueError('Tax rate must be a fraction')
        for k in ('cost_of_sales','purchases','capex','interest_expense','depreciation','sga','prior_cost_of_sales','prior_depreciation','prior_sga'):
            if k in v and v[k]<0:raise ValueError('Expense and expenditure figures must be positive outflows')
        def add(*args):return sum(args,D(0)) if all(x is not None for x in args) else None
        def sub(a,b):return a-b if a is not None and b is not None else None
        def mul(*args):
            if any(x is None for x in args):return None
            val=D(1)
            for x in args:val*=x
            return val
        def div(a,b):return a/b if a is not None and b is not None and b>0 else None
        def avg(k):return div(add(g(k),g('prior_'+k)),D(2))
        def growth(k):return div(sub(g(k),g('prior_'+k)),g('prior_'+k))
        wc=sub(g('current_assets'),g('current_liabilities'))
        prev_wc=sub(g('prior_current_assets'),g('prior_current_liabilities'))
        r={
            'current_ratio':div(g('current_assets'),g('current_liabilities')),
            'quick_ratio':div(add(g('cash'),g('short_term_investments'),g('receivables')),g('current_liabilities')),
            'cash_ratio':div(add(g('cash'),g('short_term_investments')),g('current_liabilities')),
            'working_capital':wc,'working_capital_turnover':div(g('revenue'),div(add(wc,prev_wc),D(2))),
            'net_margin':div(g('net_income'),g('revenue')),'gross_margin':div(g('gross_profit'),g('revenue')),
            'operating_margin':div(g('operating_profit'),g('revenue')),
            'return_on_average_assets':div(g('net_income'),avg('assets')),'return_on_average_equity':div(g('net_income'),avg('equity')),
            'roic':div(mul(g('ebit'),sub(D(1),g('tax_rate'))),add(avg('debt'),avg('equity'))),
            'asset_turnover':div(g('revenue'),avg('assets')),'inventory_turnover':div(g('cost_of_sales'),avg('inventory')),
            'receivables_turnover':div(g('revenue'),avg('receivables')),'payables_turnover':div(g('purchases'),avg('payables')),
            'debt_to_equity':div(g('debt'),g('equity')),'debt_to_assets':div(g('debt'),g('assets')),
            'liabilities_to_assets':div(g('liabilities'),g('assets')),'equity_ratio':div(g('equity'),g('assets')),
            'interest_coverage':div(g('ebit'),g('interest_expense')),'operating_cash_flow':g('operating_cash_flow'),
            'free_cash_flow':sub(g('operating_cash_flow'),g('capex')),'cash_flow_to_debt':div(g('operating_cash_flow'),g('debt')),
            'cash_flow_to_income':div(g('operating_cash_flow'),g('net_income')),
            'accruals_to_average_assets':div(sub(g('net_income'),g('operating_cash_flow')),avg('assets')),
            'equity_multiplier':div(avg('assets'),avg('equity')),
            'eps':div(mul(g('net_income'),D(monetary_scale)),g('weighted_average_shares')) if ordinary_only else None,
            'book_value_per_share':div(mul(g('equity'),D(monetary_scale)),g('ending_shares')) if ordinary_only else None,
            'dividend_yield':div(g('dividends_per_share'),g('stock_price')),
            'asset_growth':growth('assets'),'revenue_growth':growth('revenue'),'net_income_growth':growth('net_income'),
            'common_size_current_assets':div(g('current_assets'),g('assets')),
            'common_size_liabilities':div(g('liabilities'),g('assets')),'common_size_cogs':div(g('cost_of_sales'),g('revenue')),
        }
        for k,t in [('inventory_days','inventory_turnover'),('receivable_days','receivables_turnover'),('payable_days','payables_turnover')]:
            r[k]=div(g('period_days'),r[t])
        r['cash_conversion_cycle']=sub(add(r['inventory_days'],r['receivable_days']),r['payable_days'])
        r['dupont_roe']=mul(r['net_margin'],r['asset_turnover'],r['equity_multiplier'])
        r['price_to_earnings']=div(g('stock_price'),r['eps'])
        r['price_to_book']=div(g('stock_price'),r['book_value_per_share'])
        r['altman_z_public_manufacturing']=add(mul(D('1.2'),div(wc,g('assets'))),mul(D('1.4'),div(g('retained_earnings'),g('assets'))),
            mul(D('3.3'),div(g('ebit'),g('assets'))),mul(D('0.6'),div(g('market_equity'),g('liabilities'))),div(g('revenue'),g('assets'))) if public_manufacturing else None
        def index(a,b):return div(a,b)
        indices={
            'DSRI':index(div(g('receivables'),g('revenue')),div(g('prior_receivables'),g('prior_revenue'))),
            'GMI':index(div(g('prior_gross_profit'),g('prior_revenue')),r['gross_margin']),
            'AQI':index(sub(D(1),div(add(g('current_assets'),g('net_ppe')),g('assets'))),sub(D(1),div(add(g('prior_current_assets'),g('prior_net_ppe')),g('prior_assets')))),
            'SGI':div(g('revenue'),g('prior_revenue')),
            'DEPI':index(div(g('prior_depreciation'),add(g('prior_depreciation'),g('prior_net_ppe'))),div(g('depreciation'),add(g('depreciation'),g('net_ppe')))),
            'SGAI':index(div(g('sga'),g('revenue')),div(g('prior_sga'),g('prior_revenue'))),
            'TATA':div(sub(g('continuing_income'),g('operating_cash_flow')),g('assets')),
            'LVGI':index(div(add(g('current_liabilities'),g('long_term_debt')),g('assets')),div(add(g('prior_current_liabilities'),g('prior_long_term_debt')),g('prior_assets'))),
        }
        coefficients={'DSRI':'0.920','GMI':'0.528','AQI':'0.404','SGI':'0.892','DEPI':'0.115','SGAI':'-0.172','TATA':'4.679','LVGI':'-0.327'}
        r['beneish_m_score']=add(D('-4.84'),*(mul(D(coefficients[k]),x) for k,x in indices.items())) if nonfinancial else None
        return {'metrics':{k:None if x is None else str(x) for k,x in r.items()},
                'models':{k:{'formula':a,'unit':b,'source':BENEISH if k=='beneish_m_score' else 'Altman 1968 public manufacturing model' if k=='altman_z_public_manufacturing' else CFA} for k,(a,b) in MODELS.items()},
                'beneish_components':{k:str(x) if x is not None else None for k,x in indices.items()} if nonfinancial else {},
                'warning':'Reviewed comparable annual inputs only; no value imputation. Nonpositive denominators unavailable. EPS requires ordinary-income and ordinary-equity inputs. Scores are screening tools, not proof of fraud or insolvency.'}
