import ctypes.util
import hashlib
import io
import json
import sys
import threading
import http.client
from urllib.parse import urlencode
from pathlib import Path
import pytest
from PIL import Image,ImageDraw,ImageFont
from nilefinreports import reviewdb,cell_pdf,globaldb,snapshot
from nilefinreports.dashboard import handler_factory
from http.server import ThreadingHTTPServer
from nilefinreports.cli import main

FONT=Path('/usr/share/fonts/truetype/noto/NotoNaskhArabic-Regular.ttf')
REG={'page':1,'field':'assets','period':'2025','bbox':[.1,.2,.45,.3]}
@pytest.fixture
def review_case(tmp_path):
    if sys.platform!='linux' or not FONT.exists() or not ctypes.util.find_library('seccomp') or not ctypes.util.find_library('tesseract'):pytest.skip('Linux OCR prerequisites unavailable')
    p=tmp_path/'sample.pdf';db=tmp_path/'review.sqlite';reg=tmp_path/'regions.json';reg.write_text(json.dumps([REG]))
    with Image.new('RGB',(1000,1000),'white') as image:
        draw=ImageDraw.Draw(image);font=ImageFont.truetype(str(FONT),48)
        for i,ch in enumerate('١٢٣٤٥٦'):draw.text((115+i*48,202),ch,font=font,fill='black')
        image.save(p,'PDF',resolution=180)
    ctx=reviewdb.context('ABC','consolidated','EGP','units','https://example.org/filing.pdf')
    with reviewdb.database(db) as c:
        result=reviewdb.intake(c,p,[REG],ctx)
        ident=result['cell_ids'][0]; assert result['document_sha256']==hashlib.sha256(p.read_bytes()).hexdigest()
    return p,db,reg,ident,ctx

def test_full_review_lifecycle(review_case,tmp_path,capsys):
    p,db,reg,ident,ctx=review_case
    with reviewdb.database(db) as c:
        r=reviewdb.get(c,ident);assert r['candidate']['glyph_candidate']=='123456' and r['status']=='pending' and not reviewdb.approved(c)['figures']
        for kind in ('page','cell'):
            with Image.open(io.BytesIO(reviewdb.image(c,ident,kind))) as im:assert im.width>0 and im.height>0
        kw=dict(value='-123456.25',field='assets',period='2025',currency='EGP',unit='thousands',confirmed=True)
        with pytest.raises(ValueError,match='confirmation'):reviewdb.decide(c,ident,0,'accepted','Auditor','Source',**dict(kw,confirmed=False))
        r=reviewdb.decide(c,ident,0,'accepted','Auditor','Corrected source',**kw);assert r['revision']==1
        assert reviewdb.approved(c)['figures'][0]['decision']['reviewed']['value']=='-123456.25'
        with pytest.raises(ValueError,match='Stale'):reviewdb.decide(c,ident,0,'rejected','Auditor','Recheck',confirmed=True)
        reviewdb.decide(c,ident,1,'rejected','Auditor','Wrong unit',confirmed=True)
        assert len(reviewdb.get(c,ident)['history'])==2 and not reviewdb.approved(c)['figures']
        with pytest.raises(Exception,match='Append'):c.execute('UPDATE review_events SET note=\'x\'')
    output=tmp_path/'approved.json'
    assert main(['--db',str(db),'cell-review-export',str(output)])==0
    assert json.loads(output.read_text())['point_in_time'] is False
    with globaldb.database(tmp_path/'global.sqlite') as c:assert globaldb.summary(c)['facts']==0

def test_review_ui_http(review_case,tmp_path):
    _,db,_,ident,_=review_case
    with ThreadingHTTPServer(('127.0.0.1',0),handler_factory(tmp_path/'registry.sqlite','token',0,review_db=db)) as server:
        # Bind port chosen by OS, then configure expected Host to that port.
        port=server.server_port;server.RequestHandlerClass=handler_factory(tmp_path/'registry.sqlite','token',port,review_db=db)
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        def request(method,path,body=None):
            with_conn=http.client.HTTPConnection('127.0.0.1',port,timeout=10)
            try:
                with_conn.request(method,path,body,{'Content-Type':'application/x-www-form-urlencoded'} if body else {});r=with_conn.getresponse();return r.status,r.read()
            finally:with_conn.close()
        try:
            status,body=request('GET','/cells?lang=ar');assert status==200 and b'dir="rtl"' in body and ident.encode() in body
            assert request('GET','/cells/image?id='+ident+'&kind=cell')[1].startswith(b'\x89PNG')
            form=dict(csrf='bad',id=ident,revision=0,decision='accepted',reviewer='Reviewer',note='Checked',value='123456',field='assets',period='2025',currency='EGP',unit='units',confirmed='yes',lang='ar')
            assert request('POST','/cells/decide',urlencode(form))[0]==403
            form['csrf']='token';assert request('POST','/cells/decide',urlencode(form))[0]==303
            assert request('POST','/cells/decide',urlencode(form))[0]==400
            assert json.loads(request('GET','/cells/approved.json')[1])['figures'][0]['decision']['reviewed']['value']=='123456'
        finally:server.shutdown();thread.join()

@pytest.mark.parametrize('bad',[{'width':10000,'height':1,'pixels':'AA=='},{'width':1,'height':1,'pixels':'!!!!'},{'width':2,'height':2,'pixels':'AA=='}])
def test_bad_preview(bad):
    with pytest.raises(ValueError):cell_pdf.validate_raster(bad,800,180)

def test_review_cannot_modify_global_database(tmp_path):
    db=tmp_path/'global.sqlite'
    with globaldb.database(db):pass
    with pytest.raises(ValueError,match='separate'): 
        with reviewdb.database(db):pass
