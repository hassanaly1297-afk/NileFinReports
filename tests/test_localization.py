"""Bilingual HTTP routes and Excel aliases, without mutating original evidence."""
import ast
import csv
import io
import re
from http.cookiejar import CookieJar
from pathlib import Path
from urllib.request import build_opener, HTTPCookieProcessor, Request, ProxyHandler
from urllib.parse import urlencode
from urllib.error import HTTPError

import pytest

from nilefinreports import batch, core, discovery, i18n, panel
from nilefinreports.launcher import WorkspaceServer
from nilefinreports.locale_catalog import MESSAGES


def test_catalog_literal_keys_and_financial_labels_complete():
    """Fail when a renderer uses a new untranslated literal key."""
    base=Path(i18n.__file__).parent
    for name in ('dashboard','research_ui','report_library','catalog_view','batch','panel'):
        tree=ast.parse((base/(name+'.py')).read_text(encoding='utf-8'))
        for node in ast.walk(tree):
            if not isinstance(node,ast.Call) or not isinstance(node.func,ast.Name):continue
            if node.func.id=='tr' and len(node.args)==1:argument=node.args[0]
            elif node.func.id=='translate' and len(node.args)==2:argument=node.args[1]
            else:continue
            if isinstance(argument,ast.Constant) and isinstance(argument.value,str):
                assert argument.value in MESSAGES,(name,node.lineno,argument.value)
                assert MESSAGES[argument.value].strip()
    for key in batch.FIELDS+batch.RESULT+panel.RATIOS:
        assert i18n.label('ar',key)!=key
    assert len(batch.arabic_headers())==len(batch.FIELDS)


def test_locale_routes_cookie_and_failure(tmp_path):
    jar=CookieJar()
    opener=build_opener(HTTPCookieProcessor(jar),ProxyHandler({}))
    service=WorkspaceServer(tmp_path/'ws',port=0)
    base=service.start()
    paths={
        '/home':('Add financial reports','إضافة تقارير مالية'),
        '/':('Manage registry','إدارة السجل'),
        '/catalog':('Local PDF collection','مجموعة ملفات PDF المحلية'),
        '/research/batch':('Import and calculate','استيراد وحساب'),
        '/research/search':('Search by company and year','البحث بالشركة والسنة'),
        '/research/panel':('No reviewed financial values yet.','لا توجد قيم مالية مراجعة بعد'),
        '/research/ocr':('OCR diagnostics','تشخيص التعرف الضوئي'),
        '/history':('Review history','سجل المراجعات'),
        '/global':('Global financial facts','البيانات المالية العالمية'),
        '/cells':('Financial cell review','مراجعة الخلايا المالية'),
    }
    def get(path):
        with opener.open(base+path,timeout=8) as response:return response.read().decode()
    try:
        for route,(en,ar) in paths.items():
            for lang,expected,other in [('en',en,ar),('ar',ar,en)]:
                response=get(route+'?lang='+lang)
                assert f'<html lang="{lang}" dir="{"rtl" if lang=="ar" else "ltr"}"' in response,route
                assert expected in response,route
                assert other not in response,route
        # Explicit Arabic locale survives subsequent navigation without lang;
        # error output has the same direction and never leaks raw exceptions.
        assert 'dir="rtl"' in get('/home')
        with pytest.raises(HTTPError) as err:get('/research/report?id=bad&lang=ar')
        failure=err.value.read().decode()
        assert 'خطأ في الطلب' in failure and 'dir="rtl"' in failure and 'Invalid' not in failure
        report=get('/research/panel?companies=ABC&start=2021&end=2025&scope=standalone&lang=ar')
        assert re.search(r'href="/research/panel\?[^"]*companies=ABC[^"]*lang=en"',report)
    finally:service.stop()
    service=WorkspaceServer(tmp_path/'ws',port=0)
    base=service.start()
    try:
        assert 'dir="rtl"' in get('/home')
        assert 'dir="ltr"' in get('/home?lang=en')
        assert 'dir="ltr"' in get('/research/search')
    finally:service.stop()


def test_arabic_sheet_and_paste_roundtrip_no_trust_of_cached_results(tmp_path):
    from openpyxl import load_workbook
    raw=dict.fromkeys(batch.FIELDS,'')
    raw.update(ticker='XYZ',year='2025',statement_type='standalone',currency='EGP',unit='millions',source_note='=1+1',assets='1000',revenue='500',net_income='50')
    expected=batch.calculate([raw])
    dest=tmp_path/'ar.xlsx';dest.write_bytes(batch.workbook(expected,lang='ar'))
    wb=load_workbook(dest)
    assert wb.sheetnames==['النسب المالية','دليل المصنف','البيانات المالية','البيانات الناقصة']
    assert all(sheet.sheet_view.rightToLeft for sheet in wb.worksheets)
    ws=wb['البيانات المالية']
    header={cell.value:cell.column for cell in ws[1]}
    assert ws.cell(2,header['نوع القوائم']).value=='مستقلة'
    assert ws.cell(2,header['الوحدة']).value=='ملايين'
    assert ws.cell(2,header['ملاحظة المصدر']).data_type=='s'
    # Corrupt an output value deliberately. Only reviewed raw values are used on reimport.
    wb['النسب المالية'].cell(2,batch.RESULT.index('net_margin')+1,999)
    wb.save(dest);wb.close()
    assert batch.from_file(dest,trusted=True)==expected
    stream=io.StringIO();writer=csv.writer(stream,delimiter='\t');writer.writerow([i18n.label('ar',k) for k in batch.FIELDS])
    writer.writerow([i18n.label('ar',raw[k]) if k in ('unit','statement_type') else raw[k] for k in batch.FIELDS])
    assert batch.from_text(stream.getvalue())==expected
    # Browser-agnostic English CSV schema remains exactly unchanged.
    stream=io.StringIO();writer=csv.DictWriter(stream,fieldnames=batch.FIELDS);writer.writeheader();writer.writerow(raw)
    assert batch.from_text(stream.getvalue())==expected


def test_provider_route_requires_confirmation_and_localizes_failure(tmp_path,monkeypatch):
    called=[]
    def search(company,**kwargs):
        called.append((company,kwargs))
        return {'candidates':[{'url':'https://example.com/report.pdf','label':'Original source label','direct_pdf_hint':True,'provider':'sec','scope_hint':'consolidated','year_hint':2025}],
                'errors':[{'provider':'sec','message':'Configure NILEFIN_SEC_CONTACT with a contact email for SEC fair access'}],'warning':'Candidate links only'}
    monkeypatch.setattr(discovery,'search',search)
    opener=build_opener(ProxyHandler({}))
    srv=WorkspaceServer(tmp_path/'ws',port=0);base=srv.start()
    try:
        with opener.open(base+'/research/search?lang=ar') as r: html=r.read().decode()
        token=re.search(r'name="csrf" value="([0-9a-f]+)"',html).group(1)
        data=dict(csrf=token,lang='ar',company='XYZ',ticker='XYZ',country='US',years='2025،2024',scope='consolidated',provider='sec')
        with pytest.raises(HTTPError) as err:opener.open(Request(base+'/research/provider-search',data=urlencode(data).encode()))
        assert err.value.code==400 and not called
        data['confirmed']='yes'
        with opener.open(Request(base+'/research/provider-search',data=urlencode(data).encode())) as r:body=r.read().decode()
        assert called[0][1]['years']==('2025','2024') and called[0][1]['language']=='ar'
        assert 'Original source label' in body and 'مجمعة' in body and 'تنزيل إن كان PDF' in body
        assert 'اضبط NILEFIN_SEC_CONTACT' in body and 'Configure NILEFIN_SEC_CONTACT' not in body
        assert 'name="confirmed"' in body
    finally:srv.stop()


def test_project_and_advanced_models_routes(tmp_path):
    """Actual local server transactions, explicit confirmation, both locale displays."""
    from nilefinreports import financial_models
    for key in financial_models.FIELDS | financial_models.MODELS.keys():
        assert i18n.label('ar',key)!=key,key
    opener=build_opener(ProxyHandler({}))
    srv=WorkspaceServer(tmp_path/'ws',port=0);base=srv.start()
    def get(path):
        with opener.open(base+path) as r:return r.read().decode(),r.url
    def post(path,**payload):
        with opener.open(Request(base+path,data=urlencode(dict(csrf=token,lang='ar',**payload)).encode())) as r:return r.read().decode(),r.url
    try:
        content,_=get('/research/panel?lang=ar')
        assert 'إنشاء مشروع بحثي' in content
        token=re.search(r'name="csrf" value="([0-9a-f]+)"',content).group(1)
        post('/company',ticker='ABC',ar='شركة اختبار',en='Sample')
        data=dict(name='عينة',companies='ABC',start='2021',end='2025',scope='both')
        with pytest.raises(HTTPError):post('/research/project',**data)
        data['confirmed']='yes'
        html,url=post('/research/project',**data)
        assert 'الحالات المنشأة: 10' in html and '/research/project-result?' in url
        html,url=post('/research/project',**data)
        assert 'الحالات الموجودة المحفوظة: 10' in html
        html,_=get('/research/models?lang=ar')
        assert 'التحليل المالي المتقدم' in html and 'الفترة السابقة' in html
        with pytest.raises(HTTPError):post('/research/models',monetary_scale=1,assets=100)
        html,url=post('/research/models',confirmed='yes',monetary_scale=1,assets=1000,prior_assets=800,revenue=500,net_income=50,current_assets=200,current_liabilities=100)
        assert '/research/models-result?' in url and '10.0000%' in html and '2.0000' in html
        assert 'هامش صافي الربح' in html and 'Net profit margin' not in html
        # Switch language on the result, preserving the opaque result key.
        switch=re.search(r'href="(/research/models-result\?[^"]+lang=en)"',html).group(1).replace('&amp;','&')
        html,_=get(switch);assert 'Net profit margin' in html and '10.0000%' in html
    finally:srv.stop()
