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
