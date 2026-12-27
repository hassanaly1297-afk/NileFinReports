"""Test the extracted frozen executable over loopback in Chromium.
This tests packaged code, not native GUI launch or an installed OS.
"""
import argparse,hashlib,json,os,socket,stat,subprocess,tempfile,time
from pathlib import Path
from zipfile import ZipFile
from urllib.request import build_opener,ProxyHandler
from reportlab.pdfgen import canvas
from playwright.sync_api import sync_playwright

def run(archive,out,chromium=None,require_bundled_ocr=False):
    archive=Path(archive).resolve();out=Path(out).resolve();out.mkdir(parents=True,exist_ok=True)
    result={'archive_sha256':hashlib.sha256(archive.read_bytes()).hexdigest(),'scope':'Extracted frozen executable; actual browser, synthetic PDF; not native desktop UI','checks':{}}
    with tempfile.TemporaryDirectory(prefix='nfr-frozen-') as td:
        root=Path(td); package=root/'package';ws=root/'workspace'
        with ZipFile(archive) as z:
            z.extractall(package)
            if os.name!='nt':
                for item in z.infolist():
                    mode=(item.external_attr>>16)&0o777
                    if mode:(package/item.filename).chmod(mode)
        exe=package/'runtime'/('NileFinReports.exe' if os.name=='nt' else 'NileFinReports')
        assert exe.is_file()
        with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
        base=f'http://127.0.0.1:{port}';opener=build_opener(ProxyHandler({}))
        uri=base+'/home?lang=ar'
        env={k:v for k,v in os.environ.items() if k not in ('PYTHONPATH','PYTHONHOME','VIRTUAL_ENV')}
        def start():
            stream=(out/'frozen-server.log').open('ab')
            proc=subprocess.Popen([str(exe),'workspace',str(ws),'--port',str(port)],cwd=root,env=env,stdout=stream,stderr=subprocess.STDOUT)
            stream.close()
            for _ in range(120):
                if proc.poll() is not None:break
                try:
                    with opener.open(uri,timeout=2) as r:
                        if r.status==200:return proc
                except OSError:time.sleep(.25)
            proc.terminate();proc.wait(timeout=15);raise RuntimeError('Frozen application not ready; see log')
        def stop(proc):
            proc.terminate()
            try:proc.wait(timeout=10)
            except subprocess.TimeoutExpired:proc.kill();proc.wait()
        reports=root/'تقارير';reports.mkdir();pdf=reports/'TEST 2025 annual standalone.pdf'
        c=canvas.Canvas(str(pdf));c.drawString(50,750,'Total assets 1000');c.save()
        digest=hashlib.sha256(pdf.read_bytes()).hexdigest()
        if require_bundled_ocr:
            assert (exe.parent/'ocr'/'tesseract.exe').is_file()
            for lang in ('eng','ara','fas','osd'):
                assert (exe.parent/'ocr'/'tessdata'/f'{lang}.traineddata').is_file()
            output=root/'ocr.json'
            run=subprocess.run([str(exe),'ocr-pdf',str(pdf),'--max-pages','1','--language','eng',
                '--dpi','200','--trusted-document','--output',str(output)],cwd=root,env=env,
                capture_output=True,timeout=120)
            (out/'frozen-ocr.log').write_bytes(run.stdout+run.stderr)
            assert run.returncode==0 and output.is_file(),run.stderr.decode('utf-8','replace')
            ocr=json.loads(output.read_text(encoding='utf-8'))
            assert ocr['pages_processed']==1 and '1000' in ocr['page_texts'][0]
            result['checks']['bundled_ocr_eng']=True
        proc=start()
        try:
            with sync_playwright() as pw:
                kw={'headless':True}
                if chromium:kw['executable_path']=chromium
                browser=pw.chromium.launch(**kw)
                page=browser.new_page(viewport={'width':1440,'height':950})
                page.goto(uri);assert page.locator('.sidebar').count()==1
                assert page.locator('html').get_attribute('dir')=='rtl'
                page.screenshot(path=str(out/'home-ar.png'),full_page=True)
                page.locator('input[webkitdirectory]').set_input_files(str(reports))
                page.get_by_role('button',name='استيراد المجلد المحدد').click()
                assert 'تم الاستيراد: 1' in page.locator('body').inner_text()
                page.screenshot(path=str(out/'import-ar.png'),full_page=True)
                assert page.request.get(base+'/catalog/pdf?id='+digest).body()==pdf.read_bytes()
                result['checks'].update(home_sidebar=True,arabic_folder=True,import_report=True,download_bytes=True)
                # Thirty-one aliases exercise real browser queue, not one oversized HTTP request.
                many=root/'تقارير كثيرة';many.mkdir()
                for index in range(32):
                    (many/f'report-{index}.pdf').write_bytes(pdf.read_bytes())
                page.goto(base+'/home?lang=en')
                page.locator('input[webkitdirectory]').set_input_files(str(many))
                page.get_by_role('button',name='Import selected folder').click()
                page.get_by_text('Processed 32/32',exact=False).wait_for(timeout=120000)
                assert 'Duplicates: 32' in page.locator('body').inner_text()
                page.screenshot(path=str(out/'large-import-en.png'),full_page=True)
                result['checks']['large_folder_32_files']=True
                if require_bundled_ocr or os.environ.get('NILEFIN_FROZEN_TEST_OCR')=='1':
                    from PIL import Image,ImageDraw,ImageFont
                    from reportlab.lib.utils import ImageReader
                    scan=root/'SCAN 2025 annual standalone.pdf'
                    img=Image.new('RGB',(650,170),'white')
                    draw=ImageDraw.Draw(img);font=ImageFont.load_default(size=46)
                    draw.text((12,35),'Revenue 12345',font=font,fill='black')
                    doc=canvas.Canvas(str(scan),pagesize=(325,85))
                    for _ in range(55):
                        doc.drawImage(ImageReader(img),0,0,width=325,height=85);doc.showPage()
                    doc.save();img.close()
                    page.goto(base+'/home?lang=en')
                    form=page.locator('form[action="/research/upload"]').filter(has=page.locator('input[type=file]:not([webkitdirectory])'))
                    form.locator('input[type=file]').set_input_files(str(scan))
                    form.get_by_role('button',name='Import reports').click()
                    page.goto(base+'/research/report?id='+hashlib.sha256(scan.read_bytes()).hexdigest()+'&lang=en')
                    extract=page.locator('form[action="/research/extract"]')
                    extract.locator('select[name=mode]').select_option('ocr')
                    extract.locator('select[name=language]').select_option('eng')
                    extract.locator('input[name=confirmed]').check()
                    extract.get_by_role('button').click(timeout=240000)
                    page.get_by_text('1–55 / 55',exact=False).wait_for(timeout=240000)
                    assert page.get_by_role('link',name='55',exact=True).count()>0
                    assert '12345' in page.locator('body').inner_text()
                    page.screenshot(path=str(out/'ocr-55-pages.png'),full_page=False)
                    result['checks']['hybrid_full_55_scanned_pages']=True
                page.goto(base+'/home?lang=en');page.screenshot(path=str(out/'home-en.png'),full_page=True)
                page.set_viewport_size({'width':390,'height':844})
                assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth+1')
                result['checks']['mobile_width']=True
                browser.close()
        finally:stop(proc)
        proc=start()
        try:
            with opener.open(base+'/catalog/pdf?id='+digest,timeout=10) as response:assert response.read()==pdf.read_bytes()
            result['checks']['restart_persistence']=True
        finally:stop(proc)
    (out/'frozen-smoke.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps(result,indent=2))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('archive');p.add_argument('--output',required=True);p.add_argument('--chromium');p.add_argument('--require-bundled-ocr',action='store_true')
    a=p.parse_args();run(a.archive,a.output,a.chromium,a.require_bundled_ocr)
