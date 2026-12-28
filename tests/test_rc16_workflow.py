"""Regression of the user-reported Windows workflow using synthetic PDFs."""
import csv
import io
import hashlib
from pathlib import Path
from urllib.request import urlopen, Request
from urllib.parse import urlencode
from urllib.error import HTTPError
import pytest
from nilefinreports import pdfwriter as canvas
from openpyxl import load_workbook
from nilefinreports import core, collection, research_ui
from nilefinreports.launcher import WorkspaceServer, workspace_lock


def synthetic(path):
    c=canvas.Canvas(str(path))
    c.drawString(40,750,'Synthetic annual financial statement')
    for i,line in enumerate(('Total assets 1000','Total liabilities 600','Total equity 400','Revenue 500','Net profit 50')):
        c.drawString(40,700-i*30,line)
    c.save()


def test_full_local_report_review_to_excel_restart(tmp_path):
    folder=tmp_path/'تقارير مالية';folder.mkdir()
    pdf=folder/'DEMO 2025 standalone annual.pdf';synthetic(pdf)
    before=pdf.read_bytes();digest=hashlib.sha256(before).hexdigest()
    workspace=tmp_path/'workspace';server=WorkspaceServer(workspace,folder,0)
    base=server.start()
    def get(path):
        with urlopen(base+path,timeout=15) as r:return r.read(),r.url,r.headers
    def post(path,**kwargs):
        from re import search
        html=get('/')[0].decode();csrf=search(r'name="csrf" value="([a-f0-9]+)"',html).group(1)
        with urlopen(Request(base+path,data=urlencode(dict(csrf=csrf,lang='ar',**kwargs)).encode()),timeout=30) as r:
            return r.read().decode(),r.url
    try:
        assert 'dir="rtl"' in get('/catalog?lang=ar')[0].decode()
        post('/company',ticker='DEMO',ar='شركة اختبار',en='Synthetic company')
        response,url=post('/catalog/scan');assert '/catalog?' in url and 'ملفات PDF جديدة' in response and 'New PDFs' not in response and 'new_documents' not in response
        response,url=post('/catalog/scan');assert 'دون تغيير' in response and 'Unchanged' not in response
        page=get('/catalog?q=DEMO&year=2025&lang=ar')[0].decode()
        assert 'autocomplete="off"' in page and '/research/report?' in page and 'year=2025' in page
        assert 'direction' not in get('/catalog/pdf?id='+digest)[2]['Content-Disposition']
        assert get('/catalog/pdf?id='+digest+'&view=inline')[2]['Content-Disposition'].startswith('inline')
        params=dict(id=digest,return_query='q=DEMO&year=2025&page=1')
        report,url=post('/research/identity',**params,ticker='DEMO',year=2025,kind='standalone',frequency='annual',reviewer='Tester',note='Synthetic PDF title checked',confirmed='yes')
        assert 'result=' in url and 'q=DEMO' not in url
        assert 'q=DEMO' in report and 'year=2025' in report and digest in report
        report,url=post('/research/extract',**params,mode='text',pages=10,language='eng',confirmed='yes')
        assert '1000' in report and 'مرشح' in report
        # Candidates cannot enter the panel on their own.
        assert 'لا توجد قيم مالية مراجعة' in get('/research/panel?lang=ar')[0].decode()
        for field,value in [('assets','1000'),('liabilities','600'),('equity','400'),('revenue','500'),('net_income','50')]:
            post('/research/value',**params,field=field,revision=0,value=value,currency='EGP',unit='units',page=1,reviewer='Tester',note='Checked synthetic fixture source',confirmed='yes')
        page=get('/research/panel?lang=en')[0].decode()
        assert '60.00%' in page and '10.00%' in page and 'Unavailable' in page and '<pre>' not in page
        with pytest.raises(HTTPError) as err:post('/research/value',**params,field='assets',revision=0,value='999',currency='EGP',unit='units',page=1,reviewer='Tester',note='Stale',confirmed='yes')
        assert err.value.code==400
        assert '10.00%' in get('/research/panel?companies=DEMO,OTHER&start=2024&end=2025&scope=standalone')[0].decode()
        assert 'No reviewed financial values' in get('/research/panel?companies=OTHER')[0].decode()
        with pytest.raises(HTTPError): get('/research/panel.xlsx?start=2026')
        excel=get('/research/panel.xlsx?companies=DEMO&start=2025&end=2025&scope=standalone')[0]
        w=load_workbook(io.BytesIO(excel));rows=list(w['Panel'].values)
        record=dict(zip(rows[0],rows[1]));assert record['assets']=='1000' and record['net_margin']=='0.1' and record['balance_sheet_difference']=='0'
        assert w['Evidence'].max_row==6;w.close()
        template=load_workbook(io.BytesIO(get('/research/template.xlsx')[0]));assert template.active.freeze_panes=='A2';template.close()
        evidence=list(csv.DictReader(io.StringIO(get('/research/evidence.csv')[0].decode('utf-8-sig'))))
        assert len(evidence)==5 and all(r['document_sha256']==digest for r in evidence)
        post('/ratios',assets='100',liabilities='60',equity='40',current_assets='175',current_liabilities='100')
        assert pdf.read_bytes()==before
    finally:server.stop()
    assert server.server is None
    base=server.start()
    try:
        assert '10.00%' in get('/research/panel?lang=en')[0].decode()
        assert pdf.read_bytes()==before
    finally:server.stop()


def test_port_contention_and_workspace_lock(tmp_path):
    a=WorkspaceServer(tmp_path/'a',port=0);a.start()
    b=WorkspaceServer(tmp_path/'b',port=a.server.server_port)
    try:
        b.start();assert b.server.server_port!=a.server.server_port
        with pytest.raises(ValueError,match='already open'):
            with workspace_lock(tmp_path/'a'): pass
    finally:b.stop();a.stop()
    with workspace_lock(tmp_path/'a'):pass


def test_confirmed_manual_review_and_file_change(tmp_path):
    folder=tmp_path/'pdf';folder.mkdir();p=folder/'TEST 2025 annual standalone.pdf';synthetic(p)
    with core.database(tmp_path/'registry') as c:
        core.add_company(c,'TEST','شركة','Test')
        collection.scan(c,folder);r=collection.local_rows(c)[0];d=r['sha256']
        with pytest.raises(ValueError):research_ui.save_value(c,d,'assets','1','EGP','units',1,'Tester','note',True)
        with pytest.raises(ValueError):research_ui.extract(c,d,folder,'text',False)
        p.write_bytes(b'%PDF-1.7 altered')
        with pytest.raises(ValueError):research_ui.extract(c,d,folder,'text',True)
        assert not research_ui.packets(c)


def test_batch_excel_and_850_cases(tmp_path):
    from nilefinreports import batch
    w=load_workbook(io.BytesIO(batch.workbook()))
    sheet=w.active
    for i in range(85):
        for y in range(2021,2026):
            for scope in ('standalone','consolidated'):
                vals=dict(ticker=f'T{i:02}',year=str(y),statement_type=scope,currency='EGP',unit='thousands',
                          source_note='Synthetic batch test',assets='1000',liabilities='600',equity='400',revenue='500',net_income='50')
                # The blank formatted rows belong to the template; use append.
                sheet.append([vals.get(k,'') for k in batch.FIELDS])
    source=tmp_path/'850.xlsx';w.save(source);w.close()
    with pytest.raises(ValueError):batch.from_file(source)
    rows=batch.from_file(source,True)
    assert len(rows)==850 and all(r['net_margin']=='0.1' and r['balance_sheet_difference']=='0' for r in rows)
    out=tmp_path/'result.xlsx';assert batch.export(rows,out)==850
    wb=load_workbook(out,read_only=True);assert wb.active.max_row==851;wb.close()
    with pytest.raises(FileExistsError):batch.export(rows,out)
    entry={k:'' for k in batch.FIELDS}
    entry.update(ticker='T01',year='2025',statement_type='standalone',currency='EGP',unit='units',source_note='=unsafe',assets='100',liabilities='60',equity='40')
    result=batch.calculate([entry])
    out=tmp_path/'literal.xlsx';batch.export(result,out)
    wb=load_workbook(out);assert wb.active['F2'].data_type=='s';wb.close()
    with pytest.raises(ValueError,match='duplicate'):batch.calculate([entry,entry])
    entry['assets']='=1+1'
    with pytest.raises(ValueError,match='decimal'):batch.calculate([entry])


def test_large_folder_scan_repeat(tmp_path):
    root=tmp_path/'reports';root.mkdir()
    for i in range(500):
        file=root/f'TEST 2025 standalone annual {i}.pdf'
        doc=canvas.Canvas(str(file));doc.drawString(40,750,f'Synthetic document {i}');doc.save()
    with core.database(tmp_path/'reg.sqlite') as c:
        core.add_company(c,'TEST','شركة','Synthetic')
        first=collection.scan(c,root);assert first['counts']['new_documents']==500
        assert collection.scan(c,root)['counts']=={'unchanged':500}
        assert len(collection.local_rows(c))==500
    assert len(list(root.glob('*.pdf')))==500


def test_batch_and_public_search_http(tmp_path,monkeypatch):
    from nilefinreports import batch,network
    from re import search
    monkeypatch.setattr(network,'discover',lambda url, collector=None:[{'url':'https://example.org/report.pdf','label':'Synthetic public link','direct_pdf_hint':True}])
    srv=WorkspaceServer(tmp_path/'ws',port=0)
    base=srv.start()
    try:
        token=search(r'name="csrf" value="([a-f0-9]+)"',urlopen(base+'/').read().decode()).group(1)
        def post(path,data):
            return urlopen(Request(base+path,data=urlencode({'csrf':token,'lang':'en',**data}).encode()),timeout=10)
        row={k:'' for k in batch.FIELDS}
        row.update(ticker='TEST',year='2025',statement_type='standalone',currency='EGP',unit='units',source_note='Synthetic',assets='100',liabilities='60',equity='40')
        buffer=io.StringIO();w=csv.DictWriter(buffer,fieldnames=batch.FIELDS);w.writeheader();w.writerow(row)
        with post('/research/batch',dict(data=buffer.getvalue(),confirmed='yes')) as r:
            html=r.read().decode();assert '60.00%' in html and '/research/batch-result?' in r.url
            excel=urlopen(base+'/research/batch-result.xlsx?'+r.url.split('?',1)[1]).read()
            assert load_workbook(io.BytesIO(excel)).active.max_row==2
        with pytest.raises(HTTPError):post('/research/search',dict(source='https://example.org/',confirmed='no'))
        with post('/research/search',dict(source='https://example.org/',confirmed='yes')) as r:
            assert 'Synthetic public link' in r.read().decode() and 'result=' in r.url
        with post('/research/search-many',dict(sources='https://example.org/\nhttps://example.net/',confirmed='yes')) as r:
            from html.parser import HTMLParser
            class Links(HTMLParser):
                def __init__(self): super().__init__(); self.hrefs=[]
                def handle_starttag(self,tag,attrs):
                    if tag=='a': self.hrefs.append(dict(attrs).get('href'))
            html=r.read().decode();links=Links();links.feed(html)
            # Check the rendered candidate links, not arbitrary URL substrings.
            assert html.count('Synthetic public link')==2
            assert links.hrefs.count('https://example.org/report.pdf')==2
        with pytest.raises(HTTPError):post('/research/search-many',dict(sources='https://example.org/',confirmed='no'))
    finally:srv.stop()
