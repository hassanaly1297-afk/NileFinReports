from decimal import Decimal as D
import pytest
from nilefinreports.financial_models import analyze,MODELS

def test_models_complete_independent_vectors():
    # Two identical balance sheet years; independently computed expected ratios.
    v=dict(assets=1000,liabilities=600,equity=400,current_assets=300,current_liabilities=150,cash=50,short_term_investments=25,receivables=100,inventory=80,payables=60,net_ppe=500,revenue=800,gross_profit=320,cost_of_sales=480,operating_profit=160,ebit=160,pretax_income=130,net_income=100,continuing_income=100,interest_expense=30,operating_cash_flow=120,capex=40,debt=300,long_term_debt=200,depreciation=50,sga=70,retained_earnings=100,market_equity=600,stock_price=6,weighted_average_shares=200,ending_shares=200,dividends_per_share='0.2',tax_rate='0.25',purchases=360)
    v.update({'prior_'+k:x for k,x in list(v.items())})
    v['period_days']=360
    result=analyze(v,comparable=True,public_manufacturing=True,ordinary_only=True,nonfinancial=True)
    r=result['metrics']
    expected=dict(current_ratio=D(2),quick_ratio=D(175)/150,cash_ratio=D('0.5'),working_capital=D(150),working_capital_turnover=D(800)/150,
      net_margin=D('.125'),gross_margin=D('.4'),operating_margin=D('.2'),return_on_average_assets=D('.1'),return_on_average_equity=D('.25'),
      roic=D(120)/700,asset_turnover=D('.8'),inventory_turnover=D(6),receivables_turnover=D(8),payables_turnover=D(6),inventory_days=D(60),receivable_days=D(45),payable_days=D(60),cash_conversion_cycle=D(45),
      debt_to_equity=D('.75'),debt_to_assets=D('.3'),liabilities_to_assets=D('.6'),equity_ratio=D('.4'),interest_coverage=D(160)/30,
      operating_cash_flow=D(120),free_cash_flow=D(80),cash_flow_to_debt=D('.4'),cash_flow_to_income=D('1.2'),accruals_to_average_assets=D('-.02'),
      equity_multiplier=D('2.5'),dupont_roe=D('.25'),eps=D('.5'),price_to_earnings=D(12),book_value_per_share=D(2),price_to_book=D(3),dividend_yield=D('.2')/6,
      asset_growth=D(0),revenue_growth=D(0),net_income_growth=D(0),common_size_current_assets=D('.3'),common_size_liabilities=D('.6'),common_size_cogs=D('.6'),
      altman_z_public_manufacturing=D('2.248'),beneish_m_score=D('-4.84')+D('.920')+D('.528')+D('.404')+D('.892')+D('.115')-D('.172')-D('.327')-D('.09358'))
    assert set(r)==set(MODELS)==set(expected)
    for k,x in expected.items():assert abs(D(r[k])-x)<D('1e-25'),(k,r[k],x)
    assert all(D(x)==1 for k,x in result['beneish_components'].items() if k!='TATA')


def test_model_guardrails_and_scale():
    r=analyze({'net_income':-2,'equity':-1,'assets':0,'revenue':10,'stock_price':4,'weighted_average_shares':100},comparable=True,ordinary_only=True,monetary_scale=1000)['metrics']
    assert D(r['eps'])==-20 and D(r['net_margin'])==D('-.2')
    assert r['price_to_earnings'] is None and r['return_on_average_equity'] is None
    assert r['beneish_m_score'] is None and r['altman_z_public_manufacturing'] is None
    with pytest.raises(ValueError):analyze({'net_income':1})
    with pytest.raises(ValueError):analyze({'cost_of_sales':-1},comparable=True)
    with pytest.raises(ValueError):analyze({'net_income':1},comparable=True,monetary_scale=7)
