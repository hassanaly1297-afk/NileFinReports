"""Accounting reconciliation, catalog ambiguity and local transport regressions."""
from decimal import Decimal, localcontext
from io import BytesIO
from types import SimpleNamespace
from email.message import Message
from pathlib import Path

import pytest

from nilefinreports import analysis, collection, dashboard, recognition, xbrl


def test_decimal_reconciliation_is_not_rounded_by_caller():
    with localcontext() as ctx:
        ctx.prec = 6
        result = analysis.ratios(dict(assets='1e80', liabilities='0.01', equity='1e80',
            closing_cash='1e90', opening_cash='0.01', operating_cash_flow='1e90',
            investing_cash_flow=0, financing_cash_flow=0, revenue=3, net_income=1))
        assert Decimal(result['balance_sheet_difference']) == Decimal('-0.01')
        assert Decimal(result['cash_flow_difference']) == Decimal('-0.01')
        assert result['net_margin'] == '0.' + '3' * 28
        assert ctx.prec == 6


@pytest.mark.parametrize('path,text,scope,year,freq', [
    ('الموحدة/٢٠٢٥/ABC.pdf','','consolidated',2025,'annual_candidate'),
    ('المستقلة/٢٠٢٤/ABC الربع الأول.pdf','','standalone',2024,'quarterly'),
    ('2024/ABC المرحلية مجمعة.pdf','','consolidated',2024,'quarterly'),
    ('ABC.pdf','unconsolidated financial statements','unknown',None,'unknown'),
    ('ABC standalone.pdf','Separate financial statements and consolidated financial statements','unknown',None,'unknown'),
    ('٢٠٢٤/ABC 2023.pdf','القوائم المالية المستقلة','standalone',None,'annual_candidate'),
    ('ABC.pdf','CONSOLIDATED FINANCIAL STATEMENTS','consolidated',None,'unknown'),
])
def test_catalog_ambiguity(path, text, scope, year, freq):
    row = collection.classify(Path(path), [], text)
    assert (row['statement_type'], row['year'], row['frequency']) == (scope, year, freq)


@pytest.mark.parametrize('header,value,expected', [
    ('Host','localhost:8765',403), ('Origin','http://localhost:8765',403),
    ('Transfer-Encoding','chunked',400), ('Content-Length','18',400),
    (None,None,400)])
def test_ambiguous_requests_never_write(tmp_path, header, value, expected):
    db = tmp_path/'test.sqlite'
    cls = dashboard.handler_factory(db,'token',8765)
    h = object.__new__(cls)
    h.headers = Message()
    body = b'csrf=token&lang=en&lang=ar'
    for key, val in [('Host','localhost:8765'), ('Origin','http://localhost:8765'),
                     ('Content-Type','application/x-www-form-urlencoded'), ('Content-Length',str(len(body)))]:
        h.headers[key] = val
    if header:
        h.headers[header] = value
    h.path = '/company'
    h.rfile = BytesIO(body)
    h.send = lambda body, status: status
    assert h.do_POST() == expected
    assert not db.exists()


def test_ocr_environment(monkeypatch):
    monkeypatch.setenv('UNRELATED_PRIVATE_SETTING','not-for-ocr')
    def run(args, **kwargs):
        assert 'UNRELATED_PRIVATE_SETTING' not in kwargs['env']
        assert not kwargs.get('shell')
        return SimpleNamespace(returncode=1, stdout=b'')
    monkeypatch.setattr(recognition.subprocess,'run',run)
    with pytest.raises(ValueError,match='TSV failed'):
        recognition.read_tsv('tesseract','scan.png','eng')


@pytest.mark.parametrize('data',[b'<broken',b'<!DOCTYPE x><x/>',b'<x/>'])
def test_invalid_structured_input(tmp_path,data):
    source=tmp_path/'input.xml'
    source.write_bytes(data)
    with pytest.raises(ValueError,match='Unsafe or invalid|Expected XBRL'):
        list(xbrl.read_instance(source,entity_id='ABC',name='Example',source='https://example.org',accession='example'))
