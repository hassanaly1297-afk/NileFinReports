"""Optional real Chromium end-to-end smoke; requires playwright + Chromium.
Uses a temporary local registry and the public numeric sample only.
"""
import argparse, csv, io, json, os, sys, tempfile, threading
from reportlab.pdfgen import canvas
from pathlib import Path
from http.server import ThreadingHTTPServer
from nilefinreports import globaldb, core
from nilefinreports.dashboard import handler_factory
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]
p=argparse.ArgumentParser();p.add_argument('--output',type=Path,required=True);p.add_argument('--chromium',default=None);a=p.parse_args();a.output.mkdir(parents=True,exist_ok=True)
with tempfile.TemporaryDirectory() as t:
    t=Path(t);db=t/'local.sqlite';gdb=t/'global.sqlite'
    with globaldb.database(gdb) as c:
        for name in ('global_seed_dated.csv','rc6_verified_additions.csv','completion_additions.csv'):
            globaldb.ingest(c,globaldb.csv_rows(ROOT/'examples'/name))
    reports=t/'reports';reports.mkdir()
    pdf=reports/'DEMO 2025 standalone annual.pdf';doc=canvas.Canvas(str(pdf))
    doc.drawString(40,750,'Total assets 1000');doc.drawString(40,710,'Total liabilities 600');doc.drawString(40,680,'Total equity 400');doc.save()
    with core.database(db) as c: pass
    server=ThreadingHTTPServer(('127.0.0.1',0),handler_factory(db,'browser-test',0,gdb,local_root=reports));port=server.server_port
    server.RequestHandlerClass=handler_factory(db,'browser-test',port,gdb,local_root=reports)
    th=threading.Thread(target=server.serve_forever,daemon=True);th.start();base=f'http://127.0.0.1:{port}'
    try:
        with sync_playwright() as pw:
            kw={'headless':True}
            if a.chromium: kw['executable_path']=a.chromium
            browser=pw.chromium.launch(**kw)
            page=browser.new_page(viewport={'width':1440,'height':1000},accept_downloads=True)
            # Actual user-facing forms: create, link, review, and export.
            page.goto(base);page.locator('form[action="/company"] input[name="ticker"]').fill('DEMO')
            page.locator('form[action="/company"] input[name="ar"]').fill('شركة تجريبية')
            page.locator('form[action="/company"] input[name="en"]').fill('Synthetic Demo')
            page.get_by_role('button',name='Save company').click();page.wait_for_load_state()
            page.get_by_text('Add candidate report',exact=True).click()
            f=page.locator('form[action="/report"]');f.locator('select[name="ticker"]').select_option('DEMO');f.locator('input[name="url"]').fill('https://example.org/demo.pdf');f.locator('input[name="source"]').fill('Synthetic browser test');f.get_by_role('button').click();page.wait_for_load_state()
            page.get_by_text('Manual review / المراجعة اليدوية',exact=True).click();f=page.locator('form[action="/review"]');f.locator('select[name="ticker"]').select_option('DEMO');f.locator('input[name="url"]').fill('https://example.org/demo.pdf');f.locator('input[name="note"]').fill('Synthetic workflow test, not a real report');f.get_by_role('button').click();page.wait_for_load_state()
            with core.database(db) as c: assert c.execute("SELECT status FROM reports WHERE ticker='DEMO'").fetchone()[0]=='reviewed'
            page.goto(base+'/catalog?lang=en');page.get_by_role('button',name='Scan selected folder').click()
            page.wait_for_load_state();assert 'result=' in page.url
            page.get_by_role('link',name='Review & extract').click()
            page.wait_for_load_state()
            f=page.locator('form[action="/research/identity"]')
            f.locator('select[name="ticker"]').select_option('DEMO');f.locator('input[name="year"]').fill('2025')
            f.locator('select[name="kind"]').select_option('standalone');f.locator('select[name="frequency"]').select_option('annual')
            f.locator('input[name="reviewer"]').fill('Synthetic tester');f.locator('input[name="note"]').fill('Synthetic known fixture')
            f.locator('input[name="confirmed"]').check();f.get_by_role('button').click();page.wait_for_load_state()
            f=page.locator('form[action="/research/extract"]');f.locator('select[name="mode"]').select_option('text')
            f.locator('input[name="confirmed"]').check();f.get_by_role('button').click();page.wait_for_load_state()
            assert '1000' in page.locator('tbody').first.inner_text()
            f=page.locator('form[action="/research/value"]').filter(has=page.locator('input[name="field"][value="assets"]'))
            f.locator('xpath=..').locator('summary').click()
            f.locator('input[name="value"]').fill('1000');f.locator('input[name="currency"]').fill('EGP');f.locator('input[name="page"]').fill('1')
            f.locator('input[name="reviewer"]').fill('Synthetic tester');f.locator('input[name="note"]').fill('Synthetic source value')
            f.locator('input[name="confirmed"]').check();f.get_by_role('button').click();page.wait_for_load_state()
            page.screenshot(path=str(a.output/'report-review-en.png'),full_page=True)
            page.goto(base+'/research/panel?lang=ar');assert page.locator('html').get_attribute('dir')=='rtl'
            page.screenshot(path=str(a.output/'research-panel-ar.png'),full_page=True)
            with page.expect_download() as result:page.get_by_role('link',name='تنزيل ملف Excel').click()
            assert result.value.suggested_filename=='research-panel.xlsx'
            page.goto(base+'/global?lang=en');page.locator('input[name="entity"]').fill('AAPL');page.locator('input[name="concept"]').fill('revenue');page.get_by_role('button',name='Search').click();page.wait_for_load_state()
            assert page.locator('tbody tr').count()>=5
            page.screenshot(path=str(a.output/'global-en.png'),full_page=True)
            with page.expect_download() as d: page.get_by_role('link',name='Download filtered CSV').click()
            download=d.value; rows=list(csv.DictReader(io.StringIO(Path(download.path()).read_text(encoding='utf-8-sig'))));assert rows and all(r['ticker']=='AAPL' and r['concept']=='revenue' for r in rows)
            page.goto(base+'/global?lang=ar&entity=AAPL&concept=revenue');assert page.locator('html').get_attribute('dir')=='rtl';page.screenshot(path=str(a.output/'global-ar.png'),full_page=True)
            # Check actual column sizes and keyboard focus; mobile page scroll stays inside table.
            assert page.locator('th').first.evaluate('(el) => el.getBoundingClientRect().width') >= 70
            region=page.locator('.scroll');region.focus();assert region.evaluate('(el) => document.activeElement===el')
            page.set_viewport_size({'width':390,'height':844})
            assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth+1')
            assert region.evaluate('(el) => el.scrollWidth > el.clientWidth')
            page.screenshot(path=str(a.output/'global-ar-mobile.png'))
            page.set_viewport_size({'width':1440,'height':1000})
            page.goto(base+'/?lang=ar');page.locator('form[action="/company"] input[name="ticker"]').fill('RTL')
            page.locator('form[action="/company"] input[name="ar"]').fill('شركة اختبار');page.locator('form[action="/company"] input[name="en"]').fill('RTL test')
            page.get_by_role('button',name='Save company').click();page.wait_for_load_state()
            assert page.url.endswith('/?lang=ar') and page.locator('html').get_attribute('dir')=='rtl'
            page.screenshot(path=str(a.output/'registry-ar.png'),full_page=True)
            page.goto(base+'/global?lang=en&entity=AAPL&concept=revenue&as_of=1900-01-01');assert page.locator('tbody tr').count()==0
            print(json.dumps({'browser':'Chromium','version':browser.version,'synthetic_registry_workflow':'company, candidate, review passed','public_sample_global_search':'passed','csv_download_rows':len(rows),'as_of_empty':'passed','arabic_rtl':'passed','mobile_scroll_and_keyboard_focus':'passed','arabic_post_navigation':'passed','screenshots':['global-en.png','global-ar.png','global-ar-mobile.png','registry-ar.png']},indent=2));browser.close()
    finally:server.shutdown();server.server_close();th.join(3)
