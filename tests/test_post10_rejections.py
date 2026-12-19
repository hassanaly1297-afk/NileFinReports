"""Explicit negative cases for evidence provenance and numeric validation."""
import json
from pathlib import Path
import pytest
from nilefinreports import analysis, evidence, local_ai

BASE=Path(__file__).parent
PDF=BASE/'fixtures/synthetic_scan.pdf'

@pytest.mark.parametrize('change,match',[
    ({'ticker':123},'Ticker'),({'currency':'egp'},'currency'),({'unit':'billions'},'Unit'),
    ({'figures':{}},'financial fields'),({'figures':{'assets':{'value':'1'}}},'Each figure'),
])
def test_evidence_metadata_rejected(change,match):
    packet=json.loads((BASE.parent/'examples/reviewed_figures.json').read_text())
    with pytest.raises(ValueError,match=match):evidence.review_packet(PDF,{**packet,**change},trusted=True)

@pytest.mark.parametrize('kind,match',[('missing','absent'),('text','Expected PDF'),('corrupt','Invalid PDF'),('encrypted','Encrypted PDF')])
def test_review_document_rejected(tmp_path,kind,match):
    p=tmp_path/'source.pdf'
    if kind=='text':p.write_bytes(b'not a pdf')
    elif kind=='corrupt':p.write_bytes(b'%PDF-1.7\ninvalid')
    elif kind=='encrypted':
        from pypdf import PdfWriter
        w=PdfWriter();w.add_blank_page(width=100,height=100);w.encrypt('password');w.write(p)
    packet=json.loads((BASE.parent/'examples/reviewed_figures.json').read_text())
    with pytest.raises(ValueError,match=match):evidence.review_packet(p,packet,trusted=True)

@pytest.mark.parametrize('value,match',[('garbage','Invalid number'),('1e101','precision')])
def test_ratio_invalid_value(value,match):
    with pytest.raises(ValueError,match=match):analysis.ratios({'assets':value})

def test_ratio_missing_values_not_zero_filled():
    result=analysis.ratios({'assets':'','revenue':None,'net_income':'5'})
    assert result['net_margin'] is None and result['liabilities_to_assets'] is None

def test_empty_ai_does_not_contact_model():
    def no_call(_):raise AssertionError('Must not call model without candidates')
    assert local_ai.local_triage({'candidates':[]},'model',transport=no_call)['suggestions']==[]
