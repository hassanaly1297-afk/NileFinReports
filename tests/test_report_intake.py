"""Regression tests for the real local browser endpoints, with synthetic fixture PDFs."""
import io
import hashlib
import re
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from urllib.parse import urlencode
from nilefinreports import pdfwriter as canvas
from openpyxl import load_workbook
from nilefinreports import core, collection, report_library, batch
from nilefinreports.launcher import WorkspaceServer
import pytest

def fixture():
    out=io.BytesIO()
    doc=canvas.Canvas(out)
    doc.drawString(40,750,'Synthetic annual financial statements 2025')
    doc.drawString(40,700,'Revenue 500')
    doc.drawString(40,680,'Net profit 50')
    doc.save()
    return out.getvalue()

def multipart(token, files, extra=None):
    boundary='nfr-test-boundary'
    body=bytearray()
    for name,value in dict(csrf=token,lang='en',**(extra or {})).items():
        body.extend(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode())
    for filename,data in files:
        body.extend(f'--{boundary}\r\nContent-Disposition: form-data; name="files"; filename="{filename}"\r\nContent-Type: application/octet-stream\r\n\r\n'.encode())
        body.extend(data+b'\r\n')
    body.extend(f'--{boundary}--\r\n'.encode())
    return bytes(body),{'Content-Type':'multipart/form-data; boundary='+boundary}

def test_managed_import_dedup_and_restart(tmp_path):
    svc=WorkspaceServer(tmp_path/'ws',port=0)
    base=svc.start()
    def upload(token,files,endpoint='/research/upload',extra=None):
        data,headers=multipart(token,files,extra)
        return urlopen(Request(base+endpoint,data=data,headers=headers),timeout=15)
    try:
        home=urlopen(base+'/home').read().decode()
        token=re.search(r'name="csrf" value="([a-f0-9]+)"',home).group(1)
        raw=fixture()
        with pytest.raises(HTTPError) as e:upload('wrong',[('test.pdf',raw)])
        assert e.value.code==403
        with pytest.raises(HTTPError):upload(token,[('invalid.pdf',b'not a pdf')])
        with upload(token,[('Company (TEST) 2025 annual standalone.pdf',raw)]) as resp:
            page=resp.read().decode(); url=resp.url
        assert 'new_ticker' in page and 'value="TEST"' in page
        assert 'result=' in url and 'id=' not in url
        digest=hashlib.sha256(raw).hexdigest()
        assert digest in page
        with upload(token,[('copy.pdf',raw)]):pass
        with urlopen(base+'/catalog/pdf?id='+digest+'&view=inline') as resp:
            assert resp.read()==raw and resp.headers['Content-Disposition'].startswith('inline')
        data=dict(csrf=token,lang='en',id=digest,ticker='',new_ticker='TEST',new_ar='شركة اختبار',
            new_en='Synthetic Test',year='2025',kind='standalone',frequency='annual',reviewer='Tester',
            note='Synthetic original checked',confirmed='yes')
        with urlopen(Request(base+'/research/identity',data=urlencode(data).encode())) as r:
            assert 'reviewed' in r.read().decode()
        with core.database(tmp_path/'ws'/'reports.sqlite') as con:
            assert con.execute('SELECT count(*) FROM local_documents').fetchone()[0]==1
            assert con.execute('SELECT count(*) FROM report_intake').fetchone()[0]==2
        workbook=load_workbook(io.BytesIO(batch.workbook()))
        entry=dict(ticker='TEST',year='2025',statement_type='standalone',currency='EGP',
                   unit='units',source_note='Synthetic',revenue='500',net_income='50')
        workbook.active.append([entry.get(k,'') for k in batch.FIELDS])
        out=io.BytesIO();workbook.save(out);workbook.close()
        with upload(token,[('batch.xlsx',out.getvalue())],'/research/batch-upload',{'confirmed':'yes'}) as resp:
            assert '10.00%' in resp.read().decode()
    finally:svc.stop()
    base=svc.start()
    try:
        assert urlopen(base+'/catalog/pdf?id='+digest).read()==raw
        assert 'dir="rtl"' in urlopen(base+'/home?lang=ar').read().decode()
    finally:svc.stop()

def test_download_rejects_private_destination(tmp_path):
    svc=WorkspaceServer(tmp_path/'ws',port=0);base=svc.start()
    try:
        token=re.search(r'name="csrf" value="([a-f0-9]+)"',urlopen(base+'/home').read().decode()).group(1)
        data=urlencode(dict(csrf=token,source='http://127.0.0.1/private.pdf',confirmed='yes')).encode()
        with pytest.raises(HTTPError) as e:urlopen(Request(base+'/research/download',data=data))
        assert e.value.code==400
    finally:svc.stop()

def test_authorized_folder_from_home_persists(tmp_path):
    folder=tmp_path/'تقارير مالية';folder.mkdir()
    pdf=folder/'TEST 2025 annual standalone.pdf';pdf.write_bytes(fixture())
    before=pdf.read_bytes()
    svc=WorkspaceServer(tmp_path/'ws',port=0);base=svc.start()
    try:
        token=re.search(r'name="csrf" value="([a-f0-9]+)"',urlopen(base+'/home').read().decode()).group(1)
        data=dict(csrf=token,folder=str(folder),confirmed='yes')
        with urlopen(Request(base+'/research/folder',data=urlencode(data).encode())) as resp:
            assert 'New PDFs' in resp.read().decode()
    finally:svc.stop()
    base=svc.start()
    try:
        import hashlib
        assert urlopen(base+'/catalog/pdf?id='+hashlib.sha256(before).hexdigest()).read()==before
        assert pdf.read_bytes()==before
    finally:svc.stop()

def test_folder_partial_success_and_duplicate_alias(tmp_path):
    svc=WorkspaceServer(tmp_path/'ws',port=0);base=svc.start()
    try:
        home=urlopen(base+'/home').read().decode()
        assert 'webkitdirectory' in home
        token=re.search(r'name="csrf" value="([a-f0-9]+)"',home).group(1)
        raw=fixture()
        data,headers=multipart(token,[('Reports/2025/Company annual standalone.pdf',raw),
            ('Reports/other.pdf',raw),('Reports/broken.pdf',b'not pdf'),
            ('../escape.pdf',raw)],{'folder_picker':'yes','recursive':'yes'})
        with urlopen(Request(base+'/research/upload',data=data,headers=headers)) as response:
            body=response.read().decode()
            assert 'Imported: 1' in body and 'Already indexed: 1' in body and 'Failed: 2' in body
        with core.database(tmp_path/'ws'/'reports.sqlite') as con:
            assert con.execute('SELECT count(*) FROM local_locations').fetchone()[0]==1
            assert con.execute('SELECT year FROM local_documents').fetchone()[0]==2025
            assert con.execute('SELECT count(*) FROM report_intake').fetchone()[0]==2
        assert len(list((tmp_path/'ws'/'imported-reports').rglob('*.pdf')))==1
        data,headers=multipart(token,[('Reports/2025/extra.pdf',raw)],{'folder_picker':'yes'})
        with urlopen(Request(base+'/research/upload',data=data,headers=headers)) as response:
            assert 'Skipped: 1' in response.read().decode()
    finally:svc.stop()

def test_saved_sources_search(tmp_path):
    db=tmp_path/'registry.sqlite'
    with core.database(db) as con:
        core.add_company(con,'TEST','شركة اختبار','Test Company')
        core.add_report(con,'TEST','2025','standalone','https://example.com/a.pdf','test')
        core.add_report(con,'TEST','2024','consolidated','https://example.com/b.pdf','test')
        assert len(report_library.registered_sources(con,'شركة', '2025','standalone'))==1
        assert not report_library.registered_sources(con,'TEST','2025','consolidated')
        assert not report_library.registered_sources(con,'other')

def test_launcher_ready_opens_home(tmp_path,monkeypatch):
    from nilefinreports import launcher
    calls=[]
    monkeypatch.setattr(launcher.webbrowser,'open',lambda url:calls.append(url) or True)
    service=launcher.WorkspaceServer(tmp_path/'workspace',port=0)
    try:
        address,opened=launcher.open_workspace(service)
        assert opened and calls==[address] and address.endswith('/home')
        assert service.server is not None
    finally:service.stop()

def test_sequential_upload_json_and_full_native_range(tmp_path):
    import json
    from nilefinreports import research_ui
    raw=io.BytesIO()
    pdf=canvas.Canvas(raw)
    for page in range(1,32):
        pdf.drawString(40,700,'Revenue 12345' if page==31 else 'Synthetic fixture')
        pdf.showPage()
    pdf.save()
    svc=WorkspaceServer(tmp_path/'ws',port=0)
    base=svc.start()
    try:
        home=urlopen(base+'/home').read().decode()
        token=re.search(r'name="csrf" value="([a-f0-9]+)"',home).group(1)
        assert 'intake.js' in home
        assert 'fetch' in urlopen(base+'/research/intake.js').read().decode()
        for i in range(32):
            data,headers=multipart(token,[(f'Reports/{i}.pdf',raw.getvalue())],{'response':'json','folder_picker':'yes','recursive':'yes'})
            with urlopen(Request(base+'/research/upload',data=data,headers=headers)) as resp:
                outcome=json.load(resp)[0]
                assert outcome[1]==('imported' if i==0 else 'duplicate')
        digest=outcome[2]
        with core.database(tmp_path/'ws'/'reports.sqlite') as con:
            assert con.execute('SELECT count(*) FROM report_intake').fetchone()[0]==32
            root=tmp_path/'ws'/'imported-reports'
            assert research_ui.extract(con,digest,root,'text',True)==1
            entry=con.execute('SELECT * FROM report_extractions').fetchone()
            assert entry['processed']==31 and json.loads(entry['candidates'])[0]['page']==31
            assert research_ui.extract(con,digest,root,'text',True,max_pages=2,start_page=30)==1
            entry=con.execute('SELECT * FROM report_extractions').fetchone()
            assert entry['start_page']==30 and entry['processed']==2
    finally:svc.stop()
