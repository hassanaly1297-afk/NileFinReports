"""Regression coverage for positions, not hardcoded financial report amounts."""
from pathlib import Path

from nilefinreports.analysis import candidates, extract_pdf, matching_label
from nilefinreports.layout_extraction import chart_candidates, table_row_candidates


def word(text,bbox,vertical=False):
    return {'text':text,'bbox':bbox,'vertical':vertical}


def chart_words():
    # Four title groups, including an unrecognized control. The raw stream
    # deliberately interleaves headings and vertical values.
    items=[]
    for x,label in [(150,'Revenue'),(350,'Gross Profit'),(550,'EBITDA'),(750,'Net Profit')]:
        for n,part in enumerate(label.split()):
            items.append(word(part,[x+30*n,400,x+30*n+27,410]))
    for center,values in [(163,['650','820','26%']),(378,['150','207','38%']),
                          (563,['9,001','9,002','0%']),(778,['90','120','33%'])]:
        for n,amount in enumerate(values):
            x=center+(n-1)*43
            items.append(word(amount,[x-5,150+n*15,x+5,200+n*15],True))
    return list(reversed(items))


def test_geometry_chart_groups_abstain_from_ebitda_and_period_selection():
    rows=chart_candidates(chart_words())
    assert {r['field']:r['number_tokens'] for r in rows}=={
        'revenue':['650','820'],'gross_profit':['150','207'],'net_income':['90','120']}
    assert all(r['status']=='candidate' and r['review_required'] for r in rows)
    assert all(r['layout_evidence']['source']=='rotated_native_chart_labels' for r in rows)
    assert all(len(r['numeric_evidence'])==3 for r in rows)
    assert not any('selected_value' in r for r in rows)


def test_geometry_chart_rejects_fourth_ambiguous_number_and_wrong_percentage_order():
    words=chart_words()
    words.append(word('37',[158,230,167,270],True))
    assert not any(r['field']=='revenue' for r in chart_candidates(words))
    words=chart_words()
    p=next(w for w in words if w['text']=='26%');p['bbox']=[113,80,125,120]
    assert not any(r['field']=='revenue' for r in chart_candidates(words))


def test_geometry_table_strict_fields_and_column_positions():
    words=[word('Total',[30,80,55,90]),word('assets',[59,80,90,90]),
           word('1,233',[160,80,190,90]),word('1,005',[260,80,290,90]),
           word('Net',[30,120,47,130]),word('profit',[51,120,75,130]),
           word('before',[80,120,107,130]),word('tax',[111,120,124,130]),
           word('102',[160,120,180,130])]
    rows=table_row_candidates(words)
    assert len(rows)==1 and rows[0]['field']=='assets'
    assert rows[0]['number_tokens']==['1,233','1,005']
    assert rows[0]['numeric_evidence'][1]['bbox']==[260,80,290,90]


def test_operating_revenues_and_damaged_pre_tax_qualifiers():
    assert matching_label('Operating revenues (8) 2,345 1,987')[0]=='revenue'
    assert matching_label('Revenues 16 12')[0]=='revenue'
    assert matching_label('Operating revenuesXYZ 16 12') is None
    assert matching_label('Net profit for the year before incom tax 4,321 3,012') is None
    assert matching_label('Net profit before deferred income tax 4,321 3,012') is None
    assert matching_label('Net profit before taxes 4,321 3,012') is None
    assert matching_label('Net profit for the year after income tax 4,321 3,012')[0]=='net_income'


def test_ocr_repair_preserves_original_tokens_and_requires_context():
    from nilefinreports.recognition import join_grouped_integers, numeric_words
    def w(t,x,wide):return {'text':t,'bbox':[x,10,x+wide,30],'confidence':90}
    groups=numeric_words([w('12',0,20),w('345',25,30),w('678',60,30),
                          w('9.876',160,50),w('543',215,30)])
    assert [v['token'] for v in join_grouped_integers(groups)]==['12345678','9.876','543']
    repaired=join_grouped_integers(groups,integer_table=True)
    assert [v['token'] for v in repaired]==['12345678','9876543']
    assert repaired[1]['grouped_source_tokens']==['9.876','543']
    assert repaired[1]['ocr_punctuation_repair']=='ambiguous_period_as_thousands_separator'
    assert [v['token'] for v in join_grouped_integers(groups[-2:],integer_table=True)]==['9.876','543']
    split=numeric_words([w('98342',0,50),w('109',55,30),w('142',160,30)])
    assert [v['token'] for v in join_grouped_integers(split)]==['98342109','142']
    fixed=numeric_words([w('7351821.',0,90),w('34.17',200,50)])
    assert fixed[0]['token']=='7351821' and fixed[0]['text']=='7351821.'
    assert fixed[0]['ocr_punctuation_repair']=='trailing_integer_dot'
    assert fixed[1]['token']=='34.17' and 'ocr_punctuation_repair' not in fixed[1]


def test_note_reference_excluded_only_on_explicit_header_and_retained_as_evidence():
    from nilefinreports.recognition import combine_groups
    def w(t,x,y,wide):return {'text':t,'bbox':[x,y,x+wide,y+20],'confidence':90}
    header=[w('Note',100,10,30),w('31/12/2024',170,10,60),w('31/12/2023',270,10,60)]
    units=[w('EGP',170,40,20),w('(000)',195,40,30),w('EGP',270,40,20),w('(000)',295,40,30)]
    revenue=[w('Operating',0,70,50),w('revenues',55,70,40),w('(8)',110,70,12),
             w('12',170,70,20),w('345',194,70,30),w('678',270,70,30)]
    _, rows=combine_groups([header,units,revenue],[],'eng',350,100)
    assert len(rows)==1 and rows[0]['number_tokens']==['12345','678']
    assert rows[0]['note_evidence'][0]['token']=='(8)'
    assert '(8)' in [item['token'] for item in rows[0]['primary_evidence']]
    assert rows[0]['observed_statement_dates']==['31/12/2024','31/12/2023']
    assert rows[0]['review_required'] and rows[0]['status']=='candidate'
    _, rows=combine_groups([revenue],[],'eng',350,100)
    assert '(8)' in rows[0]['number_tokens'] and 'note_evidence' not in rows[0]


def test_real_pdf_stream_order_not_assumed(tmp_path):
    from pypdf import PdfWriter
    from pypdf.generic import DictionaryObject, NameObject, DecodedStreamObject
    writer=PdfWriter();page=writer.add_blank_page(width=900,height=600)
    font=DictionaryObject({NameObject('/Type'):NameObject('/Font'),NameObject('/Subtype'):NameObject('/Type1'),NameObject('/BaseFont'):NameObject('/Helvetica')})
    page[NameObject('/Resources')]=DictionaryObject({NameObject('/Font'):DictionaryObject({NameObject('/F1'):font})})
    commands=['BT /F1 14 Tf 1 0 0 1 45 550 Tm (Group performance USD mn) Tj ET']
    # Separate title operations and arbitrarily permuted rotated labels.
    headings=[(150,'Revenue'),(350,'Gross Profit'),(550,'EBITDA'),(750,'Net Profit')]
    for x,label in headings:
        # Text centered approximately; physical geometry supplies association.
        commands.append(f'BT /F1 12 Tf 1 0 0 1 {x-len(label)*3} 220 Tm ({label}) Tj ET')
    items=[]
    for x,values in [(150,['850','1,100','29%']),(350,['250','300','20%']),
                     (550,['4,900','5,100','4%']),(750,['88','77','-13%'])]:
        for index,val in enumerate(values):
            items.append(f'BT /F1 12 Tf 0 1 -1 0 {x+(index-1)*42} {270+index*20} Tm ({val}) Tj ET')
    commands.extend(reversed(items))
    commands.append('BT /F1 12 Tf 1 0 0 1 380 180 Tm (2023) Tj 1 0 0 1 450 180 Tm (2024) Tj 1 0 0 1 520 180 Tm (% change) Tj ET')
    stream=DecodedStreamObject();stream.set_data('\n'.join(commands).encode('ascii'))
    page[NameObject('/Contents')]=writer._add_object(stream)
    path=tmp_path/'rotated.pdf';writer.write(path)
    result=extract_pdf(path,trusted=True)
    rows=[r for r in result['candidates'] if r.get('layout_evidence',{}).get('source')=='rotated_native_chart_labels']
    assert {r['field']:r['number_tokens'] for r in rows}=={
        'revenue':['850','1,100'],'gross_profit':['250','300'],'net_income':['88','77']}
    assert all(r['page']==1 and len(r['sha256'])==64 for r in rows)
    assert all(r['layout_evidence']['page_currency_unit_literals']==['USD mn'] for r in rows)
