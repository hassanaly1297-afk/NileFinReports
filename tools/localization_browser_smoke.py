"""Chromium localization acceptance across base and result pages, synthetic inputs.

No public search providers or external PDFs contacted: deterministic source and
provider fixtures test the presentation and routing only. Existing dedicated
live-source acceptance is the separate network/accuracy gate.
"""
import argparse
import csv
import hashlib
import io
import json
import tempfile
from pathlib import Path
from urllib.parse import urlsplit
from unittest.mock import patch

from playwright.sync_api import sync_playwright
from nilefinreports import batch, core, discovery, network
from nilefinreports.pdfwriter import Canvas
from nilefinreports.launcher import WorkspaceServer
from openpyxl import load_workbook


def run(out, chromium=None):
    out=Path(out);out.mkdir(parents=True,exist_ok=True)
    evidence={'scope':'Actual Chromium; synthetic input data, simulated network provider display; source installation','pages':[]}
    with tempfile.TemporaryDirectory() as td:
        root=Path(td);pdf=root/'ABC 2025 standalone annual.pdf'
        doc=Canvas(str(pdf));doc.drawString(40,700,'Total assets 1000');doc.drawString(40,670,'Revenue 500');doc.save()
        srv=WorkspaceServer(root/'ws',port=0);base=srv.start()
        candidate={'url':'https://example.com/report.pdf','label':'Synthetic source label','direct_pdf_hint':True,'source_url':'https://example.com/disclosures','provider':'sec','year_hint':2025,'scope_hint':'standalone'}
        try:
            with patch.object(discovery,'search',return_value={'candidates':[candidate],'warning':'Test candidate; no approval','errors':[]}), \
                 patch.object(network,'discover',return_value=[candidate]), \
                 patch.object(network,'discover_many',return_value=[{'source_url':'https://example.com/disclosures','error':'','candidates':[candidate]}]), \
                 sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=chromium,headless=True)
                context=browser.new_context(accept_downloads=True,viewport={'width':1366,'height':900})
                page=context.new_page()
                def visit(path,lang):
                    sep='&' if '?' in path else '?'
                    response=page.goto(base+path+sep+'lang='+lang)
                    assert response.status==200,(path,response.status)
                    assert page.locator('html').get_attribute('lang')==lang
                    assert page.locator('html').get_attribute('dir')==('rtl' if lang=='ar' else 'ltr')
                def capture(name,lang,expected,unexpected=None):
                    assert page.locator('html').get_attribute('lang')==lang
                    assert page.locator('html').get_attribute('dir')==('rtl' if lang=='ar' else 'ltr')
                    assert expected in page.locator('body').inner_text(),name
                    if unexpected:assert unexpected not in page.locator('body').inner_text(),name
                    assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth + 1'),name
                    dest=out/f'{name}-{lang}.png'
                    page.screenshot(path=str(dest),full_page=False)
                    evidence['pages'].append({'name':name,'lang':lang,'url_path':urlsplit(page.url).path,'screenshot':dest.name})
                for lang in ('en','ar'):
                    ar=lang=='ar';labels=[
                        ('home','/home','Add financial reports','إضافة تقارير مالية'),
                        ('catalog','/catalog','Local PDF collection','مجموعة ملفات PDF المحلية'),
                        ('registry','/','Manage registry','إدارة السجل'),
                        ('search','/research/search','Search by company and year','البحث بالشركة والسنة'),
                        ('batch','/research/batch','Import and calculate','استيراد وحساب'),
                        ('panel','/research/panel','Research panel','لوحة البيانات البحثية'),
                        ('models','/research/models','Advanced financial analysis','التحليل المالي المتقدم'),
                        ('history','/history','Review history','سجل المراجعات'),
                        ('ocr','/research/ocr','OCR diagnostics','تشخيص التعرف الضوئي'),
                        ('global','/global','Global financial facts','البيانات المالية العالمية'),
                        ('cells','/cells','Financial cell review','مراجعة الخلايا المالية'),
                    ]
                    for name,path,en,a in labels:
                        visit(path,lang);capture(name,lang,a if ar else en,en if ar else a)
                # End-to-end report added to the managed library, then language
                # switch must retain document ID and all selected catalog filters.
                visit('/home','ar')
                form=page.locator('form[action="/research/upload"]').filter(has=page.locator('input[type=file]:not([webkitdirectory])'))
                form.locator('input[name=files]').set_input_files(str(pdf));form.locator('button:not([type]),button[type=submit]').click()
                page.wait_for_url('**/research/report?**')
                digest=hashlib.sha256(pdf.read_bytes()).hexdigest()
                for lang in ('ar','en'):
                    visit('/research/report?id='+digest+'&q=ABC&year=2025',lang)
                    capture('report',lang,'مساحة التقرير' if lang=='ar' else 'Report workspace')
                visit('/research/report?id='+digest+'&q=ABC&year=2025','ar')
                page.get_by_role('link',name='English',exact=True).click()
                assert digest in page.url and 'q=ABC' in page.url and 'year=2025' in page.url
                assert page.locator('html').get_attribute('dir')=='ltr'
                # Report extraction and identity review use local synthetic file.
                form=page.locator('form[action="/research/identity"]')
                form.locator('input[name=new_ticker]').fill('ABC');form.locator('input[name=new_ar]').fill('شركة تجريبية');form.locator('input[name=new_en]').fill('Synthetic company')
                form.locator('input[name=year]').fill('2025');form.locator('input[name=reviewer]').fill('Tester');form.locator('input[name=note]').fill('synthetic document')
                form.locator('input[name=confirmed]').check();form.get_by_role('button').click();page.wait_for_load_state()
                form=page.locator('form[action="/research/extract"]');form.locator('input[name=confirmed]').check();form.get_by_role('button').click();page.wait_for_load_state()
                assert '1000' in page.locator('body').inner_text()
                for lang in ('en','ar'):
                    visit('/research/report?id='+digest,lang);capture('report-extracted',lang,'استخراج القيم المرشحة' if lang=='ar' else 'Extract candidates')
                # User-created missing cases and explicit advanced models.
                visit('/research/panel','ar')
                form=page.locator('form[action="/research/project"]')
                form.locator('input[name=name]').fill('عينة اختبار')
                form.locator('input[name=companies]').fill('ABC')
                form.locator('input[name=start]').fill('2021')
                form.locator('input[name=end]').fill('2025')
                form.locator('input[name=confirmed]').check()
                form.get_by_role('button').click();page.wait_for_load_state()
                capture('project-result','ar','الحالات المنشأة: 10')
                page.get_by_role('link',name='English',exact=True).click()
                capture('project-result','en','Created cases: 10')
                visit('/research/models','ar')
                form=page.locator('form[action="/research/models"]')
                form.locator('details').nth(0).locator('summary').click()
                for key,val in [('assets','1000'),('revenue','500'),('net_income','50'),('current_assets','200'),('current_liabilities','100')]:
                    form.locator('input[name='+key+']').fill(val)
                form.locator('input[name=confirmed]').check();form.get_by_role('button').click();page.wait_for_load_state()
                capture('models-result','ar','10.0000%')
                page.get_by_role('link',name='English',exact=True).click()
                capture('models-result','en','Net profit margin')
                # Batch results actual user interaction, Arabic export and reimport.
                raw=dict.fromkeys(batch.FIELDS,'')
                raw.update(ticker='ABC',year='2025',statement_type='standalone',currency='EGP',unit='units',source_note='synthetic',assets='1000',revenue='500',net_income='50')
                stream=io.StringIO();writer=csv.DictWriter(stream,fieldnames=batch.FIELDS);writer.writeheader();writer.writerow(raw)
                for lang in ('en','ar'):
                    visit('/research/batch',lang)
                    form=page.locator('form[action="/research/batch"]');form.locator('textarea').fill(stream.getvalue());form.locator('input[name=confirmed]').check();form.get_by_role('button').click();page.wait_for_load_state()
                    capture('batch-results',lang,'هامش صافي الربح' if lang=='ar' else 'Net profit margin')
                    with page.expect_download() as downloaded:page.get_by_role('link',name='تنزيل Excel' if lang=='ar' else 'Download Excel').click()
                    dest=root/f'batch-{lang}.xlsx';downloaded.value.save_as(str(dest))
                    assert batch.from_file(dest,trusted=True)==batch.calculate([raw])
                # Saved source result + both source discovery result pages.
                for lang in ('en','ar'):
                    ar=lang=='ar'
                    visit('/research/saved-sources',lang);capture('saved-sources',lang,'روابط المصادر المحفوظة' if ar else 'Saved source links')
                    visit('/research/search',lang)
                    form=page.locator('form[action="/research/search"]');form.locator('input[name=source]').fill('https://example.com/disclosures');form.locator('input[name=confirmed]').check();form.get_by_role('button').click();page.wait_for_load_state()
                    capture('source-results',lang,'روابط مرشحة' if ar else 'Candidate links')
                    visit('/research/search',lang)
                    form=page.locator('form[action="/research/search-many"]');form.locator('textarea').fill('https://example.com/disclosures');form.locator('input[name=confirmed]').check();form.get_by_role('button').click();page.wait_for_load_state()
                    capture('multi-source-results',lang,'نتائج البحث المباشر' if ar else 'Live discovery results')
                    visit('/research/search',lang)
                    form=page.locator('form[action="/research/provider-search"]');form.locator('input[name=ticker]').fill('ABC');form.locator('input[name=years]').fill('2025');form.locator('input[name=confirmed]').check();form.get_by_role('button').click();page.wait_for_load_state()
                    capture('provider-results',lang,'نتائج البحث' if ar else 'Search results')
                # Error page; preference survives restart in same browser.
                response=page.goto(base+'/research/report?id=invalid&lang=ar');assert response.status==400
                capture('error','ar','خطأ في الطلب')
                response=page.goto(base+'/research/report?id=invalid&lang=en');assert response.status==400
                capture('error','en','Request error')
                visit('/home','ar')
                srv.stop();srv=WorkspaceServer(root/'ws',port=0);base=srv.start()
                page.goto(base+'/home');assert page.locator('html').get_attribute('dir')=='rtl'
                page.set_viewport_size({'width':412,'height':850})
                capture('home-mobile-restart','ar','إضافة تقارير مالية')
                evidence.update(browser=browser.version,passed=True,report_filter_language_switch=True,locale_persisted=True,arabic_excel_roundtrip=True)
                browser.close()
        finally:srv.stop()
    (out/'localization-browser.json').write_text(json.dumps(evidence,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'passed':evidence['passed'],'page_captures':len(evidence['pages']),'scope':evidence['scope']},ensure_ascii=False))


if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--output',required=True);ap.add_argument('--chromium');a=ap.parse_args();run(a.output,a.chromium)
