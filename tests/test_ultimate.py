from nilefinreports.analysis import candidates
from nilefinreports.recognition import row_field,parse_tsv
import pytest

@pytest.mark.parametrize('label',['Total equity of parent company','TOTAL LIABILITIES AND EQUITY','Total assets non-current','إجمالي الإلتزامات الغير متداولة','مجموع حقوق الملكية للشركة القابضة','مجموع حقوق الملكية والالتزامات'])
def test_do_not_conflate_balance_totals(label):
    assert row_field(label+' 123') is None
    assert not candidates([label+' 123'])

@pytest.mark.parametrize('label,field',[('إجمالى الأصول','assets'),('مجموع حقوق الملكية','equity'),('مجموع الالتزامات','liabilities'),('مجموع الأصول المتداولة','current_assets'),('Total equity','equity')])
def test_exact_total_alias(label,field):
    assert row_field(label+' 123')==field
    assert candidates([label+' 123'])[0]['field']==field

def test_tsv_literal_quote_does_not_swallow_rows():
    t='level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n'
    t+='5\t1\t1\t1\t1\t1\t0\t0\t5\t10\t90\t"\n5\t1\t1\t1\t2\t1\t0\t20\t5\t10\t90\t123\n'
    assert [x[0]['text'] for x in parse_tsv(t.encode())]==['"','123']


def test_alternate_cannot_reclassify_subtotal():
    from nilefinreports.recognition import combine_groups
    def words(tokens):
        return [{'text':t,'bbox':[i*10,0,i*10+9,10],'confidence':95.0} for i,t in enumerate(tokens)]
    primary=[words(['مجموع','الأصول','الغير','متداولة','123'])]
    alternate=[words(['مجموع','الأصول','123'])]
    assert not combine_groups(primary,alternate,'ara',100,100)[1]

@pytest.mark.parametrize('limits,ceiling,expected',[
    ((100,200),600,100), ((-1,200),600,200), ((-1,-1),600,600), ((400,400),0,0)
])
def test_cap_resource_never_raises_inherited_limits(monkeypatch,limits,ceiling,expected):
    import sys
    import types
    from nilefinreports.process_guard import cap_resource
    applied=[]
    monkeypatch.setitem(sys.modules,'resource',types.SimpleNamespace(
        RLIM_INFINITY=-1,getrlimit=lambda kind:limits,
        setrlimit=lambda kind,value:applied.append((kind,value))))
    assert cap_resource(7,ceiling)==expected
    assert applied==[(7,(expected,expected))]


def test_ocr_numeric_disagreement_remains_review_candidate():
    from nilefinreports.recognition import combine_groups
    def words(tokens):
        return [{'text':t,'bbox':[i*20,0,i*20+18,10],'confidence':95.0} for i,t in enumerate(tokens)]
    primary=[words(['مجموع','حقوق','الملكية','500'])]
    alternate=[words(['مجموع','حقوق','الملكية','5000'])]
    _, rows=combine_groups(primary,alternate,'ara',100,100)
    assert len(rows)==1
    row=rows[0]
    assert row['agreement'] is False and row['review_required'] is True
    assert row['status']=='candidate' and row['number_tokens']==['5000']
    assert row['primary_evidence'][0]['value']=='500'
    assert row['alternate_evidence'][0]['value']=='5000'

def test_mac_rejected_limit_reported_without_relaxing_other_caps(monkeypatch):
    import sys
    import types
    import os
    from nilefinreports.process_guard import ocr_resource_limits
    applied=[]
    def setrlimit(kind,values):
        if kind==3: raise ValueError('current limit exceeds maximum limit')
        applied.append((kind,values))
    fake=types.SimpleNamespace(RLIM_INFINITY=-1,RLIMIT_CORE=1,RLIMIT_FSIZE=2,
        RLIMIT_AS=3,RLIMIT_CPU=4,getrlimit=lambda kind:(-1,-1),setrlimit=setrlimit)
    monkeypatch.setitem(sys.modules,'resource',fake)
    monkeypatch.setattr(sys,'platform','darwin')
    monkeypatch.setattr(os,'name','posix')
    limits=ocr_resource_limits()
    assert limits['status']=='partial' and limits['unavailable']==['address_space']
    assert limits['applied']=={'core':0,'file_size':64*1024**2,'cpu_seconds':600}
    assert len(applied)==3


def test_linux_rejected_limit_fails_closed(monkeypatch):
    import sys
    import types
    import os
    from nilefinreports.process_guard import ocr_resource_limits
    def refuse(*args): raise ValueError('refused')
    fake=types.SimpleNamespace(RLIM_INFINITY=-1,RLIMIT_CORE=1,RLIMIT_FSIZE=2,
        RLIMIT_AS=3,RLIMIT_CPU=4,getrlimit=lambda kind:(-1,-1),setrlimit=refuse)
    monkeypatch.setitem(sys.modules,'resource',fake)
    monkeypatch.setattr(sys,'platform','linux')
    monkeypatch.setattr(os,'name','posix')
    with pytest.raises(ValueError,match='refused'): ocr_resource_limits()
