from nilefinreports.analysis import candidates

def test_year_labelled_metric_alternatives_remain_unapproved():
    rows=candidates(['Revenue\n2023: 15,536\n2024: 24,303\n% change: 56%\nGross Profit\n2023: 3,610\n2024: 7,390'])
    assert [(r['field'],r['number_tokens']) for r in rows]==[('revenue',['15,536','24,303']),('gross_profit',['3,610','7,390'])]
    assert all(r['status']=='candidate' and 'period_hint' in r for r in rows)

def test_single_or_interrupted_period_is_not_guessed():
    assert candidates(['Revenue\n2024: 123\nother data\n2023: 100'])==[]
    assert candidates(['Revenue\n2024: 123\n2024: 500'])==[]
